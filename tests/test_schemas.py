import pytest
from pydantic import ValidationError

from ai_project_blueprint.schemas import AnalysisRequest, AnalysisResponse


def test_valid_response_passes_contract() -> None:
    response = AnalysisResponse(
        task_id="req-001",
        decision="approved",
        confidence=0.88,
        rationale="All checks passed successfully.",
    )
    assert response.decision == "approved"


def test_invalid_confidence_rejected() -> None:
    with pytest.raises(ValidationError):
        AnalysisResponse(
            task_id="req-002",
            decision="approved",
            confidence=1.5,
            rationale="Confidence out of bounds.",
        )


def test_invalid_decision_literal_rejected() -> None:
    with pytest.raises(ValidationError):
        AnalysisResponse(
            task_id="req-003",
            decision="maybe",  # type: ignore[arg-type]
            confidence=0.5,
            rationale="Unsupported decision label.",
        )


def test_empty_request_rejected() -> None:
    with pytest.raises(ValidationError):
        AnalysisRequest(task_id="", input_text="hello")
