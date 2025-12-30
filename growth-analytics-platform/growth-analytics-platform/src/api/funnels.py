"""
Funnels API Router

Provides endpoints for funnel analytics:
- Funnel analysis
- Drop-off analysis
- Funnel comparisons
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from src.models.schemas import FunnelAnalyzeRequest, FunnelAnalyzeResponse
from src.services.funnel_service import FunnelService
from src.services.database import get_db

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.post("/analyze", response_model=FunnelAnalyzeResponse)
async def analyze_funnel(
    data: FunnelAnalyzeRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Analyze a conversion funnel.
    
    Calculates:
    - Users at each step
    - Conversion rates (overall and step-to-step)
    - Drop-off rates
    - Median time to convert
    """
    service = FunnelService(db)
    result = await service.analyze_funnel(data)
    return result


@router.post("/compare")
async def compare_funnels(
    data: FunnelAnalyzeRequest,
    segment_by: str = Query(..., description="Property to segment by"),
    db: AsyncSession = Depends(get_db)
):
    """
    Compare funnel performance across segments.
    
    Useful for identifying which user segments convert better.
    """
    service = FunnelService(db)
    result = await service.get_funnel_comparison(data, segment_by)
    return {"segments": result}


@router.post("/drop-off")
async def analyze_drop_off(
    data: FunnelAnalyzeRequest,
    step_number: int = Query(..., ge=2, description="Step number to analyze"),
    db: AsyncSession = Depends(get_db)
):
    """
    Analyze why users drop off at a specific funnel step.
    
    Shows what users do after dropping off, helping identify
    UX issues or alternative paths.
    """
    service = FunnelService(db)
    
    if step_number > len(data.steps):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Step number {step_number} exceeds funnel length"
        )
    
    result = await service.get_drop_off_reasons(data, step_number)
    return result


@router.get("/saved")
async def list_saved_funnels(
    db: AsyncSession = Depends(get_db)
):
    """List all saved funnel definitions."""
    service = FunnelService(db)
    funnels = await service.get_saved_funnels()
    return {"funnels": funnels}
