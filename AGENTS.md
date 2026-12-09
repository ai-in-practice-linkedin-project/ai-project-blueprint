# Working rules for AI assistants

These rules apply to every AI assistant, whatever its model or vendor. An assistant that does not load this
file automatically must read it before doing any work here.

`CLAUDE.md` and `.gemini/settings.json` only point those tools to this file. Keep all rules here, never in them.

## Install a delivered project from a ZIP (AI-assisted)

When the owner asks to install a project from a ZIP, perform the following steps on the machine that holds the archive. Read this section, `agents/github-agent.md` and `deliverables/git-github.md` directly from the ZIP before extracting it. Do not run the project generator to install an already delivered project.

1. Identify the exact source ZIP, project name and release version from the archive and project metadata. If the identity is ambiguous, ask the owner. Use the project name without the release suffix as the directory name. The destination is a direct sibling of the ZIP, not a subdirectory of another project.
2. Establish the installation authorization described in `deliverables/git-github.md` before extracting or changing the system. Test ZIP integrity and validate all entries before extracting: reject absolute paths, traversal, links, unsafe Windows paths and conflicting names. Record the original ZIP's SHA-256. Reject an existing destination (even if empty) and a parent that is inside a Git working tree. Never overwrite an installed project. Extract only into the newly created destination; strip a single enclosing project directory if present so that the project files are at the destination root. Verify the resulting layout and read the project's instructions.
3. Execute the mandatory Environment and GitHub preflight in `deliverables/git-github.md`, then install dependencies and run the **Checks** below, without skipping any required check. Initialize an independent Git repository on `main` in the project directory and create the initial commit only after the gates pass. Verify that `/release/` is ignored before staging any files. Use the project's own GitHub repository, never a shared monorepo. If remote publication is in scope, follow every step of Initial publication in `deliverables/git-github.md`; never overwrite a populated remote. Verify the CI run for the exact published commit and workflow before declaring remote success.
4. Only after all checks and operations required for the authorized installation scope have succeeded, create the project's local `release/` directory and move the original ZIP into it, retaining its original filename. Verify that Git ignores the planned archive path before moving the ZIP. Do not replace an existing archive. Verify that the destination ZIP has the recorded SHA-256, that the source ZIP is no longer present, and that Git ignores the archive. Keep the directory out of commits. Report the resulting project path, archive path, checks and remote status. A local-only installation does not imply remote verification.
5. On failure, stop and report the failed step, actual state and next recovery action. Do not archive the ZIP before successful verification; preserve the original archive (or its verified copy if the move has already occurred). Do not delete or overwrite an existing project or archive to recover. If local gates or required remote checks are not verified, do not report the installation as complete.

## Shared Git and GitHub procedure

`deliverables/git-github.md` is the binding Git and GitHub procedure: installation authorization, environment
and GitHub preflight, initial publication, public release, branches, pull requests, merges and the
`Zapisz kopię na GitHub` request. `agents/github-agent.md` is the agent that carries it out. Both files come
from the AI Delivery Orchestrator Blueprint and are pinned in `orchestrator.lock`. Never edit them here.

At the start of every work session run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/sync-orchestrator.ps1`.
It pulls newer versions of the two files from the orchestrator's `main` branch by itself and keeps the pinned
version when the remote cannot be reached. When it updated the files, tell the owner in one line and commit
them first as `chore: update orchestrator files`. Review `git diff` of those files like any other change.

## Local environment

- Runtimes: Git, Python 3.11 (pinned; a newer Python can launch the generator but must not replace the
  pinned interpreter for verification) and uv.
- Missing tools on Windows: `winget install --id=Python.Python.3.11 -e`, `winget install --id=astral-sh.uv -e`;
  if needed `uv python install 3.11`, then verify the pinned interpreter.
- Required workflow: `.github/workflows/ci.yml`. Pull request template: `.github/PULL_REQUEST_TEMPLATE.md`.

## Checks

Run these commands from the project root in this order before every commit and stop at the first failure:

1. `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/sync-orchestrator.ps1 -Mode check`
2. `uv sync --locked --dev`
3. `uv run ruff check .`
4. `uv run ruff format --check .`
5. `uv run mypy`
6. `uv run pytest`
7. `uv run python scripts/run_mock_demo.py`
8. Only when `scripts/test_bootstrap_ci.py` is present: `uv run python scripts/test_bootstrap_ci.py`

Do not commit if anything fails.

## Project creation and development

- To create a new project from this template, run `bootstrap.ps1` as shown in the README Quickstart with a target named `<name>` beside the template directory (for example `C:\projects\ai-in-practice\<name>`), from the template's root folder (the one that contains `bootstrap.ps1`). Ask the owner for the name and a one-line description (without double quotes); write the description in English, translating it if the owner gives it in another language. Use a private repository unless told otherwise. Complete the Environment and GitHub preflight in `deliverables/git-github.md` first. Both new and existing empty remotes use the same license-free Gitleaks CLI scan before push. The generator accepts existing private remotes; an existing public remote requires the explicitly authorized Initial publication procedure in `deliverables/git-github.md`. Establish the one installation authorization first, including explicit publication authorization if applicable. Run it without a pipe or redirect: a reader that closes early (`| head`, `| Select-Object -First 5`) hides the result. The last line of its output starts with `RESULT:`; only `RESULT: success` means done. For remote publication, only the matching successful CI run is completion. For `partial` or `failed`, stop and tell the owner that line. If PowerShell refuses to run it (execution policy), run the same options with `py -3 scripts\bootstrap_project.py` (flag names in the README).
- Change dependencies only with `uv add <package>` (runtime) or `uv add --dev <package>` (test and lint tools) and commit `uv.lock` together with `pyproject.toml`.
- Everything written into the repository is in English even when the owner speaks another language: README and other docs, code comments, commit messages, pull request titles and text, and the GitHub repository description.
- Keep `OfflineMockClient` as the default client. Live providers go into `src/ai_project_blueprint/providers/` behind the same `AnalysisRequest -> AnalysisResponse` contract.
