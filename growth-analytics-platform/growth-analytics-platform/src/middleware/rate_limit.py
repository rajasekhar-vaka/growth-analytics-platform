"""
Rate Limiting Middleware

Implements token bucket rate limiting using Redis.
"""

from datetime import datetime
from typing import Callable

from fastapi import Request, Response, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
import structlog

from src.services.cache import cache_manager
from src.utils.config import settings

logger = structlog.get_logger(__name__)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Rate limiting middleware using Redis token bucket algorithm.
    
    Limits requests per minute per IP or API key.
    """
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip rate limiting for health checks
        if request.url.path.startswith("/api/v1/health"):
            return await call_next(request)
        
        # Get identifier (API key or IP)
        identifier = request.headers.get(settings.API_KEY_HEADER)
        if not identifier:
            identifier = request.client.host if request.client else "unknown"
        
        # Check rate limit
        allowed = await self._check_rate_limit(identifier)
        
        if not allowed:
            logger.warning("Rate limit exceeded", identifier=identifier)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later."
            )
        
        response = await call_next(request)
        return response
    
    async def _check_rate_limit(self, identifier: str) -> bool:
        """Check if request is within rate limit."""
        if not cache_manager.client:
            return True  # Allow if Redis unavailable
        
        key = f"ratelimit:{identifier}"
        
        try:
            current = await cache_manager.client.incr(key)
            
            if current == 1:
                # First request, set expiry
                await cache_manager.client.expire(key, 60)
            
            return current <= settings.RATE_LIMIT_PER_MINUTE
        except Exception as e:
            logger.error("Rate limit check failed", error=str(e))
            return True  # Allow on error
