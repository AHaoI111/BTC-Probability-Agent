from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class Direction(str, Enum):
    UP = "UP"
    DOWN = "DOWN"


class AgentPrediction(BaseModel):
    """Only fields the model is allowed to decide."""

    probability_up: float = Field(ge=0, le=1)
    probability_down: float = Field(ge=0, le=1)
    direction: Direction
    confidence: str = Field(description="LOW, MEDIUM or HIGH")
    thesis: str = Field(min_length=10, max_length=800)
    supporting_evidence: list[str] = Field(min_length=2, max_length=8)
    conflicting_evidence: list[str] = Field(default_factory=list, max_length=6)
    invalidation_conditions: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def validate_probabilities(self) -> "AgentPrediction":
        total = self.probability_up + self.probability_down
        if abs(total - 1.0) > 0.02:
            raise ValueError("probability_up and probability_down must sum to 1")
        self.probability_up /= total
        self.probability_down /= total
        expected = Direction.UP if self.probability_up >= self.probability_down else Direction.DOWN
        if self.direction != expected:
            raise ValueError("direction must match the larger probability")
        self.confidence = self.confidence.upper()
        if self.confidence not in {"LOW", "MEDIUM", "HIGH"}:
            raise ValueError("confidence must be LOW, MEDIUM or HIGH")
        return self


class Signal(BaseModel):
    id: int | None = None
    symbol: str
    created_at: datetime
    expires_at: datetime
    entry_price: float
    prediction: AgentPrediction
    model_provider: str | None = None
    model_name: str | None = None
    strategy_version: str = "2.0-tradeflow"
    exit_price: float | None = None
    actual_direction: Direction | None = None
    is_correct: bool | None = None
    brier_score: float | None = None


class Performance(BaseModel):
    settled_count: int = 0
    accuracy: float | None = None
    mean_brier_score: float | None = None
    up_count: int = 0
    down_count: int = 0
    baseline_accuracy: float | None = None
    mean_log_loss: float | None = None
    expected_calibration_error: float | None = None
    predicted_up_ratio: float | None = None


class CalibrationBucket(BaseModel):
    probability_range: str
    count: int
    mean_confidence: float
    accuracy: float
