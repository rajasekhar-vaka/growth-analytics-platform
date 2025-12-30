"""
Experiment Service - A/B Testing Engine

Provides comprehensive A/B testing functionality including:
- Experiment lifecycle management
- Consistent user bucketing using MurmurHash3
- Statistical significance calculations
- Automatic winner detection

This is the core of the growth analytics platform's experimentation capabilities.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from uuid import UUID
import math

import mmh3
import numpy as np
from scipy import stats
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func
from sqlalchemy.orm import selectinload
import structlog

from src.models.database import (
    Experiment, Variant, ExperimentAssignment, ExperimentResult,
    Event, ExperimentStatus
)
from src.models.schemas import (
    ExperimentCreate, ExperimentUpdate, VariantCreate,
    ExperimentResponse, AssignmentResponse, ExperimentResultsResponse,
    VariantResultResponse
)
from src.services.cache import cache_manager
from src.utils.config import settings

logger = structlog.get_logger(__name__)


class ExperimentService:
    """
    Service for managing A/B test experiments.
    
    Handles experiment CRUD operations, user assignment, and statistical analysis.
    """
    
    BUCKET_COUNT = 10000  # Number of buckets for consistent hashing
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    # ========================================================================
    # Experiment CRUD Operations
    # ========================================================================
    
    async def create_experiment(self, data: ExperimentCreate) -> Experiment:
        """
        Create a new A/B test experiment.
        
        Args:
            data: Experiment creation data including variants
            
        Returns:
            Created experiment with variants
        """
        logger.info("Creating experiment", name=data.name)
        
        # Create experiment
        experiment = Experiment(
            name=data.name,
            description=data.description,
            hypothesis=data.hypothesis,
            targeting_rules=data.targeting_rules,
            traffic_percentage=data.traffic_percentage,
            primary_metric=data.primary_metric,
            secondary_metrics=data.secondary_metrics,
            confidence_level=data.confidence_level,
            minimum_detectable_effect=data.minimum_detectable_effect,
            min_sample_size=data.min_sample_size,
            status=ExperimentStatus.DRAFT
        )
        
        # Create variants
        for variant_data in data.variants:
            variant = Variant(
                name=variant_data.name,
                description=variant_data.description,
                is_control=variant_data.is_control,
                weight=variant_data.weight,
                config=variant_data.config
            )
            experiment.variants.append(variant)
        
        self.db.add(experiment)
        await self.db.commit()
        await self.db.refresh(experiment)
        
        logger.info("Experiment created", experiment_id=str(experiment.id))
        return experiment
    
    async def get_experiment(self, experiment_id: UUID) -> Optional[Experiment]:
        """Get experiment by ID with variants."""
        result = await self.db.execute(
            select(Experiment)
            .options(selectinload(Experiment.variants))
            .where(Experiment.id == experiment_id)
        )
        return result.scalar_one_or_none()
    
    async def get_experiment_by_name(self, name: str) -> Optional[Experiment]:
        """Get experiment by name with variants."""
        result = await self.db.execute(
            select(Experiment)
            .options(selectinload(Experiment.variants))
            .where(Experiment.name == name)
        )
        return result.scalar_one_or_none()
    
    async def list_experiments(
        self,
        status: Optional[ExperimentStatus] = None,
        limit: int = 20,
        offset: int = 0
    ) -> Tuple[List[Experiment], int]:
        """List experiments with optional status filter."""
        query = select(Experiment).options(selectinload(Experiment.variants))
        count_query = select(func.count(Experiment.id))
        
        if status:
            query = query.where(Experiment.status == status)
            count_query = count_query.where(Experiment.status == status)
        
        query = query.order_by(Experiment.created_at.desc()).limit(limit).offset(offset)
        
        result = await self.db.execute(query)
        count_result = await self.db.execute(count_query)
        
        return result.scalars().all(), count_result.scalar()
    
    async def update_experiment(
        self,
        experiment_id: UUID,
        data: ExperimentUpdate
    ) -> Optional[Experiment]:
        """Update experiment properties."""
        experiment = await self.get_experiment(experiment_id)
        if not experiment:
            return None
        
        update_data = data.model_dump(exclude_unset=True)
        
        # Handle status transitions
        if "status" in update_data:
            new_status = update_data["status"]
            if new_status == ExperimentStatus.RUNNING and experiment.status == ExperimentStatus.DRAFT:
                experiment.started_at = datetime.utcnow()
            elif new_status == ExperimentStatus.COMPLETED and experiment.status == ExperimentStatus.RUNNING:
                experiment.ended_at = datetime.utcnow()
        
        for field, value in update_data.items():
            setattr(experiment, field, value)
        
        await self.db.commit()
        await self.db.refresh(experiment)
        
        # Invalidate cache
        await cache_manager.delete(f"experiment:{experiment_id}")
        
        logger.info("Experiment updated", experiment_id=str(experiment_id), updates=update_data)
        return experiment
    
    async def start_experiment(self, experiment_id: UUID) -> Optional[Experiment]:
        """Start a draft experiment."""
        return await self.update_experiment(
            experiment_id,
            ExperimentUpdate(status=ExperimentStatus.RUNNING)
        )
    
    async def stop_experiment(self, experiment_id: UUID) -> Optional[Experiment]:
        """Stop a running experiment."""
        return await self.update_experiment(
            experiment_id,
            ExperimentUpdate(status=ExperimentStatus.COMPLETED)
        )
    
    # ========================================================================
    # User Assignment (Consistent Bucketing)
    # ========================================================================
    
    async def assign_user(
        self,
        experiment_id: UUID,
        user_id: str,
        context: Optional[Dict[str, Any]] = None
    ) -> Optional[AssignmentResponse]:
        """
        Assign a user to an experiment variant.
        
        Uses MurmurHash3 for consistent bucketing - the same user always
        gets the same variant for a given experiment.
        
        Args:
            experiment_id: Experiment to assign to
            user_id: User identifier
            context: Optional context (device, location, etc.)
            
        Returns:
            Assignment details or None if experiment not running
        """
        # Check cache first
        cache_key = f"assignment:{experiment_id}:{user_id}"
        cached = await cache_manager.get(cache_key)
        if cached:
            return AssignmentResponse(**cached)
        
        # Get experiment
        experiment = await self.get_experiment(experiment_id)
        if not experiment or experiment.status != ExperimentStatus.RUNNING:
            logger.warning("Assignment failed - experiment not running",
                         experiment_id=str(experiment_id))
            return None
        
        # Check for existing assignment
        existing = await self.db.execute(
            select(ExperimentAssignment)
            .where(and_(
                ExperimentAssignment.experiment_id == experiment_id,
                ExperimentAssignment.user_id == user_id
            ))
        )
        assignment = existing.scalar_one_or_none()
        
        if assignment:
            # Return existing assignment
            variant = next(v for v in experiment.variants if v.id == assignment.variant_id)
        else:
            # Check if user is in traffic allocation
            if not self._is_user_in_traffic(user_id, experiment_id, experiment.traffic_percentage):
                logger.debug("User not in traffic allocation", user_id=user_id)
                return None
            
            # Check targeting rules
            if not self._evaluate_targeting(context or {}, experiment.targeting_rules):
                logger.debug("User does not match targeting rules", user_id=user_id)
                return None
            
            # Assign to variant using consistent hashing
            variant = self._select_variant(user_id, experiment_id, experiment.variants)
            
            # Persist assignment
            assignment = ExperimentAssignment(
                experiment_id=experiment_id,
                variant_id=variant.id,
                user_id=user_id,
                context=context or {}
            )
            self.db.add(assignment)
            await self.db.commit()
            
            logger.info("User assigned to variant",
                       user_id=user_id,
                       experiment=experiment.name,
                       variant=variant.name)
        
        response = AssignmentResponse(
            experiment_id=experiment.id,
            experiment_name=experiment.name,
            variant_id=variant.id,
            variant_name=variant.name,
            config=variant.config,
            assigned_at=assignment.assigned_at
        )
        
        # Cache assignment
        await cache_manager.set(
            cache_key,
            response.model_dump(mode="json"),
            ttl=settings.EXPERIMENT_CACHE_TTL
        )
        
        return response
    
    def _is_user_in_traffic(
        self,
        user_id: str,
        experiment_id: UUID,
        traffic_percentage: float
    ) -> bool:
        """
        Determine if user is in the experiment's traffic allocation.
        
        Uses separate hash to ensure traffic allocation is independent
        from variant assignment.
        """
        hash_input = f"{user_id}:{experiment_id}:traffic"
        bucket = mmh3.hash(hash_input, signed=False) % self.BUCKET_COUNT
        threshold = int(traffic_percentage * self.BUCKET_COUNT / 100)
        return bucket < threshold
    
    def _select_variant(
        self,
        user_id: str,
        experiment_id: UUID,
        variants: List[Variant]
    ) -> Variant:
        """
        Select variant for user using consistent hashing.
        
        MurmurHash3 ensures:
        - Same user always gets same variant
        - Even distribution across variants
        - No bias from user ID patterns
        """
        hash_input = f"{user_id}:{experiment_id}:variant"
        bucket = mmh3.hash(hash_input, signed=False) % self.BUCKET_COUNT
        
        # Sort variants by ID for consistency
        sorted_variants = sorted(variants, key=lambda v: str(v.id))
        
        # Find variant based on cumulative weights
        cumulative = 0
        for variant in sorted_variants:
            cumulative += variant.weight * self.BUCKET_COUNT // 100
            if bucket < cumulative:
                return variant
        
        # Fallback to last variant (shouldn't happen with proper weights)
        return sorted_variants[-1]
    
    def _evaluate_targeting(
        self,
        context: Dict[str, Any],
        rules: Dict[str, Any]
    ) -> bool:
        """
        Evaluate targeting rules against user context.
        
        Supports operators: eq, neq, in, not_in, gt, gte, lt, lte, contains
        """
        if not rules:
            return True
        
        for attribute, condition in rules.items():
            value = context.get(attribute)
            
            if isinstance(condition, dict):
                operator = condition.get("operator", "eq")
                target = condition.get("value")
                
                if operator == "eq" and value != target:
                    return False
                elif operator == "neq" and value == target:
                    return False
                elif operator == "in" and value not in target:
                    return False
                elif operator == "not_in" and value in target:
                    return False
                elif operator == "gt" and not (value and value > target):
                    return False
                elif operator == "gte" and not (value and value >= target):
                    return False
                elif operator == "lt" and not (value and value < target):
                    return False
                elif operator == "lte" and not (value and value <= target):
                    return False
                elif operator == "contains" and target not in str(value or ""):
                    return False
            else:
                # Simple equality
                if value != condition:
                    return False
        
        return True
    
    # ========================================================================
    # Statistical Analysis
    # ========================================================================
    
    async def get_results(self, experiment_id: UUID) -> Optional[ExperimentResultsResponse]:
        """
        Calculate and return experiment results with statistical analysis.
        
        Performs:
        - Conversion rate calculations
        - Chi-squared test for significance
        - Confidence interval estimation
        - Winner detection
        """
        experiment = await self.get_experiment(experiment_id)
        if not experiment:
            return None
        
        # Get assignments per variant
        assignments_query = await self.db.execute(
            select(
                ExperimentAssignment.variant_id,
                func.count(ExperimentAssignment.id).label("count")
            )
            .where(ExperimentAssignment.experiment_id == experiment_id)
            .group_by(ExperimentAssignment.variant_id)
        )
        assignments_by_variant = {
            row.variant_id: row.count for row in assignments_query
        }
        
        # Get conversions per variant (events matching primary metric)
        conversions_query = await self.db.execute(
            select(
                Event.variant_id,
                func.count(func.distinct(Event.user_id)).label("conversions")
            )
            .where(and_(
                Event.experiment_id == experiment_id,
                Event.event_type == experiment.primary_metric
            ))
            .group_by(Event.variant_id)
        )
        conversions_by_variant = {
            row.variant_id: row.conversions for row in conversions_query
        }
        
        # Calculate results for each variant
        variant_results = []
        control_result = None
        
        for variant in experiment.variants:
            sample_size = assignments_by_variant.get(variant.id, 0)
            conversions = conversions_by_variant.get(variant.id, 0)
            conversion_rate = conversions / sample_size if sample_size > 0 else 0
            
            result = {
                "variant_id": variant.id,
                "variant_name": variant.name,
                "is_control": variant.is_control,
                "sample_size": sample_size,
                "conversions": conversions,
                "conversion_rate": conversion_rate,
                "relative_improvement": None,
                "p_value": None,
                "confidence_interval": None,
                "is_significant": False
            }
            
            if variant.is_control:
                control_result = result
            
            variant_results.append(result)
        
        # Calculate statistical significance vs control
        if control_result and control_result["sample_size"] >= experiment.min_sample_size:
            for result in variant_results:
                if result["is_control"]:
                    continue
                
                if result["sample_size"] >= experiment.min_sample_size:
                    # Calculate relative improvement
                    if control_result["conversion_rate"] > 0:
                        result["relative_improvement"] = (
                            (result["conversion_rate"] - control_result["conversion_rate"])
                            / control_result["conversion_rate"]
                        )
                    
                    # Chi-squared test for proportions
                    p_value = self._chi_squared_test(
                        control_result["conversions"],
                        control_result["sample_size"],
                        result["conversions"],
                        result["sample_size"]
                    )
                    result["p_value"] = p_value
                    result["is_significant"] = p_value < (1 - experiment.confidence_level)
                    
                    # Confidence interval for difference
                    ci = self._confidence_interval(
                        control_result["conversion_rate"],
                        control_result["sample_size"],
                        result["conversion_rate"],
                        result["sample_size"],
                        experiment.confidence_level
                    )
                    result["confidence_interval"] = ci
        
        # Determine winner
        winner = None
        significant_results = [
            r for r in variant_results
            if r["is_significant"] and r["relative_improvement"] and r["relative_improvement"] > 0
        ]
        if significant_results:
            best = max(significant_results, key=lambda r: r["relative_improvement"])
            winner = best["variant_name"]
        
        total_participants = sum(r["sample_size"] for r in variant_results)
        
        return ExperimentResultsResponse(
            experiment_id=experiment.id,
            experiment_name=experiment.name,
            status=experiment.status,
            primary_metric=experiment.primary_metric,
            results=[VariantResultResponse(**r) for r in variant_results],
            winner=winner,
            confidence_level=experiment.confidence_level,
            total_participants=total_participants,
            started_at=experiment.started_at,
            computed_at=datetime.utcnow()
        )
    
    def _chi_squared_test(
        self,
        control_conversions: int,
        control_total: int,
        treatment_conversions: int,
        treatment_total: int
    ) -> float:
        """
        Perform chi-squared test for difference in proportions.
        
        Returns p-value for the null hypothesis that conversion rates are equal.
        """
        if control_total == 0 or treatment_total == 0:
            return 1.0
        
        # Observed values
        observed = np.array([
            [control_conversions, control_total - control_conversions],
            [treatment_conversions, treatment_total - treatment_conversions]
        ])
        
        # Handle edge cases
        if observed.min() < 0 or observed.sum() == 0:
            return 1.0
        
        try:
            chi2, p_value, dof, expected = stats.chi2_contingency(observed)
            return p_value
        except ValueError:
            return 1.0
    
    def _confidence_interval(
        self,
        p1: float,
        n1: int,
        p2: float,
        n2: int,
        confidence: float
    ) -> Tuple[float, float]:
        """
        Calculate confidence interval for difference in proportions.
        
        Uses normal approximation with continuity correction.
        """
        if n1 == 0 or n2 == 0:
            return (0.0, 0.0)
        
        diff = p2 - p1
        
        # Standard error
        se = math.sqrt(
            (p1 * (1 - p1) / n1) + (p2 * (1 - p2) / n2)
        )
        
        # Z-score for confidence level
        z = stats.norm.ppf((1 + confidence) / 2)
        
        margin = z * se
        
        return (diff - margin, diff + margin)
    
    async def calculate_required_sample_size(
        self,
        baseline_rate: float,
        minimum_detectable_effect: float,
        confidence_level: float = 0.95,
        power: float = 0.8
    ) -> int:
        """
        Calculate required sample size per variant.
        
        Uses standard formula for two-proportion comparison.
        
        Args:
            baseline_rate: Expected conversion rate for control
            minimum_detectable_effect: Minimum relative improvement to detect
            confidence_level: Statistical confidence level
            power: Statistical power (1 - Type II error rate)
            
        Returns:
            Required sample size per variant
        """
        p1 = baseline_rate
        p2 = baseline_rate * (1 + minimum_detectable_effect)
        
        # Z-scores
        z_alpha = stats.norm.ppf(1 - (1 - confidence_level) / 2)
        z_beta = stats.norm.ppf(power)
        
        # Pooled proportion
        p_bar = (p1 + p2) / 2
        
        # Sample size formula
        numerator = (z_alpha * math.sqrt(2 * p_bar * (1 - p_bar)) +
                    z_beta * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
        denominator = (p2 - p1) ** 2
        
        if denominator == 0:
            return 0
        
        return int(math.ceil(numerator / denominator))
