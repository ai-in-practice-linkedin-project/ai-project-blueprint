"""Windows-friendly project generator, local CI gate runner, and GitHub pusher.

Every run except --help ends with one line starting with "RESULT:". Exit codes: 0 success, 1 failed,
2 invalid arguments, 3 pushed but the first CI run is red, 4 pushed but CI could not be
verified, 130 interrupted.
"""

from __future__ import annotations

import argparse
import json
import keyword
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import NoReturn, TextIO, cast

README_STUB = """# @SLUG@

@DESC@

## Supported assistants

The rules are in `AGENTS.md`. Codex reads it directly; `CLAUDE.md` imports it for Claude Code and
`.gemini/settings.json` points Gemini CLI to it. With any other assistant, ask it to read
`AGENTS.md` first.

## Install a delivered ZIP

Ask an AI assistant with local filesystem and terminal access to follow the ZIP installation
section of `AGENTS.md` directly from the archive, before extraction. The project is installed
beside the ZIP; after successful verification the original ZIP is moved to the local `release/`
directory. Each project has its own Git repository. The mandatory Environment and GitHub
preflight in `deliverables/git-github.md` covers missing tools, authentication and the mandatory
Gitleaks CLI history scan before any push. The scanner requires no license key.

## Development

```powershell
uv sync --locked --dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python scripts/run_mock_demo.py
```

See `AGENTS.md` for the rules AI assistants follow in this repository.
"""

# Top-level entries of the template. A template without .git (an unpacked zip) copies only these,
# so stray files in its folder (a log, Thumbs.db, notes) never reach a generated project.
TEMPLATE_ENTRIES = {
    ".gemini", "CLAUDE.md",
    ".env.example", ".gitignore", ".github", ".python-version", "ARCHITECTURE.md", "AGENTS.md",
    "LICENSE", "README.md", "bootstrap.ps1", "docs", "evals", "pyproject.toml", "scripts", "src",
    "tests", "uv.lock", "agents", "deliverables", "orchestrator.lock",
}  # fmt: skip

# Files a usable template must contain; a template missing one of them is refused up front.
REQUIRED_TEMPLATE_FILES = (
    "CLAUDE.md", ".gemini/settings.json",
    ".gitignore", ".python-version", "AGENTS.md", "pyproject.toml", "uv.lock",
    ".github/workflows/ci.yml", "tests/test_client.py",
    "agents/github-agent.md", "deliverables/git-github.md", "orchestrator.lock",
    "scripts/sync-orchestrator.ps1",
)  # fmt: skip

# Files that belong to the generator only and are not copied into generated projects.
GENERATOR_ONLY = {
    "bootstrap.ps1",
    "scripts/bootstrap_project.py",
    "scripts/test_bootstrap_ci.py",
    "ARCHITECTURE.md",
}
RESERVED_WINDOWS_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}  # fmt: skip
# Package names that would shadow what the project itself uses or reserves.
CLASHING_PACKAGE_NAMES = {
    "test", "tests", "src", "pydantic", "pydantic_core", "annotated_types",
    "typing_extensions", "typing_inspection", "mypy", "pytest", "ruff", "build", "dist",
    # Standard-library modules of Python 3.11 (the CI version) that newer Pythons dropped.
    "aifc", "asynchat", "asyncore", "audioop", "cgi", "cgitb", "chunk", "crypt", "distutils",
    "imghdr", "imp", "lib2to3", "mailcap", "msilib", "nis", "nntplib", "ossaudiodev", "pipes",
    "smtpd", "sndhdr", "spwd", "sunau", "telnetlib", "uu", "xdrlib",
}  # fmt: skip

NAME_PATTERN = re.compile(r"ai-project-blueprint|ai_project_blueprint|AI Project Blueprint")
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


# The longest generated line (a test import) is 54 characters plus the package name; the
# generated project must stay within ruff's line length of 100.
MAX_NAME_LENGTH = 46


@dataclass(frozen=True)
class CiResult:
    """Outcome of watching the first CI run: state is "green", "red" or "unknown"."""

    state: str
    run_id: str = ""


# CI waiting limits: how long to wait for GitHub to list the first run after the push, and how long
# to follow that run. When a limit is reached the script stops waiting and says so (exit code 4).
CI_APPEAR_SECONDS = 60
CI_FINISH_SECONDS = 30 * 60


class QuietStream:
    """Text stream that survives a reader that went away (a closed pipe such as `| head`).

    Without it the first failed write aborts the run half-way: no cleanup, no RESULT line.
    """

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def _to_devnull(self) -> None:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, self._stream.fileno())
            os.close(devnull)
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def write(self, text: str) -> int:
        try:
            return self._stream.write(text)
        except OSError:
            self._to_devnull()
            return len(text)

    def flush(self) -> None:
        try:
            self._stream.flush()
        except OSError:
            self._to_devnull()

    def __getattr__(self, name: str) -> object:
        return getattr(self._stream, name)


class RESULTParser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors also end with the final RESULT line."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        print(f"[ERROR] {message}", file=sys.stderr, flush=True)
        result(2, "invalid arguments; nothing was changed.")
        raise SystemExit(2)


def result(code: int, text: str) -> int:
    """Print the final machine-readable status line and return the exit code."""
    label = "success" if code == 0 else "partial" if code in (3, 4) else "failed"
    print(f"RESULT: {label} - {text}", flush=True)
    return code


def has_commit(target_dir: Path) -> bool:
    found = subprocess.run(
        ["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=str(target_dir), capture_output=True
    )
    return found.returncode == 0


def run_cmd(
    cmd: list[str], cwd: Path, check: bool = True, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    shown = re.sub(r"://[^/@\s]+@", "://***@", " ".join(cmd))  # hide user:token@ in URLs
    print(f"> {shown}", flush=True)
    return subprocess.run(cmd, cwd=str(cwd), text=True, check=check, timeout=timeout)


def sanitize_package_name(raw_name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", raw_name.strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"pkg_{cleaned}"
    return cleaned


def template_reserved_names(template_root: Path) -> set[str]:
    """Package names that would clash with a generated file or a locked package."""
    names: set[str] = set()
    for folder in ("tests", "scripts"):
        for path in (template_root / folder).glob("*.py"):
            if f"{folder}/{path.name}" not in GENERATOR_ONLY:
                names.add(path.stem)
    lock = template_root / "uv.lock"
    if lock.exists():
        text = lock.read_text(encoding="utf-8")
        for found in re.finditer(r'^name = "([^"]+)"$', text, re.MULTILINE):
            names.add(re.sub(r"[-_.]+", "_", found.group(1)).lower())
    names.discard("ai_project_blueprint")
    return names


def validate_names(
    project_slug: str, pkg_name: str, reserved: frozenset[str] | set[str] = frozenset()
) -> str | None:
    """Return a reason why the project name cannot be used, or None if it is fine."""
    if len(project_slug) > MAX_NAME_LENGTH:
        return f"it is longer than {MAX_NAME_LENGTH} characters"
    if len(pkg_name) > MAX_NAME_LENGTH:
        return (
            f"its package name '{pkg_name}' would be longer than {MAX_NAME_LENGTH} characters "
            "(a name that starts with a digit gets the prefix 'pkg_')"
        )
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?", project_slug):
        return "use letters, digits, '-', '_' or '.', starting and ending with a letter or digit"
    if keyword.iskeyword(pkg_name):
        return f"it maps to the Python keyword '{pkg_name}'"
    if pkg_name in sys.stdlib_module_names:
        return f"it maps to the standard-library module '{pkg_name}'"
    if pkg_name in CLASHING_PACKAGE_NAMES:
        return f"'{pkg_name}' clashes with a package this project uses or reserves"
    if pkg_name in reserved:
        return f"'{pkg_name}' clashes with a file or a locked package of the template"
    if (
        project_slug.split(".")[0].lower() in RESERVED_WINDOWS_NAMES
        or pkg_name in RESERVED_WINDOWS_NAMES
    ):
        return "it is a reserved Windows device name"
    return None


def check_git_identity() -> str | None:
    """Return an error message if git cannot commit (missing git or identity), else None."""
    if shutil.which("git") is None:
        return "Git is not installed or not on PATH."
    result = subprocess.run(
        ["git", "var", "GIT_COMMITTER_IDENT"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        said = result.stderr.strip()
        if "unable to auto-detect" in said or "empty ident" in said:
            return (
                'Git identity is not set. Run: git config --global user.name "Your Name" '
                'and git config --global user.email "you@example.com"'
            )
        return (
            f"Git cannot determine the committer identity. git said: {said}\n"
            "  If the identity is simply not set, run: git config --global user.name "
            '"Your Name" and git config --global user.email "you@example.com"'
        )
    return None


def check_target(template_root: Path, target_dir: Path) -> None:
    """Raise if the target cannot be used; nothing is written here."""
    if target_dir.is_relative_to(template_root):
        raise RuntimeError(f"Target must be outside the template directory: {target_dir}")
    if target_dir.exists() and not target_dir.is_dir():
        raise RuntimeError(f"Target exists and is not a folder: {target_dir}")
    if target_dir.exists() and any(target_dir.iterdir()):
        leftover = (target_dir / "pyproject.toml").exists() and not has_commit(target_dir)
        how = (
            f'It looks like a leftover of an interrupted run (git -C "{target_dir}" log shows no '
            "commit): delete that folder and re-run, or choose another --target "
            "(-Target in bootstrap.ps1)."
            if leftover
            else "Choose another --target (-Target in bootstrap.ps1)."
        )
        raise RuntimeError(f"Target directory already exists and is not empty: {target_dir}. {how}")


def template_paths(template_root: Path) -> list[Path]:
    """Files to copy: the tracked files when the template is a git repository."""
    if (template_root / ".git").exists():
        listed = subprocess.run(
            ["git", "-C", str(template_root), "ls-files", "-z"], capture_output=True
        )
        if listed.returncode != 0:
            raise RuntimeError(
                "The template folder is a Git repository, but 'git ls-files' failed, so untracked "
                "files (for example a local .env) cannot be left out of the copy. Repair the "
                "template's Git repository or use a copy of the template without its .git folder. "
                f"git said: {listed.stderr.decode('utf-8', 'replace').strip()}"
            )
        names = [n for n in listed.stdout.decode("utf-8").split("\0") if n]
        return [template_root / n for n in sorted(names) if (template_root / n).exists()]
    return [
        path
        for path in sorted(template_root.rglob("*"))
        if path.relative_to(template_root).parts[0] in TEMPLATE_ENTRIES
        and not (path.name.startswith(".env") and path.name != ".env.example")
    ]


def copy_blueprint(
    template_root: Path,
    target_dir: Path,
    project_slug: str,
    pkg_name: str,
    description: str,
    paths: list[Path],
) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)

    for src_path in paths:
        rel = src_path.relative_to(template_root)
        if rel.parts[0] == "release" or any(part in SKIP_DIRS for part in rel.parts):
            continue
        if rel.as_posix() in GENERATOR_ONLY:
            continue

        if rel.parts[:2] == ("src", "ai_project_blueprint"):
            tail = Path(*rel.parts[2:]) if len(rel.parts) > 2 else Path()
            dst_path = target_dir / "src" / pkg_name / tail
        else:
            dst_path = target_dir / rel

        if src_path.is_dir():
            dst_path.mkdir(parents=True, exist_ok=True)
            continue

        dst_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            text = src_path.read_text(encoding="utf-8")
            text = NAME_PATTERN.sub(
                lambda m: pkg_name if m.group(0) == "ai_project_blueprint" else project_slug, text
            )
            text = text.replace(" / `ARCHITECTURE.md`", "")
            if rel.as_posix() == "README.md":
                text = README_STUB.replace("@SLUG@", project_slug).replace("@DESC@", description)
            elif rel.as_posix() == "AGENTS.md":
                text = "".join(
                    line for line in text.splitlines(keepends=True) if "bootstrap.ps1" not in line
                )
            elif rel.as_posix() == "pyproject.toml":
                text = re.sub(
                    r'^description = ".*"$',
                    lambda _m: f"description = {json.dumps(description, ensure_ascii=False)}",
                    text,
                    flags=re.MULTILINE,
                )
            dst_path.write_text(text, encoding="utf-8", newline="\n")  # LF on Windows too
        except UnicodeDecodeError:
            shutil.copy2(src_path, dst_path)

    import tomllib  # Python 3.11+; checked in main() before anything is written

    try:
        tomllib.loads((target_dir / "pyproject.toml").read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        raise RuntimeError(
            f"Generated pyproject.toml is invalid (check --description): {exc}"
        ) from exc


def check_github_cli() -> str | None:
    """Return a problem with the GitHub CLI, or None. Checked before anything is written."""
    if shutil.which("gh") is None:
        return (
            "GitHub CLI ('gh') not found. Install it (winget install GitHub.cli), open a new "
            "terminal and re-run. Both publication modes require gh."
        )
    auth = subprocess.run(
        ["gh", "auth", "status", "--hostname", "github.com"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if auth.returncode != 0:
        if os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"):
            advice = (
                "GH_TOKEN or GITHUB_TOKEN is set in the environment and gh rejects it. Remove "
                "it (PowerShell: Remove-Item Env:GH_TOKEN), then re-run this script."
            )
        else:
            advice = "Run 'gh auth login', then re-run this script."
        return f"GitHub CLI is not usable for github.com. {advice}"
    return None


def run_local_gates(target_dir: Path) -> None:
    if shutil.which("uv") is None:
        raise RuntimeError(
            "'uv' was not found on PATH, so the local checks cannot run. Install it "
            "(winget install --id=astral-sh.uv -e), open a new terminal and re-run."
        )

    steps = [
        ["uv", "sync", "--locked", "--dev"],
        ["uv", "run", "ruff", "check", "."],
        ["uv", "run", "ruff", "format", "--check", "."],
        ["uv", "run", "mypy"],
        ["uv", "run", "pytest"],
        ["uv", "run", "python", "scripts/run_mock_demo.py"],
    ]
    for step in steps:
        try:
            run_cmd(step, cwd=target_dir)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                f"A local check failed (exit code {exc.returncode}): {' '.join(step)}. "
                "The output above shows why. If it shows a network problem, retry later; if it "
                "shows a problem in the template itself, fix the template. Otherwise the same name "
                "and inputs will fail again: fix the cause shown above or choose another --name."
            ) from exc


def send_step(cmd: list[str], cwd: Path) -> None:
    """Run a step that sends data to GitHub; on failure stop with a plain message."""
    try:
        run_cmd(cmd, cwd=cwd)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"Sending to GitHub failed (exit code {exc.returncode}). "
            "Stopped; no further steps were run."
        ) from exc


def watch_ci(target_dir: Path, gh_repo: str, commit_sha: str) -> CiResult:
    """Wait for the CI push run for the initial commit in the new repository."""
    run_id = ""
    deadline = time.monotonic() + CI_APPEAR_SECONDS
    while True:
        found = subprocess.run(
            ["gh", "run", "list", "--repo", gh_repo, "--workflow", "ci.yml",
             "--branch", "main", "--event", "push", "--commit", commit_sha, "--limit", "1",
             "--json", "databaseId", "--jq", ".[0].databaseId // empty"],
            cwd=str(target_dir), capture_output=True, text=True,
        )  # fmt: skip
        run_id = found.stdout.strip() if found.returncode == 0 else ""  # a failed call gives no id
        if run_id or time.monotonic() >= deadline:
            break
        time.sleep(2)
    if not run_id:
        print(
            f"[WARN] No CI run found within {CI_APPEAR_SECONDS} seconds. "
            f"Check later with: gh run list --repo {gh_repo} --workflow ci.yml "
            f"--branch main --event push --commit {commit_sha}",
            flush=True,
        )
        return CiResult("unknown")
    try:
        watched = run_cmd(
            ["gh", "run", "watch", run_id, "--repo", gh_repo, "--exit-status"],
            cwd=target_dir, check=False, timeout=CI_FINISH_SECONDS,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        print(
            f"[WARN] The first CI run was still going after {CI_FINISH_SECONDS // 60} minutes; "
            f"the script stopped waiting. The run continues on GitHub. Follow it with: "
            f"gh run watch {run_id} --repo {gh_repo}",
            flush=True,
        )
        return CiResult("unknown", run_id)
    if watched.returncode == 0:
        return CiResult("green", run_id)
    return CiResult(run_state(target_dir, gh_repo, run_id), run_id)


def run_state(target_dir: Path, gh_repo: str, run_id: str) -> str:
    """After a failed 'gh run watch': "red" only if GitHub says the run completed and failed."""
    viewed = subprocess.run(
        ["gh", "run", "view", run_id, "--repo", gh_repo, "--json", "status,conclusion"],
        cwd=str(target_dir), capture_output=True, text=True,
    )  # fmt: skip
    try:
        info = json.loads(viewed.stdout)
    except ValueError:
        info = None
    if viewed.returncode != 0 or not isinstance(info, dict) or info.get("status") != "completed":
        print(
            "[WARN] 'gh run watch' failed and the final state of the run could not be read. "
            f"Check it with: gh run view {run_id} --repo {gh_repo}",
            flush=True,
        )
        return "unknown"
    return "green" if info.get("conclusion") == "success" else "red"


def github_repo_name(remote_url: str) -> str:
    """Accept only explicit GitHub.com HTTPS/SSH repository URLs."""
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
        r"([A-Za-z0-9-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?",
        remote_url,
    )
    if match is None:
        raise RuntimeError("--remote must be an explicit GitHub.com repository URL.")
    return match.group(1)


def check_gitleaks_cli() -> str | None:
    """Require the same scanner version locally and in CI."""
    try:
        version = subprocess.run(
            ["gitleaks", "version"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "Gitleaks CLI is unavailable; follow the Environment and GitHub preflight."
    if version.stdout.strip().removeprefix("v") != "8.30.1":
        return "Gitleaks CLI 8.30.1 is required; follow the Environment and GitHub preflight."
    return None


def scan_git_history(target_dir: Path) -> None:
    problem = check_gitleaks_cli()
    if problem:
        raise RuntimeError(problem)
    try:
        run_cmd(
            [
                "gitleaks", "git", "--redact=100", "--exit-code=1",
                "--log-opts=--all --full-history -m HEAD", ".",
            ],
            cwd=target_dir,
        )  # fmt: skip
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("Gitleaks history scan failed; stopped before push.") from exc


def prepare_remote(target_dir: Path, repo: str, remote_url: str, public: bool) -> None:
    """Verify remote identity, owner type and empty state before initial publication."""
    metadata = subprocess.run(
        ["gh", "api", "--hostname", "github.com", f"repos/{repo}"],
        cwd=target_dir,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(metadata.stdout)
    if data.get("full_name", "").casefold() != repo.casefold():
        raise RuntimeError("GitHub repository identity does not match the authorized repository.")
    owner_type = data.get("owner", {}).get("type")
    if owner_type not in ("User", "Organization"):
        raise RuntimeError("Could not verify GitHub repository owner type; stopped before push.")
    expected_visibility = "public" if public else "private"
    if data.get("visibility") != expected_visibility:
        raise RuntimeError("GitHub repository visibility does not match the authorized scope.")
    refs = subprocess.run(
        ["git", "ls-remote", remote_url],
        cwd=target_dir,
        capture_output=True,
        text=True,
        check=True,
    )
    if refs.stdout.strip():
        raise RuntimeError("The authorized remote is not empty; stopped before push.")


def init_git_and_push(
    target_dir: Path,
    remote_url: str | None,
    gh_repo: str | None,
    public: bool,
    push: bool,
    watch: bool,
    progress: dict[str, bool],
    description: str,
) -> CiResult | None:
    """Initialise git and optionally push. Returns the CI result when --watch is used."""
    if shutil.which("git") is None:
        raise RuntimeError("Git is not installed or not on PATH.")

    run_cmd(["git", "init", "-b", "main"], cwd=target_dir)
    run_cmd(["git", "add", "."], cwd=target_dir)
    skipped = subprocess.run(
        ["git", "ls-files", "-z", "--others", "--exclude-from=.gitignore"],
        cwd=str(target_dir), capture_output=True,
    )  # fmt: skip
    if skipped.returncode != 0:
        raise RuntimeError("Could not check that every generated file was added to Git.")
    left_out = [n for n in skipped.stdout.decode("utf-8", "replace").split("\0") if n]
    if left_out:
        raise RuntimeError(
            "These generated files were not added to Git, probably because a global Git ignore "
            "rule matches them (see: git config --get core.excludesFile): "
            f"{', '.join(left_out[:10])}. Nothing was committed or pushed. Remove that rule, "
            "then re-run."
        )
    run_cmd(
        ["git", "commit", "-m", "chore: initialize project from ai-project-blueprint"],
        cwd=target_dir,
    )

    if not push:
        print(
            "[OK] Local Git repository initialized. To publish it later, follow the "
            "Environment and GitHub preflight in deliverables/git-github.md "
            "(do not re-run the generator)."
        )
        return None

    scan_git_history(target_dir)

    if gh_repo:
        visibility = "--public" if public else "--private"
        send_step(
            ["gh", "repo", "create", gh_repo, visibility, f"--description={description}"],
            cwd=target_dir,
        )
        repo = gh_repo
        remote_url = f"https://github.com/{repo}.git"
    elif remote_url:
        repo = github_repo_name(remote_url)
    else:
        raise RuntimeError("Push requested without an authorized GitHub repository.")

    prepare_remote(target_dir, repo, remote_url, public)
    revision = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=target_dir,
        capture_output=True,
        text=True,
        check=True,
    )
    commit_sha = revision.stdout.strip()
    if not commit_sha:
        raise RuntimeError("Could not identify the initial commit; stopped before push.")
    run_cmd(["git", "remote", "add", "origin", remote_url], cwd=target_dir)
    send_step(["git", "push", "-u", "origin", "main"], cwd=target_dir)
    progress["pushed"] = True
    return watch_ci(target_dir, repo, commit_sha) if watch else None


def main() -> int:
    # The generator may run on an older Python than the generated project requires.
    if sys.version_info < (3, 11):  # noqa: UP036
        print("[ERROR] Python 3.11 or newer is required.", file=sys.stderr, flush=True)
        return result(1, "nothing was changed.")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(line_buffering=True, errors="backslashreplace")
    sys.stdout = cast(TextIO, QuietStream(sys.stdout))
    sys.stderr = cast(TextIO, QuietStream(sys.stderr))
    parser = RESULTParser(
        description="Bootstrap a standardized AI project, run local CI gates, and push to GitHub."
    )
    parser.add_argument(
        "--target",
        required=True,
        help="Destination directory for the new project (e.g. C:\\projects\\my-ai-project).",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="Project name (defaults to target folder name).",
    )
    parser.add_argument(
        "--description",
        default=None,
        help="One-line project description for README.md and pyproject.toml (max 300 characters).",
    )
    parser.add_argument(
        "--remote",
        default=None,
        help="Existing empty GitHub repository URL (HTTPS or SSH).",
    )
    parser.add_argument(
        "--gh-repo",
        default=None,
        help="Create a new GitHub repo via 'gh' CLI (e.g. dackard-prot/my-ai-project).",
    )
    parser.add_argument(
        "--public",
        action="store_true",
        help="Create the GitHub repository as public (default is private).",
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="Push initial commit to GitHub to trigger CI.",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Watch GitHub Actions after push (also enabled automatically by --push).",
    )
    parser.add_argument(
        "--skip-local-checks",
        action="store_true",
        help="Deprecated; local verification is mandatory.",
    )
    args = parser.parse_args()
    if args.remote and args.gh_repo:
        parser.error("--remote and --gh-repo are mutually exclusive")
    if args.public and not args.gh_repo:
        parser.error("--public requires --gh-repo")
    if args.watch and not args.push:
        parser.error("--watch requires --push")
    if args.skip_local_checks:
        parser.error("Local quality gates are mandatory; --skip-local-checks is not supported.")
    if (args.remote or args.gh_repo) and not args.push:
        parser.error("--remote and --gh-repo have no effect without --push")
    if args.push and not (args.remote or args.gh_repo):
        parser.error("--push needs --gh-repo or --remote")

    template_root = Path(__file__).resolve().parents[1]
    target_dir = Path(args.target).resolve()
    project_slug = (args.name or target_dir.name).strip()
    pkg_name = sanitize_package_name(project_slug)

    def fail(message: str) -> int:
        print(f"[ERROR] {message}", file=sys.stderr, flush=True)
        return result(1, "nothing was changed.")

    def terminate(_signum: int, _frame: FrameType | None) -> NoReturn:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)

    try:
        if not (template_root / "src" / "ai_project_blueprint").is_dir():
            return fail(
                "bootstrap_project.py must stay inside the template folder "
                f"(no src/ai_project_blueprint found next to {template_root.name})."
            )
        reason = validate_names(project_slug, pkg_name, template_reserved_names(template_root))
        if reason:
            return fail(f"Invalid project name '{project_slug}': {reason}.")
        default_description = (
            f"{project_slug}: a Python AI/LLM project"
            " with typed contracts and an offline-first test baseline."
        )
        description = (args.description or "").strip() or default_description
        if any(ord(ch) < 32 for ch in description) or len(description) > 300:
            return fail(
                "--description must be one line without control characters and at most 300 "
                "characters."
            )
        problem = check_git_identity()
        if problem:
            return fail(problem)
        if shutil.which("uv") is None:
            return fail(
                "uv is missing; follow the Environment and GitHub preflight in "
                "deliverables/git-github.md."
            )
        if args.push:
            if os.environ.get("GH_HOST", "github.com").lower() != "github.com":
                return fail("GH_HOST must be github.com for initial publication.")
            if args.gh_repo and not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", args.gh_repo):
                return fail("--gh-repo must be the exact owner/repository name.")
            if args.remote:
                github_repo_name(args.remote)
            problem = check_github_cli() or check_gitleaks_cli()
            if problem:
                return fail(problem)
        try:
            paths = template_paths(template_root)
        except RuntimeError as exc:
            return fail(str(exc))
        listed = {p.relative_to(template_root).as_posix() for p in paths}
        absent = [name for name in REQUIRED_TEMPLATE_FILES if name not in listed]
        if absent:
            return fail(
                f"The template is incomplete (missing or not tracked by Git): {', '.join(absent)}."
            )
    except KeyboardInterrupt:
        print("[ERROR] Interrupted by user.", file=sys.stderr, flush=True)
        return result(130, "nothing was changed.")
    except Exception as exc:
        return fail(f"Unexpected error before anything was written: {exc}")
    missing_parents = [p for p in target_dir.parents if not p.exists()]

    generated = False
    progress = {"pushed": False}
    try:
        print(
            f"[1/3] Generating project '{project_slug}' (package '{pkg_name}') in {target_dir}",
            flush=True,
        )
        check_target(template_root, target_dir)
        generated = True  # from here on we may have written into the target
        copy_blueprint(template_root, target_dir, project_slug, pkg_name, description, paths)

        print("[2/3] Running local CI gates (uv, ruff, mypy, pytest, demo)", flush=True)
        run_local_gates(target_dir)

        print("[3/3] Initializing Git and triggering remote CI", flush=True)
        ci = init_git_and_push(
            target_dir=target_dir,
            remote_url=args.remote,
            gh_repo=args.gh_repo,
            public=args.public,
            push=args.push,
            watch=args.push,
            progress=progress,
            description=description,
        )
        if ci is not None and ci.state == "red":
            print(
                "[WARN] The project was pushed, but the first CI run did not finish green. "
                f"Inspect it with: gh run view {ci.run_id} --log-failed",
                file=sys.stderr,
                flush=True,
            )
            return result(3, "pushed; the first CI run is not green.")
        if ci is not None and ci.state == "unknown":
            return result(4, "pushed; the first CI run could not be verified (gh run list).")
        if not args.push:
            print("[DONE] Local project ready.", flush=True)
            return result(0, "generated and committed locally; not pushed.")
        if ci is None:
            return result(4, "pushed; CI was not verified.")
        print("[DONE] Project ready.", flush=True)
        return result(0, "pushed; the first CI run is green.")
    except (Exception, KeyboardInterrupt) as exc:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # cleanup and the RESULT line must finish
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        interrupted = isinstance(exc, KeyboardInterrupt)
        code = 130 if interrupted else 1
        print(
            f"[ERROR] {'Interrupted by user.' if interrupted else exc}", file=sys.stderr, flush=True
        )
        if not generated:
            return result(code, "nothing was changed.")
        if progress["pushed"]:
            print(
                f"[INFO] The push to GitHub had already finished. Only the CI check did not "
                f"complete. The project is in {target_dir}. Check CI with: gh run list",
                file=sys.stderr,
                flush=True,
            )
            return result(4, "pushed; the CI check did not complete (see: gh run list).")
        committed = (target_dir / ".git").exists() and has_commit(target_dir)
        if committed:
            if not args.push:
                how = "The local commit exists; nothing was meant to be published."
            else:
                how = (
                    "Check whether the authorized remote was created and whether any refs exist. "
                    "Follow the initial publication procedure in deliverables/git-github.md, "
                    "including the Gitleaks history scan, before attempting any push. Do not "
                    "recreate or overwrite an existing remote."
                )
            print(
                f"[RECOVERY] The project in {target_dir} is intact and committed locally. "
                f"Do not re-run this script (the folder is not empty). {how}",
                file=sys.stderr,
                flush=True,
            )
            return result(code, f"committed locally in {target_dir}; not fully published.")
        shutil.rmtree(target_dir, ignore_errors=True)
        if target_dir.exists():
            print(
                f"[CLEANUP] Could not remove {target_dir}; delete that folder manually "
                "before re-running.",
                file=sys.stderr,
                flush=True,
            )
            return result(code, f"incomplete project left in {target_dir}; delete it manually.")
        for parent in missing_parents:
            try:
                parent.rmdir()
            except OSError:
                break
        print(
            f"[CLEANUP] Removed incomplete target {target_dir} and the empty folders created for "
            "it. Nothing is left behind.",
            flush=True,
        )
        return result(code, "nothing was kept; fix the cause above before re-running.")


if __name__ == "__main__":
    raise SystemExit(main())
