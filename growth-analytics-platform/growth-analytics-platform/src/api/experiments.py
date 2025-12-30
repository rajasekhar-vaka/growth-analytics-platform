"""
Experiments API Router

Provides endpoints for A/B test management:
- Create, read, update experiments
- User assignment to variants
- Statistical results and analysis
"""

from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from src.models.schemas import (
    ExperimentCreate, ExperimentUpdate, ExperimentResponse,
    AssignmentResponse, ExperimentResultsResponse, ExperimentStatus
)
from src.services.experiment_service import ExperimentService
from src.services.database import get_db

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.post("", response_model=ExperimentResponse, status_code=status.HTTP_201_CREATED)
async def create_experiment(
    data: ExperimentCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Create a new A/B test experiment.
    
    The experiment will be created in DRAFT status. Use the start endpoint
    to begin the experiment and start assigning users.
    """
    service = ExperimentService(db)
    
    # Check for duplicate name
    existing = await service.get_experiment_by_name(data.name)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Experiment with name '{data.name}' already exists"
        )
    
    experiment = await service.create_experiment(data)
    return experiment


@router.get("", response_model=List[ExperimentResponse])
async def list_experiments(
    status_filter: Optional[ExperimentStatus] = Query(None, alias="status"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db)
):
    """List all experiments with optional status filter."""
    service = ExperimentService(db)
    experiments, total = await service.list_experiments(
        status=status_filter,
        limit=limit,
        offset=offset
    )
    return experiments


@router.get("/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    experiment_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """Get experiment details by ID."""
    service = ExperimentService(db)
    experiment = await service.get_experiment(experiment_id)
    
    if not experiment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found"
        )
    
    return experiment


@router.patch("/{experiment_id}", response_model=ExperimentResponse)
async def update_experiment(
    experiment_id: UUID,
    data: ExperimentUpdate,
    db: AsyncSession = Depends(get_db)
):
    """Update experiment properties."""
    service = ExperimentService(db)
    experiment = await service.update_experiment(experiment_id, data)
    
    if not experiment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found"
        )
    
    return experiment


@router.post("/{experiment_id}/start", response_model=ExperimentResponse)
async def start_experiment(
    experiment_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """
    Start a draft experiment.
    
    Once started, users will begin to be assigned to variants.
    """
    service = ExperimentService(db)
    experiment = await service.get_experiment(experiment_id)
    
    if not experiment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found"
        )
    
    if experiment.status != ExperimentStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot start experiment in {experiment.status} status"
        )
    
    experiment = await service.start_experiment(experiment_id)
    return experiment


@router.post("/{experiment_id}/stop", response_model=ExperimentResponse)
async def stop_experiment(
    experiment_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """
    Stop a running experiment.
    
    Users will no longer be assigned, but existing assignments remain.
    """
    service = ExperimentService(db)
    experiment = await service.get_experiment(experiment_id)
    
    if not experiment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found"
        )
    
    if experiment.status != ExperimentStatus.RUNNING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot stop experiment in {experiment.status} status"
        )
    
    experiment = await service.stop_experiment(experiment_id)
    return experiment


@router.get("/{experiment_id}/assign", response_model=AssignmentResponse)
async def assign_user(
    experiment_id: UUID,
    user_id: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db)
):
    """
    Get variant assignment for a user.
    
    Returns consistent assignment - same user always gets same variant.
    Creates new assignment if user hasn't been assigned yet.
    """
    service = ExperimentService(db)
    assignment = await service.assign_user(experiment_id, user_id)
    
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found or not running"
        )
    
    return assignment


@router.get("/{experiment_id}/results", response_model=ExperimentResultsResponse)
async def get_results(
    experiment_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """
    Get experiment results with statistical analysis.
    
    Includes:
    - Conversion rates per variant
    - Statistical significance (p-values)
    - Confidence intervals
    - Winner detection
    """
    service = ExperimentService(db)
    results = await service.get_results(experiment_id)
    
    if not results:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found"
        )
    
    return results


@router.get("/{experiment_id}/sample-size")
async def calculate_sample_size(
    experiment_id: UUID,
    baseline_rate: float = Query(..., ge=0.001, le=0.999),
    minimum_effect: float = Query(0.05, ge=0.01, le=0.5),
    db: AsyncSession = Depends(get_db)
):
    """
    Calculate required sample size for detecting an effect.
    
    Useful for experiment planning and power analysis.
    """
    service = ExperimentService(db)
    experiment = await service.get_experiment(experiment_id)
    
    if not experiment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Experiment not found"
        )
    
    sample_size = await service.calculate_required_sample_size(
        baseline_rate=baseline_rate,
        minimum_detectable_effect=minimum_effect,
        confidence_level=experiment.confidence_level
    )
    
    return {
        "experiment_id": experiment_id,
        "baseline_rate": baseline_rate,
        "minimum_detectable_effect": minimum_effect,
        "confidence_level": experiment.confidence_level,
        "required_sample_size_per_variant": sample_size,
        "total_required": sample_size * len(experiment.variants)
    }
