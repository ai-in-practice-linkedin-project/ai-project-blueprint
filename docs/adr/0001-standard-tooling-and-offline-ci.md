# ADR-0001: Standard Python Tooling & Offline-First CI Baseline

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
AI/LLM repositories require strict input/output contract validation and automated CI gates without introducing custom rule engines or recurring API token costs on every commit.

## Decision
1. Use standard Python ecosystem tools configured in a single `pyproject.toml` (`uv`, `ruff`, `mypy --strict`, `Pydantic v2`, `pytest`, `gitleaks`).
2. Default to an `OfflineMockClient` backed by deterministic JSON fixtures for all base CI runs.
3. Defer live LLM provider adapters and semantic evaluation suites (`evals/`) until concrete project requirements demand them.

## Consequences
- Zero external API dependency or token spend in base CI.
- Every structural or contract regression is caught automatically on push/PR.
- Live provider integrations can be added later behind the existing `AnalysisRequest -> AnalysisResponse` contract.
