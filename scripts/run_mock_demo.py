"""Minimal runnable entrypoint demonstrating the offline contract pipeline."""

from pathlib import Path

from ai_project_blueprint.client import OfflineMockClient
from ai_project_blueprint.schemas import AnalysisRequest


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    fixture_path = repo_root / "tests" / "fixtures" / "sample_response.json"

    client = OfflineMockClient(fixture_path=fixture_path)
    request = AnalysisRequest(
        task_id="demo-001",
        input_text="Validate contract execution in offline mode.",
    )
    response = client.analyze(request)
    print(response.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
