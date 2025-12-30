"""
Configuration settings for the Growth Analytics Platform.

Uses pydantic-settings for type-safe configuration management
with environment variable support.
"""

from typing import List
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True
    )
    
    # Application
    APP_NAME: str = "Growth Analytics Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"
    
    # API
    API_KEY_SECRET: str = "change-me-in-production"
    API_KEY_HEADER: str = "X-API-Key"
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 1000
    RATE_LIMIT_BURST: int = 100
    
    # CORS
    CORS_ORIGINS: List[str] = ["*"]
    
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/growth_analytics"
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_POOL_TIMEOUT: int = 30
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_MAX_CONNECTIONS: int = 50
    CACHE_TTL_SECONDS: int = 300
    
    # Kafka
    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:9092"
    KAFKA_TOPIC_EVENTS: str = "growth_events"
    KAFKA_CONSUMER_GROUP: str = "growth_analytics_consumer"
    KAFKA_BATCH_SIZE: int = 1000
    KAFKA_LINGER_MS: int = 100
    
    # Experiment Settings
    EXPERIMENT_CACHE_TTL: int = 60
    DEFAULT_CONFIDENCE_LEVEL: float = 0.95
    MIN_SAMPLE_SIZE: int = 100
    
    # Feature Flags
    FLAG_CACHE_TTL: int = 30
    DEFAULT_ROLLOUT_PERCENTAGE: int = 0
    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()
