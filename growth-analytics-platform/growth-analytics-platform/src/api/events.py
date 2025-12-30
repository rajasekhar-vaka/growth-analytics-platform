"""
Events API Router

Provides endpoints for event tracking:
- Single event tracking
- Batch event ingestion
- Event queries and analytics
"""

from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from src.models.schemas import (
    EventCreate, EventBatchCreate, EventResponse, EventBatchResponse
)
from src.services.event_service import EventService
from src.services.database import get_db

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.post("", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
async def track_event(
    data: EventCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Track a single user event.
    
    Events are stored in real-time and used for:
    - Funnel analysis
    - Experiment conversion tracking
    - User behavior analytics
    """
    service = EventService(db)
    event = await service.track_event(data)
    return event


@router.post("/batch", response_model=EventBatchResponse, status_code=status.HTTP_201_CREATED)
async def track_batch(
    data: EventBatchCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Track multiple events in a single request.
    
    More efficient than individual tracking for high-volume scenarios.
    Maximum 1000 events per batch.
    """
    service = EventService(db)
    result = await service.track_batch(data)
    return result


@router.get("", response_model=List[EventResponse])
async def list_events(
    user_id: Optional[str] = None,
    event_type: Optional[str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db)
):
    """Query events with filters."""
    service = EventService(db)
    events, total = await service.get_events(
        user_id=user_id,
        event_type=event_type,
        start_time=start_time,
        end_time=end_time,
        limit=limit,
        offset=offset
    )
    return events


@router.get("/counts")
async def get_event_counts(
    event_types: Optional[str] = Query(None, description="Comma-separated event types"),
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    group_by: str = Query("day", pattern="^(hour|day|week)$"),
    db: AsyncSession = Depends(get_db)
):
    """Get aggregated event counts grouped by time period."""
    service = EventService(db)
    
    types = event_types.split(",") if event_types else None
    
    counts = await service.get_event_counts(
        event_types=types,
        start_time=start_time,
        end_time=end_time,
        group_by=group_by
    )
    return {"counts": counts}


@router.get("/realtime")
async def get_realtime_stats(
    db: AsyncSession = Depends(get_db)
):
    """Get real-time event statistics from Redis counters."""
    service = EventService(db)
    stats = await service.get_realtime_stats()
    return stats


@router.get("/user/{user_id}/journey")
async def get_user_journey(
    user_id: str,
    start_time: Optional[datetime] = None,
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db)
):
    """Get chronological event journey for a specific user."""
    service = EventService(db)
    events = await service.get_user_journey(user_id, start_time, limit)
    return {"user_id": user_id, "events": events}
