"""
Database Service - Async PostgreSQL Connection Management

Provides:
- Async connection pool management
- Session dependency injection
- Health check utilities
"""

from typing import AsyncGenerator, Optional
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
    AsyncEngine
)
from sqlalchemy import text
import structlog

from src.utils.config import settings

logger = structlog.get_logger(__name__)


class DatabaseManager:
    """
    Manages async PostgreSQL connections using SQLAlchemy.
    
    Features:
    - Connection pooling
    - Async session management
    - Health checks
    """
    
    def __init__(self):
        self.engine: Optional[AsyncEngine] = None
        self.session_factory: Optional[async_sessionmaker[AsyncSession]] = None
    
    async def connect(self) -> None:
        """Initialize database connection pool."""
        logger.info("Connecting to database", url=settings.DATABASE_URL[:30] + "...")
        
        self.engine = create_async_engine(
            settings.DATABASE_URL,
            pool_size=settings.DATABASE_POOL_SIZE,
            max_overflow=settings.DATABASE_MAX_OVERFLOW,
            pool_timeout=settings.DATABASE_POOL_TIMEOUT,
            pool_pre_ping=True,
            echo=settings.DEBUG
        )
        
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False
        )
        
        # Verify connection
        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
        
        logger.info("Database connected successfully")
    
    async def disconnect(self) -> None:
        """Close all database connections."""
        if self.engine:
            await self.engine.dispose()
            logger.info("Database disconnected")
    
    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """Provide a transactional session scope."""
        if not self.session_factory:
            raise RuntimeError("Database not connected")
        
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
    
    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        """Dependency injection for FastAPI."""
        if not self.session_factory:
            raise RuntimeError("Database not connected")
        
        async with self.session_factory() as session:
            try:
                yield session
            finally:
                await session.close()
    
    async def health_check(self) -> bool:
        """Check database connectivity."""
        if not self.engine:
            return False
        
        try:
            async with self.engine.begin() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception as e:
            logger.error("Database health check failed", error=str(e))
            return False


# Global instance
database_manager = DatabaseManager()


# Dependency for FastAPI
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for database sessions."""
    async for session in database_manager.get_session():
        yield session
