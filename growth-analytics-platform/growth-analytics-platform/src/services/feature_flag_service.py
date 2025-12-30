"""
Feature Flag Service

Provides feature flag management and evaluation:
- Instant feature toggles
- Percentage-based rollouts
- User segment targeting
- Environment-specific flags

Optimized for low-latency evaluation (<5ms) with Redis caching.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from uuid import UUID

import mmh3
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func
import structlog

from src.models.database import FeatureFlag
from src.models.schemas import (
    FeatureFlagCreate, FeatureFlagUpdate, FeatureFlagResponse,
    FlagEvaluationRequest, FlagEvaluationResponse
)
from src.services.cache import cache_manager
from src.utils.config import settings

logger = structlog.get_logger(__name__)


class FeatureFlagService:
    """
    Feature flag management and evaluation service.
    
    Provides instant feature toggles with targeting rules and
    percentage-based rollouts for gradual feature releases.
    """
    
    BUCKET_COUNT = 10000  # For percentage-based rollouts
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    # ========================================================================
    # Flag CRUD Operations
    # ========================================================================
    
    async def create_flag(self, data: FeatureFlagCreate) -> FeatureFlag:
        """
        Create a new feature flag.
        
        Args:
            data: Flag configuration including targeting rules
            
        Returns:
            Created feature flag
        """
        logger.info("Creating feature flag", key=data.key)
        
        flag = FeatureFlag(
            key=data.key,
            name=data.name,
            description=data.description,
            enabled=data.enabled,
            rollout_percentage=data.rollout_percentage,
            targeting_rules=[rule.model_dump() for rule in data.targeting_rules],
            default_value=data.default_value,
            environment=data.environment
        )
        
        self.db.add(flag)
        await self.db.commit()
        await self.db.refresh(flag)
        
        # Invalidate cache
        await self._invalidate_flag_cache(flag.key, flag.environment)
        
        logger.info("Feature flag created", key=flag.key, id=str(flag.id))
        return flag
    
    async def get_flag(
        self,
        key: str,
        environment: str = "production"
    ) -> Optional[FeatureFlag]:
        """Get flag by key and environment."""
        # Check cache first
        cache_key = f"flag:{environment}:{key}"
        cached = await cache_manager.get(cache_key)
        if cached:
            return FeatureFlag(**cached)
        
        result = await self.db.execute(
            select(FeatureFlag).where(and_(
                FeatureFlag.key == key,
                FeatureFlag.environment == environment
            ))
        )
        flag = result.scalar_one_or_none()
        
        if flag:
            # Cache the flag
            await cache_manager.set(
                cache_key,
                {
                    "id": str(flag.id),
                    "key": flag.key,
                    "name": flag.name,
                    "enabled": flag.enabled,
                    "rollout_percentage": flag.rollout_percentage,
                    "targeting_rules": flag.targeting_rules,
                    "default_value": flag.default_value,
                    "environment": flag.environment
                },
                ttl=settings.FLAG_CACHE_TTL
            )
        
        return flag
    
    async def list_flags(
        self,
        environment: Optional[str] = None,
        enabled_only: bool = False,
        limit: int = 100,
        offset: int = 0
    ) -> Tuple[List[FeatureFlag], int]:
        """List feature flags with filters."""
        query = select(FeatureFlag)
        count_query = select(func.count(FeatureFlag.id))
        
        conditions = []
        if environment:
            conditions.append(FeatureFlag.environment == environment)
        if enabled_only:
            conditions.append(FeatureFlag.enabled == True)
        
        if conditions:
            query = query.where(and_(*conditions))
            count_query = count_query.where(and_(*conditions))
        
        query = query.order_by(FeatureFlag.key).limit(limit).offset(offset)
        
        result = await self.db.execute(query)
        count_result = await self.db.execute(count_query)
        
        return result.scalars().all(), count_result.scalar()
    
    async def update_flag(
        self,
        key: str,
        data: FeatureFlagUpdate,
        environment: str = "production"
    ) -> Optional[FeatureFlag]:
        """Update feature flag properties."""
        flag = await self.get_flag(key, environment)
        if not flag:
            return None
        
        # Re-fetch from DB to get attached object
        result = await self.db.execute(
            select(FeatureFlag).where(and_(
                FeatureFlag.key == key,
                FeatureFlag.environment == environment
            ))
        )
        flag = result.scalar_one_or_none()
        
        update_data = data.model_dump(exclude_unset=True)
        
        if "targeting_rules" in update_data and update_data["targeting_rules"]:
            update_data["targeting_rules"] = [
                rule.model_dump() if hasattr(rule, "model_dump") else rule
                for rule in update_data["targeting_rules"]
            ]
        
        for field, value in update_data.items():
            setattr(flag, field, value)
        
        await self.db.commit()
        await self.db.refresh(flag)
        
        # Invalidate cache
        await self._invalidate_flag_cache(key, environment)
        
        logger.info("Feature flag updated", key=key, updates=list(update_data.keys()))
        return flag
    
    async def delete_flag(
        self,
        key: str,
        environment: str = "production"
    ) -> bool:
        """Delete a feature flag."""
        result = await self.db.execute(
            select(FeatureFlag).where(and_(
                FeatureFlag.key == key,
                FeatureFlag.environment == environment
            ))
        )
        flag = result.scalar_one_or_none()
        
        if not flag:
            return False
        
        await self.db.delete(flag)
        await self.db.commit()
        
        # Invalidate cache
        await self._invalidate_flag_cache(key, environment)
        
        logger.info("Feature flag deleted", key=key)
        return True
    
    async def _invalidate_flag_cache(self, key: str, environment: str) -> None:
        """Invalidate cached flag data."""
        cache_key = f"flag:{environment}:{key}"
        await cache_manager.delete(cache_key)
    
    # ========================================================================
    # Flag Evaluation
    # ========================================================================
    
    async def evaluate(
        self,
        key: str,
        user_id: str,
        attributes: Optional[Dict[str, Any]] = None,
        environment: str = "production"
    ) -> FlagEvaluationResponse:
        """
        Evaluate a feature flag for a specific user.
        
        Evaluation order:
        1. Check if flag exists and is enabled
        2. Evaluate targeting rules
        3. Check percentage rollout
        4. Return default value
        
        Args:
            key: Flag key
            user_id: User identifier
            attributes: User attributes for targeting
            environment: Environment name
            
        Returns:
            Evaluation result with value and reason
        """
        flag = await self.get_flag(key, environment)
        
        if not flag:
            logger.warning("Flag not found", key=key, environment=environment)
            return FlagEvaluationResponse(
                key=key,
                enabled=False,
                value=False,
                reason="flag_not_found"
            )
        
        # Check if globally disabled
        if not flag.enabled:
            return FlagEvaluationResponse(
                key=key,
                enabled=False,
                value=flag.default_value,
                reason="disabled"
            )
        
        # Evaluate targeting rules
        if flag.targeting_rules:
            if self._evaluate_targeting_rules(attributes or {}, flag.targeting_rules):
                return FlagEvaluationResponse(
                    key=key,
                    enabled=True,
                    value=True,
                    reason="targeting_match"
                )
        
        # Check percentage rollout
        if flag.rollout_percentage > 0:
            if self._is_user_in_rollout(user_id, key, flag.rollout_percentage):
                return FlagEvaluationResponse(
                    key=key,
                    enabled=True,
                    value=True,
                    reason="rollout"
                )
        
        # Return default
        return FlagEvaluationResponse(
            key=key,
            enabled=flag.enabled,
            value=flag.default_value,
            reason="default"
        )
    
    async def evaluate_all(
        self,
        user_id: str,
        attributes: Optional[Dict[str, Any]] = None,
        environment: str = "production"
    ) -> Dict[str, FlagEvaluationResponse]:
        """
        Evaluate all flags for a user.
        
        Useful for initializing client-side feature flag state.
        
        Args:
            user_id: User identifier
            attributes: User attributes for targeting
            environment: Environment name
            
        Returns:
            Dictionary of flag_key -> evaluation result
        """
        flags, _ = await self.list_flags(environment=environment, enabled_only=False)
        
        results = {}
        for flag in flags:
            results[flag.key] = await self.evaluate(
                key=flag.key,
                user_id=user_id,
                attributes=attributes,
                environment=environment
            )
        
        return results
    
    def _evaluate_targeting_rules(
        self,
        attributes: Dict[str, Any],
        rules: List[Dict[str, Any]]
    ) -> bool:
        """
        Evaluate targeting rules against user attributes.
        
        All rules must match (AND logic).
        
        Supported operators:
        - eq: equals
        - neq: not equals
        - in: in list
        - not_in: not in list
        - gt, gte, lt, lte: numeric comparisons
        - contains: string contains
        """
        if not rules:
            return False
        
        for rule in rules:
            attribute = rule.get("attribute")
            operator = rule.get("operator", "eq")
            values = rule.get("values", [])
            
            user_value = attributes.get(attribute)
            
            # Check if attribute exists
            if user_value is None and operator not in ("neq", "not_in"):
                return False
            
            # Evaluate based on operator
            if operator == "eq":
                if user_value not in values:
                    return False
            elif operator == "neq":
                if user_value in values:
                    return False
            elif operator == "in":
                if user_value not in values:
                    return False
            elif operator == "not_in":
                if user_value in values:
                    return False
            elif operator == "gt":
                if not (user_value and user_value > values[0]):
                    return False
            elif operator == "gte":
                if not (user_value and user_value >= values[0]):
                    return False
            elif operator == "lt":
                if not (user_value and user_value < values[0]):
                    return False
            elif operator == "lte":
                if not (user_value and user_value <= values[0]):
                    return False
            elif operator == "contains":
                if not any(v in str(user_value or "") for v in values):
                    return False
        
        return True
    
    def _is_user_in_rollout(
        self,
        user_id: str,
        flag_key: str,
        percentage: int
    ) -> bool:
        """
        Determine if user is in percentage rollout.
        
        Uses MurmurHash3 for consistent bucketing.
        """
        hash_input = f"{user_id}:{flag_key}"
        bucket = mmh3.hash(hash_input, signed=False) % self.BUCKET_COUNT
        threshold = int(percentage * self.BUCKET_COUNT / 100)
        return bucket < threshold
    
    # ========================================================================
    # Flag Analytics
    # ========================================================================
    
    async def get_flag_stats(
        self,
        key: str,
        environment: str = "production"
    ) -> Dict[str, Any]:
        """
        Get statistics for a feature flag.
        
        Returns:
            Dictionary with evaluation counts and outcomes
        """
        # In production, this would query from analytics storage
        # For now, return placeholder stats
        return {
            "key": key,
            "environment": environment,
            "total_evaluations": 0,
            "enabled_count": 0,
            "disabled_count": 0,
            "by_reason": {
                "targeting_match": 0,
                "rollout": 0,
                "default": 0,
                "disabled": 0
            },
            "last_24h_evaluations": 0
        }
