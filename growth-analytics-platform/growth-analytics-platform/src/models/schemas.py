"""
Pydantic schemas for API request/response validation.

Provides type-safe data validation and serialization for all API endpoints.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, ConfigDict


# ============================================================================
# Event Schemas
# ============================================================================

class EventCreate(BaseModel):
    """Schema for creating a single event."""
    user_id: str = Field(..., min_length=1, max_length=255)
    anonymous_id: Optional[str] = Field(None, max_length=255)
    event_type: str = Field(..., min_length=1, max_length=100)
    properties: Dict[str, Any] = Field(default_factory=dict)
    context: Dict[str, Any] = Field(default_factory=dict)
    timestamp: Optional[datetime] = None
    
    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, v: str) -> str:
        # Allow alphanumeric, underscores, and dots
        if not all(c.isalnum() or c in "_." for c in v):
            raise ValueError("Event type must be alphanumeric with underscores/dots")
        return v.lower()


class EventBatchCreate(BaseModel):
    """Schema for batch event creation."""
    events: List[EventCreate] = Field(..., min_length=1, max_length=1000)


class EventResponse(BaseModel):
    """Schema for event response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    user_id: str
    event_type: str
    properties: Dict[str, Any]
    timestamp: datetime
    received_at: datetime


class EventBatchResponse(BaseModel):
    """Schema for batch event response."""
    processed: int
    failed: int
    errors: List[Dict[str, Any]] = Field(default_factory=list)


# ============================================================================
# Experiment Schemas
# ============================================================================

class ExperimentStatus(str, Enum):
    """Experiment lifecycle status."""
    DRAFT = "draft"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class VariantCreate(BaseModel):
    """Schema for creating an experiment variant."""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    is_control: bool = False
    weight: int = Field(default=50, ge=0, le=100)
    config: Dict[str, Any] = Field(default_factory=dict)


class VariantResponse(BaseModel):
    """Schema for variant response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    name: str
    description: Optional[str]
    is_control: bool
    weight: int
    config: Dict[str, Any]


class ExperimentCreate(BaseModel):
    """Schema for creating an experiment."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    hypothesis: Optional[str] = None
    
    variants: List[VariantCreate] = Field(..., min_length=2)
    
    targeting_rules: Dict[str, Any] = Field(default_factory=dict)
    traffic_percentage: float = Field(default=100.0, ge=0, le=100)
    
    primary_metric: str = Field(..., min_length=1, max_length=100)
    secondary_metrics: List[str] = Field(default_factory=list)
    
    confidence_level: float = Field(default=0.95, ge=0.8, le=0.99)
    minimum_detectable_effect: float = Field(default=0.05, ge=0.01, le=0.5)
    min_sample_size: int = Field(default=100, ge=10)
    
    @field_validator("variants")
    @classmethod
    def validate_variants(cls, v: List[VariantCreate]) -> List[VariantCreate]:
        # Ensure weights sum to 100
        total_weight = sum(variant.weight for variant in v)
        if total_weight != 100:
            raise ValueError(f"Variant weights must sum to 100, got {total_weight}")
        
        # Ensure exactly one control
        controls = sum(1 for variant in v if variant.is_control)
        if controls != 1:
            raise ValueError(f"Exactly one variant must be control, got {controls}")
        
        return v


class ExperimentUpdate(BaseModel):
    """Schema for updating an experiment."""
    description: Optional[str] = None
    hypothesis: Optional[str] = None
    status: Optional[ExperimentStatus] = None
    targeting_rules: Optional[Dict[str, Any]] = None
    traffic_percentage: Optional[float] = Field(None, ge=0, le=100)


class ExperimentResponse(BaseModel):
    """Schema for experiment response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    name: str
    description: Optional[str]
    hypothesis: Optional[str]
    status: ExperimentStatus
    
    variants: List[VariantResponse]
    
    targeting_rules: Dict[str, Any]
    traffic_percentage: float
    
    primary_metric: str
    secondary_metrics: List[str]
    
    confidence_level: float
    min_sample_size: int
    
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]


class AssignmentResponse(BaseModel):
    """Schema for experiment assignment response."""
    experiment_id: UUID
    experiment_name: str
    variant_id: UUID
    variant_name: str
    config: Dict[str, Any]
    assigned_at: datetime


class VariantResultResponse(BaseModel):
    """Schema for variant result in experiment results."""
    variant_id: UUID
    variant_name: str
    is_control: bool
    sample_size: int
    conversions: int
    conversion_rate: float
    relative_improvement: Optional[float]
    p_value: Optional[float]
    confidence_interval: Optional[tuple[float, float]]
    is_significant: bool


class ExperimentResultsResponse(BaseModel):
    """Schema for experiment results response."""
    experiment_id: UUID
    experiment_name: str
    status: ExperimentStatus
    primary_metric: str
    
    results: List[VariantResultResponse]
    
    winner: Optional[str]  # Variant name if significant winner found
    confidence_level: float
    total_participants: int
    
    started_at: Optional[datetime]
    computed_at: datetime


# ============================================================================
# Feature Flag Schemas
# ============================================================================

class TargetingRule(BaseModel):
    """Schema for feature flag targeting rule."""
    attribute: str
    operator: str = Field(..., pattern="^(eq|neq|in|not_in|gt|gte|lt|lte|contains)$")
    values: List[Any]


class FeatureFlagCreate(BaseModel):
    """Schema for creating a feature flag."""
    key: str = Field(..., min_length=1, max_length=100, pattern="^[a-z][a-z0-9_]*$")
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    
    enabled: bool = False
    rollout_percentage: int = Field(default=0, ge=0, le=100)
    
    targeting_rules: List[TargetingRule] = Field(default_factory=list)
    default_value: Any = False
    
    environment: str = Field(default="production", max_length=50)


class FeatureFlagUpdate(BaseModel):
    """Schema for updating a feature flag."""
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = None
    enabled: Optional[bool] = None
    rollout_percentage: Optional[int] = Field(None, ge=0, le=100)
    targeting_rules: Optional[List[TargetingRule]] = None
    default_value: Optional[Any] = None


class FeatureFlagResponse(BaseModel):
    """Schema for feature flag response."""
    model_config = ConfigDict(from_attributes=True)
    
    id: UUID
    key: str
    name: str
    description: Optional[str]
    enabled: bool
    rollout_percentage: int
    targeting_rules: List[Dict[str, Any]]
    default_value: Any
    environment: str
    created_at: datetime
    updated_at: datetime


class FlagEvaluationRequest(BaseModel):
    """Schema for flag evaluation request."""
    user_id: str
    attributes: Dict[str, Any] = Field(default_factory=dict)


class FlagEvaluationResponse(BaseModel):
    """Schema for flag evaluation response."""
    key: str
    enabled: bool
    value: Any
    reason: str  # "targeting_match", "rollout", "default", "disabled"


# ============================================================================
# Funnel Schemas
# ============================================================================

class FunnelStep(BaseModel):
    """Schema for a funnel step."""
    event_type: str
    filters: Dict[str, Any] = Field(default_factory=dict)


class FunnelAnalyzeRequest(BaseModel):
    """Schema for funnel analysis request."""
    name: Optional[str] = None
    steps: List[FunnelStep] = Field(..., min_length=2, max_length=10)
    
    date_range: Dict[str, str]  # {"start": "2024-01-01", "end": "2024-01-31"}
    filters: Dict[str, Any] = Field(default_factory=dict)
    
    conversion_window: int = Field(default=604800, ge=60)  # Default 7 days in seconds
    
    # Optional breakdown
    group_by: Optional[str] = None


class FunnelStepResult(BaseModel):
    """Schema for funnel step result."""
    step_number: int
    event_type: str
    users: int
    conversion_rate: float  # From step 1
    step_conversion_rate: float  # From previous step
    drop_off_rate: float
    median_time_to_convert: Optional[float]  # Seconds from previous step


class FunnelAnalyzeResponse(BaseModel):
    """Schema for funnel analysis response."""
    name: Optional[str]
    steps: List[FunnelStepResult]
    
    overall_conversion_rate: float
    total_users_entered: int
    total_users_converted: int
    
    median_time_to_convert: Optional[float]  # Total funnel
    
    date_range: Dict[str, str]
    computed_at: datetime


# ============================================================================
# Common Schemas
# ============================================================================

class PaginationParams(BaseModel):
    """Schema for pagination parameters."""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class PaginatedResponse(BaseModel):
    """Schema for paginated response."""
    items: List[Any]
    total: int
    page: int
    page_size: int
    total_pages: int


class HealthResponse(BaseModel):
    """Schema for health check response."""
    status: str
    version: str
    database: str
    cache: str
    timestamp: datetime
