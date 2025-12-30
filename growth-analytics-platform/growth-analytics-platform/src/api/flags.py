"""
Feature Flags API Router

Provides endpoints for feature flag management:
- CRUD operations
- Flag evaluation
- Bulk evaluation
"""

from typing import Optional, List, Dict, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from src.models.schemas import (
    FeatureFlagCreate, FeatureFlagUpdate, FeatureFlagResponse,
    FlagEvaluationRequest, FlagEvaluationResponse
)
from src.services.feature_flag_service import FeatureFlagService
from src.services.database import get_db

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.post("", response_model=FeatureFlagResponse, status_code=status.HTTP_201_CREATED)
async def create_flag(
    data: FeatureFlagCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Create a new feature flag.
    
    Flags are created disabled by default. Update the flag
    to enable it and configure rollout percentage.
    """
    service = FeatureFlagService(db)
    
    # Check for duplicate
    existing = await service.get_flag(data.key, data.environment)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Flag '{data.key}' already exists in {data.environment}"
        )
    
    flag = await service.create_flag(data)
    return flag


@router.get("", response_model=List[FeatureFlagResponse])
async def list_flags(
    environment: Optional[str] = Query(None),
    enabled_only: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db)
):
    """List all feature flags with optional filters."""
    service = FeatureFlagService(db)
    flags, total = await service.list_flags(
        environment=environment,
        enabled_only=enabled_only,
        limit=limit,
        offset=offset
    )
    return flags


@router.get("/{key}", response_model=FeatureFlagResponse)
async def get_flag(
    key: str,
    environment: str = Query("production"),
    db: AsyncSession = Depends(get_db)
):
    """Get feature flag by key."""
    service = FeatureFlagService(db)
    flag = await service.get_flag(key, environment)
    
    if not flag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feature flag not found"
        )
    
    return flag


@router.patch("/{key}", response_model=FeatureFlagResponse)
async def update_flag(
    key: str,
    data: FeatureFlagUpdate,
    environment: str = Query("production"),
    db: AsyncSession = Depends(get_db)
):
    """Update feature flag properties."""
    service = FeatureFlagService(db)
    flag = await service.update_flag(key, data, environment)
    
    if not flag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feature flag not found"
        )
    
    return flag


@router.delete("/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_flag(
    key: str,
    environment: str = Query("production"),
    db: AsyncSession = Depends(get_db)
):
    """Delete a feature flag."""
    service = FeatureFlagService(db)
    deleted = await service.delete_flag(key, environment)
    
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feature flag not found"
        )


@router.get("/{key}/evaluate", response_model=FlagEvaluationResponse)
async def evaluate_flag(
    key: str,
    user_id: str = Query(..., min_length=1),
    environment: str = Query("production"),
    db: AsyncSession = Depends(get_db)
):
    """
    Evaluate a feature flag for a specific user.
    
    Returns the flag value and reason for the evaluation result.
    """
    service = FeatureFlagService(db)
    result = await service.evaluate(key, user_id, environment=environment)
    return result


@router.post("/evaluate-all", response_model=Dict[str, FlagEvaluationResponse])
async def evaluate_all_flags(
    data: FlagEvaluationRequest,
    environment: str = Query("production"),
    db: AsyncSession = Depends(get_db)
):
    """
    Evaluate all flags for a user.
    
    Useful for initializing client-side feature flag state.
    """
    service = FeatureFlagService(db)
    results = await service.evaluate_all(
        user_id=data.user_id,
        attributes=data.attributes,
        environment=environment
    )
    return results


@router.post("/{key}/toggle", response_model=FeatureFlagResponse)
async def toggle_flag(
    key: str,
    environment: str = Query("production"),
    db: AsyncSession = Depends(get_db)
):
    """Toggle a feature flag on/off."""
    service = FeatureFlagService(db)
    flag = await service.get_flag(key, environment)
    
    if not flag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feature flag not found"
        )
    
    update = FeatureFlagUpdate(enabled=not flag.enabled)
    flag = await service.update_flag(key, update, environment)
    
    return flag
