"""
Cache Service - Redis Connection Management

Provides:
- Async Redis connection management
- Key-value caching with TTL
- Atomic operations
- Health check utilities
"""

from typing import Optional, Any, Dict
import json

import redis.asyncio as redis
import structlog

from src.utils.config import settings

logger = structlog.get_logger(__name__)


class CacheManager:
    """
    Manages async Redis connections for caching.
    
    Features:
    - Connection pooling
    - JSON serialization
    - TTL management
    - Atomic operations
    """
    
    def __init__(self):
        self.client: Optional[redis.Redis] = None
        self._pool: Optional[redis.ConnectionPool] = None
    
    async def connect(self) -> None:
        """Initialize Redis connection pool."""
        logger.info("Connecting to Redis", url=settings.REDIS_URL[:20] + "...")
        
        self._pool = redis.ConnectionPool.from_url(
            settings.REDIS_URL,
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            decode_responses=True
        )
        
        self.client = redis.Redis(connection_pool=self._pool)
        
        # Verify connection
        await self.client.ping()
        
        logger.info("Redis connected successfully")
    
    async def disconnect(self) -> None:
        """Close all Redis connections."""
        if self.client:
            await self.client.close()
        if self._pool:
            await self._pool.disconnect()
        logger.info("Redis disconnected")
    
    async def get(self, key: str) -> Optional[Any]:
        """
        Get a value from cache.
        
        Args:
            key: Cache key
            
        Returns:
            Cached value or None if not found
        """
        if not self.client:
            return None
        
        value = await self.client.get(key)
        if value:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return None
    
    async def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[int] = None
    ) -> bool:
        """
        Set a value in cache.
        
        Args:
            key: Cache key
            value: Value to cache (will be JSON serialized)
            ttl: Time-to-live in seconds
            
        Returns:
            True if successful
        """
        if not self.client:
            return False
        
        ttl = ttl or settings.CACHE_TTL_SECONDS
        
        try:
            serialized = json.dumps(value, default=str)
            await self.client.setex(key, ttl, serialized)
            return True
        except Exception as e:
            logger.error("Cache set failed", key=key, error=str(e))
            return False
    
    async def delete(self, key: str) -> bool:
        """
        Delete a key from cache.
        
        Args:
            key: Cache key
            
        Returns:
            True if key was deleted
        """
        if not self.client:
            return False
        
        result = await self.client.delete(key)
        return result > 0
    
    async def delete_pattern(self, pattern: str) -> int:
        """
        Delete all keys matching a pattern.
        
        Args:
            pattern: Key pattern (e.g., "user:*")
            
        Returns:
            Number of keys deleted
        """
        if not self.client:
            return 0
        
        count = 0
        async for key in self.client.scan_iter(match=pattern):
            await self.client.delete(key)
            count += 1
        
        return count
    
    async def incr(self, key: str, amount: int = 1) -> int:
        """
        Increment a counter.
        
        Args:
            key: Counter key
            amount: Increment amount
            
        Returns:
            New counter value
        """
        if not self.client:
            return 0
        
        return await self.client.incrby(key, amount)
    
    async def get_many(self, keys: list[str]) -> Dict[str, Any]:
        """
        Get multiple values from cache.
        
        Args:
            keys: List of cache keys
            
        Returns:
            Dictionary of key -> value
        """
        if not self.client or not keys:
            return {}
        
        values = await self.client.mget(keys)
        result = {}
        
        for key, value in zip(keys, values):
            if value:
                try:
                    result[key] = json.loads(value)
                except json.JSONDecodeError:
                    result[key] = value
        
        return result
    
    async def set_many(
        self,
        items: Dict[str, Any],
        ttl: Optional[int] = None
    ) -> bool:
        """
        Set multiple values in cache.
        
        Args:
            items: Dictionary of key -> value
            ttl: Time-to-live in seconds
            
        Returns:
            True if successful
        """
        if not self.client or not items:
            return False
        
        ttl = ttl or settings.CACHE_TTL_SECONDS
        
        pipe = self.client.pipeline()
        for key, value in items.items():
            serialized = json.dumps(value, default=str)
            pipe.setex(key, ttl, serialized)
        
        await pipe.execute()
        return True
    
    async def health_check(self) -> bool:
        """Check Redis connectivity."""
        if not self.client:
            return False
        
        try:
            await self.client.ping()
            return True
        except Exception as e:
            logger.error("Redis health check failed", error=str(e))
            return False


# Global instance
cache_manager = CacheManager()
