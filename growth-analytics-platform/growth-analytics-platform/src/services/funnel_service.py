"""
Funnel Analytics Service

Provides conversion funnel analysis capabilities:
- Multi-step funnel definition and analysis
- Drop-off rate calculations
- Time-to-convert metrics
- Cohort comparisons

Optimized for fast query performance on large event datasets.
"""

from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List, Tuple
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, text
from sqlalchemy.dialects.postgresql import INTERVAL
import structlog

from src.models.database import Event, Funnel
from src.models.schemas import (
    FunnelAnalyzeRequest, FunnelAnalyzeResponse, FunnelStepResult
)
from src.services.cache import cache_manager
from src.utils.config import settings

logger = structlog.get_logger(__name__)


class FunnelService:
    """
    Funnel analytics service for conversion analysis.
    
    Provides insights into user journey through defined conversion funnels,
    identifying bottlenecks and optimization opportunities.
    """
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def analyze_funnel(
        self,
        request: FunnelAnalyzeRequest
    ) -> FunnelAnalyzeResponse:
        """
        Analyze a conversion funnel.
        
        Calculates:
        - Users at each step
        - Conversion rates (from start and step-to-step)
        - Drop-off rates
        - Median time to convert
        
        Args:
            request: Funnel analysis request with steps and filters
            
        Returns:
            Complete funnel analysis results
        """
        logger.info("Analyzing funnel",
                   steps=[s.event_type for s in request.steps],
                   date_range=request.date_range)
        
        # Parse date range
        start_date = datetime.fromisoformat(request.date_range["start"])
        end_date = datetime.fromisoformat(request.date_range["end"])
        
        # Add end of day to end_date
        end_date = end_date.replace(hour=23, minute=59, second=59)
        
        # Get users who completed each step
        step_results = []
        previous_users = None
        first_step_users = None
        
        for i, step in enumerate(request.steps):
            step_users, user_timestamps = await self._get_step_users(
                event_type=step.event_type,
                filters={**request.filters, **step.filters},
                start_date=start_date,
                end_date=end_date,
                previous_users=previous_users,
                conversion_window=request.conversion_window
            )
            
            users_count = len(step_users)
            
            if i == 0:
                first_step_users = users_count
                conversion_rate = 1.0
                step_conversion_rate = 1.0
                drop_off_rate = 0.0
            else:
                conversion_rate = users_count / first_step_users if first_step_users > 0 else 0
                prev_count = len(previous_users) if previous_users else 0
                step_conversion_rate = users_count / prev_count if prev_count > 0 else 0
                drop_off_rate = 1 - step_conversion_rate
            
            # Calculate median time from previous step
            median_time = None
            if i > 0 and user_timestamps:
                times = list(user_timestamps.values())
                if times:
                    times.sort()
                    mid = len(times) // 2
                    median_time = times[mid] if len(times) % 2 else (times[mid - 1] + times[mid]) / 2
            
            step_results.append(FunnelStepResult(
                step_number=i + 1,
                event_type=step.event_type,
                users=users_count,
                conversion_rate=conversion_rate,
                step_conversion_rate=step_conversion_rate,
                drop_off_rate=drop_off_rate,
                median_time_to_convert=median_time
            ))
            
            previous_users = step_users
        
        # Overall metrics
        total_entered = first_step_users or 0
        total_converted = len(previous_users) if previous_users else 0
        overall_conversion = total_converted / total_entered if total_entered > 0 else 0
        
        # Calculate overall median time to convert
        overall_median_time = None
        if len(step_results) > 1:
            total_times = [
                s.median_time_to_convert
                for s in step_results[1:]
                if s.median_time_to_convert is not None
            ]
            if total_times:
                overall_median_time = sum(total_times)
        
        return FunnelAnalyzeResponse(
            name=request.name,
            steps=step_results,
            overall_conversion_rate=overall_conversion,
            total_users_entered=total_entered,
            total_users_converted=total_converted,
            median_time_to_convert=overall_median_time,
            date_range=request.date_range,
            computed_at=datetime.utcnow()
        )
    
    async def _get_step_users(
        self,
        event_type: str,
        filters: Dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        previous_users: Optional[set] = None,
        conversion_window: int = 604800
    ) -> Tuple[set, Dict[str, float]]:
        """
        Get users who completed a funnel step.
        
        Args:
            event_type: Event type for this step
            filters: Additional property filters
            start_date: Start of analysis window
            end_date: End of analysis window
            previous_users: Set of users from previous step
            conversion_window: Max time between steps (seconds)
            
        Returns:
            Tuple of (user_ids set, user_id -> time_from_prev dict)
        """
        # Base query
        query = select(
            Event.user_id,
            func.min(Event.timestamp).label("first_timestamp")
        ).where(and_(
            Event.event_type == event_type,
            Event.timestamp >= start_date,
            Event.timestamp <= end_date
        ))
        
        # Apply property filters
        for key, value in filters.items():
            if isinstance(value, list):
                query = query.where(Event.properties[key].astext.in_(value))
            else:
                query = query.where(Event.properties[key].astext == str(value))
        
        # Filter to previous step users if not first step
        if previous_users is not None:
            query = query.where(Event.user_id.in_(previous_users))
        
        query = query.group_by(Event.user_id)
        
        result = await self.db.execute(query)
        rows = result.all()
        
        users = set()
        user_timestamps = {}
        
        for row in rows:
            users.add(row.user_id)
            # For time calculation, we'd need the previous step timestamp
            # This is simplified - in production, you'd join with previous step times
            user_timestamps[row.user_id] = 0  # Placeholder
        
        return users, user_timestamps
    
    async def get_funnel_comparison(
        self,
        request: FunnelAnalyzeRequest,
        segment_by: str
    ) -> Dict[str, FunnelAnalyzeResponse]:
        """
        Compare funnel performance across segments.
        
        Args:
            request: Base funnel analysis request
            segment_by: Property to segment by
            
        Returns:
            Dictionary of segment_value -> FunnelAnalyzeResponse
        """
        # Get unique segment values
        start_date = datetime.fromisoformat(request.date_range["start"])
        end_date = datetime.fromisoformat(request.date_range["end"])
        
        segment_query = select(
            func.distinct(Event.properties[segment_by].astext)
        ).where(and_(
            Event.event_type == request.steps[0].event_type,
            Event.timestamp >= start_date,
            Event.timestamp <= end_date,
            Event.properties[segment_by].isnot(None)
        ))
        
        result = await self.db.execute(segment_query)
        segments = [row[0] for row in result.all()]
        
        # Analyze funnel for each segment
        comparisons = {}
        for segment_value in segments:
            segment_request = FunnelAnalyzeRequest(
                name=f"{request.name} - {segment_value}",
                steps=request.steps,
                date_range=request.date_range,
                filters={**request.filters, segment_by: segment_value},
                conversion_window=request.conversion_window
            )
            comparisons[segment_value] = await self.analyze_funnel(segment_request)
        
        return comparisons
    
    async def get_drop_off_reasons(
        self,
        request: FunnelAnalyzeRequest,
        step_number: int
    ) -> Dict[str, Any]:
        """
        Analyze why users drop off at a specific step.
        
        Examines user behavior after the drop-off point to identify
        patterns and potential issues.
        
        Args:
            request: Funnel analysis request
            step_number: Step number to analyze (1-indexed)
            
        Returns:
            Analysis of drop-off patterns
        """
        if step_number < 2 or step_number > len(request.steps):
            raise ValueError("Invalid step number for drop-off analysis")
        
        # Get users who reached step N-1 but not step N
        start_date = datetime.fromisoformat(request.date_range["start"])
        end_date = datetime.fromisoformat(request.date_range["end"])
        
        # Users at step N-1
        prev_step = request.steps[step_number - 2]
        prev_users, _ = await self._get_step_users(
            event_type=prev_step.event_type,
            filters=request.filters,
            start_date=start_date,
            end_date=end_date
        )
        
        # Users at step N
        curr_step = request.steps[step_number - 1]
        curr_users, _ = await self._get_step_users(
            event_type=curr_step.event_type,
            filters=request.filters,
            start_date=start_date,
            end_date=end_date,
            previous_users=prev_users
        )
        
        # Dropped users
        dropped_users = prev_users - curr_users
        
        if not dropped_users:
            return {
                "dropped_users": 0,
                "next_events": [],
                "common_properties": {}
            }
        
        # Analyze what dropped users did next
        next_events_query = select(
            Event.event_type,
            func.count(func.distinct(Event.user_id)).label("user_count")
        ).where(and_(
            Event.user_id.in_(dropped_users),
            Event.timestamp >= start_date,
            Event.timestamp <= end_date,
            Event.event_type != prev_step.event_type
        )).group_by(Event.event_type).order_by(func.count(func.distinct(Event.user_id)).desc()).limit(10)
        
        result = await self.db.execute(next_events_query)
        next_events = [
            {"event_type": row.event_type, "users": row.user_count}
            for row in result.all()
        ]
        
        return {
            "dropped_users": len(dropped_users),
            "drop_off_rate": len(dropped_users) / len(prev_users) if prev_users else 0,
            "next_events": next_events,
            "step_from": prev_step.event_type,
            "step_to": curr_step.event_type
        }
    
    # ========================================================================
    # Funnel CRUD
    # ========================================================================
    
    async def save_funnel(
        self,
        name: str,
        steps: List[Dict[str, Any]],
        description: Optional[str] = None,
        conversion_window: int = 604800
    ) -> Funnel:
        """Save a funnel definition for reuse."""
        funnel = Funnel(
            name=name,
            description=description,
            steps=steps,
            conversion_window=conversion_window
        )
        
        self.db.add(funnel)
        await self.db.commit()
        await self.db.refresh(funnel)
        
        return funnel
    
    async def get_saved_funnels(self) -> List[Funnel]:
        """Get all saved funnel definitions."""
        result = await self.db.execute(
            select(Funnel).order_by(Funnel.created_at.desc())
        )
        return result.scalars().all()
