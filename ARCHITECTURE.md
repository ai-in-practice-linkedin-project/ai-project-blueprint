# Architecture & Engineering Decisions

## 1. Design Principles
- **Independent repositories:** The local projects directory is only a grouping folder, not a Git repository. Each delivered or generated project owns its own Git history and remote.
- **Single Source of Truth (`pyproject.toml`):** Packaging metadata, dependencies, and tool configurations (`ruff`, `mypy`, `pytest`) live in one PEP 621 file instead of scattered dot-files.
- **Standard Tooling Over Custom Frameworks:** Rather than maintaining a custom rule engine, the blueprint relies on established Python ecosystem tools with clear, non-overlapping responsibilities.
- **Fail-Fast CI Ordering:** Security and fast static checks run before test execution so invalid commits fail in seconds.
- **Deterministic Offline Baseline:** Base CI makes no LLM/provider API calls and needs no API keys, eliminating flakiness and recurring token costs.

## 2. Full Directory Blueprint & Roles

```text
ai-project-blueprint/
├── .github/
│   ├── workflows/
│   │   └── ci.yml                                  # CI pipeline triggered on push/PR to main
│   └── PULL_REQUEST_TEMPLATE.md                    # PR review & contract verification checklist
├── docs/
│   └── adr/
│       └── 0001-standard-tooling-and-offline-ci.md # Architectural decision log
├── evals/
│   ├── README.md                                   # Instructions for semantic LLM evaluations
│   └── dataset.example.jsonl                       # Starter JSONL evaluation cases
├── scripts/
│   ├── bootstrap_project.py                        # Automated project generator, local check runner & GitHub pusher
│   ├── test_bootstrap_ci.py                       # Generator-only CI selection regression tests
│   └── run_mock_demo.py                            # End-to-end offline execution demo
├── src/
│   └── ai_project_blueprint/
│       ├── providers/
│       │   └── __init__.py                         # Future live API adapters (any provider)
│       ├── __init__.py
│       ├── schemas.py                              # Pydantic v2 runtime contracts
│       └── client.py                               # Deterministic mock client
├── tests/
│   ├── fixtures/
│   │   └── sample_response.json                    # Mock LLM JSON response
│   ├── test_schemas.py                             # Schema validation tests
│   └── test_client.py                              # Client integration tests
├── .env.example                                    # Safe template for local environment variables
├── .gitignore
├── release/                                        # Local archive storage, created after successful ZIP installation
├── .python-version                                 # Python version for local gates and CI (3.11)
├── ARCHITECTURE.md
├── bootstrap.ps1                                   # Windows PowerShell entrypoint for bootstrap_project.py
├── AGENTS.md                                       # Working rules for AI assistants
├── agents/github-agent.md                          # Shared GitHub agent (from the orchestrator, pinned)
├── deliverables/git-github.md                      # Shared Git and GitHub procedure (from the orchestrator, pinned)
├── orchestrator.lock                               # Pinned orchestrator commit and SHA-256 of the shared files
├── CLAUDE.md                                       # Imports AGENTS.md for Claude Code
├── .gemini/settings.json                           # Points Gemini CLI to AGENTS.md
├── LICENSE
├── pyproject.toml
├── README.md
└── uv.lock
```

## 3. Component & Tooling Matrix

| Layer / Tool | Location | Responsibility |
| :--- | :--- | :--- |
| **`bootstrap.ps1` / `bootstrap_project.py`** | Root & `scripts/` | Scaffolds a new project, runs local `uv`/`ruff`/`mypy`/`pytest` checks, initializes Git, and pushes to GitHub. |
| **`src/` layout** | `src/ai_project_blueprint/` | Enforces testing against the installed package rather than local working-directory imports. |
| **`uv`** | Local & `.github/workflows/ci.yml` | Deterministic dependency resolution and fast virtual environment setup. |
| **`gitleaks`** | `.github/workflows/ci.yml` | Pinned, license-free CLI scans Git history for leaked API keys and credentials; the CI gate is mandatory. |
| **`ruff`** | `pyproject.toml` (`[tool.ruff]`) | Linting (PEP 8, imports, bugbear, pyupgrade) and code formatting checks. |
| **`mypy --strict`** | `pyproject.toml` (`[tool.mypy]`) | Static type verification across `src/ai_project_blueprint`, `tests` and `scripts`. |
| **`Pydantic v2`** | `src/ai_project_blueprint/schemas.py` | Runtime input/output schema validation acting as a hard contract for LLM payloads. |
| **`OfflineMockClient`** | `src/ai_project_blueprint/client.py` | Deterministic execution adapter backed by `tests/fixtures/sample_response.json`. |
| **`providers/`** | `src/ai_project_blueprint/providers/` | Scaffolded namespace for live LLM provider adapters implementing the same contract. |
| **`evals/`** | `evals/` | Scaffolded workspace for semantic quality evaluations (`promptfoo`, `DeepEval`, `ragas`). |
| **`docs/adr/`** | `docs/adr/` | Lightweight Architecture Decision Records capturing key engineering trade-offs. |
| **`pytest`** | `tests/` | Unit, schema-contract, and offline client tests. |

## 4. End-to-End Automation Flow (Windows → GitHub Actions)

For installation of a delivered ZIP, follow `AGENTS.md` (read directly from the ZIP before extraction). The assistant installs the project beside its archive, verifies the authorized scope, then moves the unchanged distribution ZIP to `release/`. This local directory is ignored by Git and is not copied into generated projects. The flow below is for generating new projects, not for installing delivered ones.

1. **Environment preflight:** The assistant establishes one explicit authorization for the installation scope, checks tools and versions, installs missing tools under that authorization, and verifies Git identity. Publication requires explicit inclusion in that scope, GitHub authentication, exact repository identity and visibility. Covered steps do not require repeated approval; platform prompts and unavailable credentials or secrets remain mandatory when applicable.
2. **Local Bootstrap (`bootstrap.ps1`):** Copies the blueprint into a new directory with renamed package identifiers, installs dev tools via `uv`, and runs `ruff`, `mypy`, `pytest`, and `run_mock_demo.py`.
3. **Initial publication:** Create or validate an empty dedicated remote, verify its owner type and authorized visibility, and require a successful pinned Gitleaks CLI history scan before pushing, regardless of owner type. Use OS credentials without storing secrets in repository files.
4. **Remote CI (`.github/workflows/ci.yml`):** Triggered automatically on `push` and `pull_request` to `main`:
   - **`secret-scan` (`gitleaks`):** Verifies the pinned CLI release SHA-256 and blocks subsequent gates if the Git history scan fails.
   - **`quality-and-tests` (`uv` → `ruff` → `mypy` → `pytest` → demo):** Verifies style, formatting, strict static types, offline tests and the offline demo on a clean runner.

## 5. Test and Production
See [Test vs Production in the README](README.md#test-vs-production).

## 6. How to Extend This Blueprint
1. **Add a live LLM provider:** Implement a new client class inside `src/ai_project_blueprint/providers/` accepting `AnalysisRequest` and returning `AnalysisResponse`.
2. **Configure local secrets:** Copy `.env.example` to `.env` and populate provider API keys locally (`.env` is gitignored and never committed). Load it with `uv run --env-file .env <command>`.
3. **Enable semantic evaluations:** Expand `evals/dataset.example.jsonl` and add an evaluation runner (e.g., `promptfoo` or `DeepEval`) in a separate workflow when testing against live models.
