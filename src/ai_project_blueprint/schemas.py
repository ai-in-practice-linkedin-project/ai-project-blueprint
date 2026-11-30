from typing import Literal

from pydantic import BaseModel, Field


class AnalysisRequest(BaseModel):
    """Validated input payload sent to an LLM pipeline."""

    task_id: str = Field(..., min_length=1, description="Unique identifier for tracing.")
    input_text: str = Field(..., min_length=1, max_length=10_000)


class AnalysisResponse(BaseModel):
    """Strict output contract enforced on LLM responses."""

    task_id: str = Field(..., min_length=1)
    decision: Literal["approved", "rejected", "needs_review"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    rationale: str = Field(..., min_length=5)
