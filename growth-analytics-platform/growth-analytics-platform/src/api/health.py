"""
Health Check API Router

Provides endpoints for service health monitoring:
- Overall health status
- Individual service checks
- Readiness and liveness probes
"""

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from src.models.schemas import HealthResponse
from src.services.database import database_manager, get_db
from src.services.cache import cache_manager
from src.utils.config import settings

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """
    Comprehensive health check.
    
    Checks all critical services:
    - Database connectivity
    - Redis connectivity
    """
    db_healthy = await database_manager.health_check()
    cache_healthy = await cache_manager.health_check()
    
    overall_status = "healthy" if (db_healthy and cache_healthy) else "degraded"
    
    return HealthResponse(
        status=overall_status,
        version=settings.APP_VERSION,
        database="connected" if db_healthy else "disconnected",
        cache="connected" if cache_healthy else "disconnected",
        timestamp=datetime.utcnow()
    )


@router.get("/health/live")
async def liveness_probe():
    """
    Kubernetes liveness probe.
    
    Returns 200 if the service is running.
    """
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness_probe():
    """
    Kubernetes readiness probe.
    
    Returns 200 only if all dependencies are ready.
    """
    db_ready = await database_manager.health_check()
    cache_ready = await cache_manager.health_check()
    
    if not (db_ready and cache_ready):
        return {"status": "not_ready", "database": db_ready, "cache": cache_ready}
    
    return {"status": "ready"}


@router.get("/health/db")
async def database_health():
    """Check database connectivity specifically."""
    healthy = await database_manager.health_check()
    return {
        "service": "database",
        "status": "connected" if healthy else "disconnected"
    }


@router.get("/health/cache")
async def cache_health():
    """Check Redis connectivity specifically."""
    healthy = await cache_manager.health_check()
    return {
        "service": "cache",
        "status": "connected" if healthy else "disconnected"
    }
