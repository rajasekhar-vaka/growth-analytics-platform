"""
Growth Analytics Platform - Main Application Entry Point

A high-performance backend system for real-time user analytics,
A/B testing, and growth experimentation.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse
import structlog

from src.api import events, experiments, funnels, flags, health
from src.services.database import database_manager
from src.services.cache import cache_manager
from src.middleware.rate_limit import RateLimitMiddleware
from src.middleware.logging import LoggingMiddleware
from src.utils.config import settings

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer()
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """Application lifecycle manager for startup/shutdown events."""
    # Startup
    logger.info("Starting Growth Analytics Platform", version=settings.APP_VERSION)
    
    await database_manager.connect()
    await cache_manager.connect()
    
    logger.info("All services connected successfully")
    
    yield
    
    # Shutdown
    logger.info("Shutting down Growth Analytics Platform")
    
    await database_manager.disconnect()
    await cache_manager.disconnect()
    
    logger.info("Shutdown complete")


def create_application() -> FastAPI:
    """Factory function to create and configure the FastAPI application."""
    
    app = FastAPI(
        title="Growth Analytics Platform",
        description="High-performance backend for real-time analytics and A/B testing",
        version=settings.APP_VERSION,
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json"
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Custom middleware
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(LoggingMiddleware)
    
    # Register API routers
    app.include_router(health.router, prefix="/api/v1", tags=["Health"])
    app.include_router(events.router, prefix="/api/v1/events", tags=["Events"])
    app.include_router(experiments.router, prefix="/api/v1/experiments", tags=["Experiments"])
    app.include_router(funnels.router, prefix="/api/v1/funnels", tags=["Funnels"])
    app.include_router(flags.router, prefix="/api/v1/flags", tags=["Feature Flags"])
    
    return app


app = create_application()


@app.get("/", include_in_schema=False)
async def root():
    """Root endpoint returning API information."""
    return {
        "name": "Growth Analytics Platform",
        "version": settings.APP_VERSION,
        "docs": "/api/docs",
        "health": "/api/v1/health"
    }
