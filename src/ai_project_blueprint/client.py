import json
from pathlib import Path

from ai_project_blueprint.schemas import AnalysisRequest, AnalysisResponse


class OfflineMockClient:
    """Deterministic client reading structured responses from a local fixture."""

    def __init__(self, fixture_path: Path) -> None:
        self._fixture_path = fixture_path

    def analyze(self, request: AnalysisRequest) -> AnalysisResponse:
        raw_payload = json.loads(self._fixture_path.read_text(encoding="utf-8"))
        raw_payload["task_id"] = request.task_id
        return AnalysisResponse.model_validate(raw_payload)
