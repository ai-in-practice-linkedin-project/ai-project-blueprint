# ai-project-blueprint

Standardized, contract-first Python blueprint for AI/LLM applications with automated local verification and GitHub Actions CI gates (Windows-ready).

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full directory layout, component responsibilities, and CI gate rationale.

## Supported assistants

The rules are in `AGENTS.md`. Codex reads it directly; `CLAUDE.md` imports it for Claude Code and
`.gemini/settings.json` points Gemini CLI to it. With any other assistant, ask it to read `AGENTS.md` first.

## Install a delivered ZIP (AI-assisted)

Place the ZIP in your local projects directory (for example `C:\projects\ai-in-practice\`). Ask an AI assistant with access to that filesystem and a terminal to install the ZIP according to the **Install a delivered project from a ZIP** section of `AGENTS.md`, which it must read directly from the archive before extraction. No separate installer is required. This installs the delivered project itself; use the Quickstart below only to generate a different project.

The assistant creates a sibling directory named after the project, without the release version, runs the required checks and initializes the project's own Git repository. The enclosing projects directory must not itself be a Git repository. After successful verification of the authorized scope, it moves the original ZIP into the project's ignored `release/` directory and verifies its SHA-256. Existing destinations and archives are never overwritten. On failure, the assistant stops and reports the actual state; the ZIP is not archived before successful verification. The assistant establishes one explicit authorization for the installation scope at the start, including remote publication only when explicitly requested and authorized for the exact repository and visibility. The assistant executes the mandatory Environment and GitHub preflight in `AGENTS.md`: detect tools, install only missing tools under that authorization, verify authentication, create or validate an empty remote, and run the mandatory Gitleaks CLI history scan before the first push. No repeated approval is requested for covered steps; interactive identity confirmation, unavailable secrets and mandatory platform prompts still require the owner when necessary.

## Save a copy to GitHub (AI-assisted)

For a project that already has a GitHub remote, ask the AI assistant to **save a copy to GitHub** (in Polish: "Zapisz kopię na GitHub"). This is a plain-language request, not a script. The assistant follows the Git rules in `AGENTS.md`:

1. Update local `main` from GitHub. If there are no changes to save, report that and stop without creating an empty branch or pull request.
2. Create a working branch, run every required local quality gate and commit only if all of them pass.
3. Run the Gitleaks history scan, push the branch, open a pull request and wait for CI.
4. After CI is green and the owner has explicitly approved the merge, squash-merge, delete the working branch and update local `main`.

If any step fails, the assistant stops and reports the actual state. The command does not assign version numbers, create tags or publish releases.

## Windows Quickstart (One-Command Project + CI Bootstrap)

### 1. Environment and GitHub preflight

The assistant performs the mandatory preflight in `deliverables/git-github.md` before invoking the generator. It checks Python 3.11, Git and uv, installs missing tools under the single installation authorization, and verifies the results. For explicitly authorized remote publication it also checks GitHub CLI and Gitleaks CLI 8.30.1, authenticates if necessary and verifies access. The owner participates only for the initial scope authorization, missing permissions or information, interactive authentication, unavailable project-specific secrets or mandatory platform prompts; covered operations do not require repeated approval. No GitHub tools or credentials are required for local-only generation.

### 2. Generate a New Project, Run Local CI Gates & Push to GitHub
Creates a new repository on GitHub (private by default; add `-Public` if desired), runs local `ruff`, `mypy`, `pytest`, and offline demo checks, pushes to `main`, and watches the `ci.yml` push run for the exact initial commit in the new repository:

```powershell
.\bootstrap.ps1 -Target C:\projects\ai-in-practice\my-ai-project -GhRepo dackard-prot/my-ai-project -Push -Watch
```

If PowerShell refuses to run `bootstrap.ps1` (execution policy), the same run with Python directly:
```powershell
py -3 scripts\bootstrap_project.py --target C:\projects\ai-in-practice\my-ai-project --gh-repo dackard-prot/my-ai-project --push --watch
```

Or using Python directly with an existing empty private GitHub remote URL:
```powershell
py -3 scripts\bootstrap_project.py --target C:\projects\ai-in-practice\my-ai-project --remote https://github.com/dackard-prot/my-ai-project.git --push
```

Generated projects do not contain the generator scripts, generator regression tests or `ARCHITECTURE.md`; they get their own short `README.md` (set the text with `-Description` / `--description`; no double quotes in `-Description`; it is also the GitHub repository description).

Both generator publication modes use the pinned open-source Gitleaks CLI (8.30.1), without a license key, for personal and organization repositories. They enforce a successful history scan, repository identity, owner type, authorized visibility and an empty remote before push. Any scan failure blocks publication and preserves the local commit. CI runs its own mandatory scan before quality gates, downloading the pinned CLI release and verifying its SHA-256. All publication modes verify the CI run for the exact initial commit. For a later private-to-public portfolio release, follow the separate authorization and remote history scan in `AGENTS.md`.

Parameter names, PowerShell form / Python form: `-Target`/`--target`, `-Name`/`--name`, `-Description`/`--description`, `-Remote`/`--remote`, `-GhRepo`/`--gh-repo`, `-Public`/`--public`, `-Push`/`--push`, `-Watch`/`--watch`. Local checks are mandatory; the former skip flag is rejected. `-Watch`/`--watch` is optional because all pushes now watch CI.

A project generated without `-Push` is only committed locally. To publish it later, follow Initial publication in `deliverables/git-github.md` from its folder; do not run the generator again for the same folder. Run it without a pipe: a reader that closes early (`| head`, `| Select-Object -First 5`) hides the final `RESULT:` line.

If a step fails, the generator stops, says what failed and in what state the work was left, and
never prints a success message. Every run except `--help` ends with a `RESULT: ...` line. Exit codes: `0` success,
`1` failed (the message says whether anything was kept), `2` invalid arguments, `3` pushed but the
first CI run is red, `4` pushed but CI could not be verified (also when interrupted after the push), `130` interrupted before the push.

### 3. Manual Local Verification Commands
```powershell
uv sync --locked --dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python scripts\run_mock_demo.py
```

Before committing the Blueprint itself, also run its generator-only regression tests from the template root (no GitHub access required):

```powershell
uv run python scripts\test_bootstrap_ci.py
```

## Test vs Production
- **Test:** locally (on Python 3.11, pinned in `.python-version` and used by CI too; `uv` downloads it if missing) `ruff`, `mypy --strict`, `pytest` and the offline demo; in GitHub Actions the same gates after a secret scan (`gitleaks`), with no LLM provider calls and no paid API calls (installing dependencies and downloading the Actions still use the network). Semantic evaluations (`evals/`) are a separate layer that is run deliberately, not on every commit.
- **Production:** it belongs to a project generated from this template: a live adapter in `providers/`, secrets only in the environment, and the Pydantic contracts as hard input/output limits. This template ships no deployment; a deploy workflow is added when a project has a real artifact and a target environment.

## Trade-offs & Limitations
- **Offline mock by default:** Live LLM provider adapters (`src/ai_project_blueprint/providers/`) and online semantic evaluations (`evals/`, e.g., `promptfoo`/`DeepEval`) are scaffolded as extension points and intentionally excluded from the base CI loop to guarantee deterministic, zero-cost builds.
- **Single-repo scope:** Designed as a clean starting template rather than a multi-package monorepo.
