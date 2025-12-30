"""
Database models for the Growth Analytics Platform.

Defines SQLAlchemy ORM models for events, experiments, funnels, and feature flags.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum
import uuid

from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, 
    ForeignKey, JSON, Text, Index, Enum as SQLEnum
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship, DeclarativeBase
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    """Base class for all database models."""
    pass


class ExperimentStatus(str, Enum):
    """Experiment lifecycle status."""
    DRAFT = "draft"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class Event(Base):
    """
    User event tracking model.
    
    Stores all user interactions and behaviors for analytics processing.
    Optimized for high-volume writes with TimescaleDB hypertable support.
    """
    __tablename__ = "events"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String(255), nullable=False, index=True)
    anonymous_id = Column(String(255), nullable=True, index=True)
    event_type = Column(String(100), nullable=False, index=True)
    properties = Column(JSONB, default=dict)
    context = Column(JSONB, default=dict)  # Device, location, etc.
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    received_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Experiment tracking
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("experiments.id"), nullable=True)
    variant_id = Column(UUID(as_uuid=True), ForeignKey("variants.id"), nullable=True)
    
    __table_args__ = (
        Index("ix_events_user_timestamp", "user_id", "timestamp"),
        Index("ix_events_type_timestamp", "event_type", "timestamp"),
        Index("ix_events_properties", "properties", postgresql_using="gin"),
    )


class Experiment(Base):
    """
    A/B Test experiment model.
    
    Manages experiment configuration, lifecycle, and statistical settings.
    """
    __tablename__ = "experiments"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    hypothesis = Column(Text, nullable=True)
    
    status = Column(SQLEnum(ExperimentStatus), default=ExperimentStatus.DRAFT, index=True)
    
    # Targeting
    targeting_rules = Column(JSONB, default=dict)
    traffic_percentage = Column(Float, default=100.0)  # % of eligible users
    
    # Statistical settings
    confidence_level = Column(Float, default=0.95)
    minimum_detectable_effect = Column(Float, default=0.05)
    min_sample_size = Column(Integer, default=100)
    
    # Metrics to track
    primary_metric = Column(String(100), nullable=False)
    secondary_metrics = Column(JSONB, default=list)
    
    # Lifecycle timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    variants = relationship("Variant", back_populates="experiment", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index("ix_experiments_status_created", "status", "created_at"),
    )


class Variant(Base):
    """
    Experiment variant (control or treatment).
    
    Each experiment has multiple variants with configurable traffic weights.
    """
    __tablename__ = "variants"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("experiments.id"), nullable=False)
    
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    is_control = Column(Boolean, default=False)
    weight = Column(Integer, default=50)  # Traffic allocation weight
    
    # Variant-specific configuration
    config = Column(JSONB, default=dict)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    experiment = relationship("Experiment", back_populates="variants")
    
    __table_args__ = (
        Index("ix_variants_experiment", "experiment_id"),
    )


class ExperimentAssignment(Base):
    """
    User-to-variant assignment tracking.
    
    Ensures consistent user experience by persisting assignments.
    """
    __tablename__ = "experiment_assignments"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("experiments.id"), nullable=False)
    variant_id = Column(UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False)
    user_id = Column(String(255), nullable=False)
    
    assigned_at = Column(DateTime(timezone=True), server_default=func.now())
    context = Column(JSONB, default=dict)  # Assignment context (device, etc.)
    
    __table_args__ = (
        Index("ix_assignments_user_experiment", "user_id", "experiment_id", unique=True),
        Index("ix_assignments_experiment_variant", "experiment_id", "variant_id"),
    )


class ExperimentResult(Base):
    """
    Aggregated experiment results and statistical analysis.
    
    Stores pre-computed metrics for fast dashboard queries.
    """
    __tablename__ = "experiment_results"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("experiments.id"), nullable=False)
    variant_id = Column(UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False)
    metric_name = Column(String(100), nullable=False)
    
    # Aggregate statistics
    sample_size = Column(Integer, default=0)
    conversions = Column(Integer, default=0)
    conversion_rate = Column(Float, default=0.0)
    
    # For continuous metrics
    mean_value = Column(Float, nullable=True)
    std_deviation = Column(Float, nullable=True)
    
    # Statistical significance
    p_value = Column(Float, nullable=True)
    confidence_interval_low = Column(Float, nullable=True)
    confidence_interval_high = Column(Float, nullable=True)
    is_significant = Column(Boolean, default=False)
    
    # Relative improvement vs control
    relative_improvement = Column(Float, nullable=True)
    
    computed_at = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        Index("ix_results_experiment_metric", "experiment_id", "metric_name"),
    )


class FeatureFlag(Base):
    """
    Feature flag for gradual rollouts and instant kill switches.
    
    Supports percentage-based rollouts and targeting rules.
    """
    __tablename__ = "feature_flags"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(100), nullable=False, unique=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    
    enabled = Column(Boolean, default=False)
    rollout_percentage = Column(Integer, default=0)  # 0-100
    
    # Targeting rules (JSON array of conditions)
    targeting_rules = Column(JSONB, default=list)
    
    # Default value when flag is disabled or user not targeted
    default_value = Column(JSONB, default=False)
    
    # Environment-specific settings
    environment = Column(String(50), default="production", index=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    __table_args__ = (
        Index("ix_flags_key_environment", "key", "environment", unique=True),
    )


class Funnel(Base):
    """
    Funnel definition for conversion analysis.
    
    Defines ordered sequence of events that constitute a conversion funnel.
    """
    __tablename__ = "funnels"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    
    # Ordered list of event types that define the funnel
    steps = Column(JSONB, nullable=False)  # [{"event_type": "...", "filters": {...}}]
    
    # Time window for funnel completion (in seconds)
    conversion_window = Column(Integer, default=86400 * 7)  # 7 days default
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class UserSegment(Base):
    """
    User segment definition for targeting and analysis.
    
    Segments can be used for experiment targeting and cohort analysis.
    """
    __tablename__ = "user_segments"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    
    # Segment definition rules
    rules = Column(JSONB, nullable=False)
    
    # Cached segment membership count
    estimated_size = Column(Integer, default=0)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
