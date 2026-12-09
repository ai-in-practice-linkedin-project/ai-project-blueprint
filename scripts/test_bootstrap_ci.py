"""Offline regression tests for initial CI selection and ZIP installation inheritance."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import bootstrap_project as bootstrap


class CiSelectionTests(unittest.TestCase):
    def run_scenario(
        self,
        conclusion: str | None,
        *,
        owner_type: str = "User",
        scan_exit: int = 0,
        scanner_version: str = "8.30.1",
        existing: bool = False,
        visibility: str = "private",
        public: bool = False,
        populated: bool = False,
        expected_error: str | None = None,
    ) -> bootstrap.CiResult | None:
        """Use real local Git and simulate GitHub's documented run-list filters."""
        real_run = subprocess.run
        repo = "owner/new-project"
        rows: list[dict[str, str]] = []
        calls: list[list[str]] = []
        bare: Path
        identity = {
            "GIT_AUTHOR_NAME": "CI Test",
            "GIT_AUTHOR_EMAIL": "ci@example.invalid",
            "GIT_COMMITTER_NAME": "CI Test",
            "GIT_COMMITTER_EMAIL": "ci@example.invalid",
        }

        def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
            nonlocal rows
            calls.append(cmd)
            if cmd[:2] == ["git", "ls-remote"]:
                if populated:
                    return subprocess.CompletedProcess(cmd, 0, "abc refs/heads/main", "")
                return real_run(["git", "ls-remote", str(bare)], **kwargs)
            if cmd[:2] == ["git", "push"]:
                real_run(["git", "push", str(bare), "main"], **kwargs)
                actual_sha = real_run(
                    ["git", "rev-parse", "HEAD"],
                    cwd=kwargs["cwd"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()
                expected = {
                    "--repo": repo,
                    "--workflow": "ci.yml",
                    "--branch": "main",
                    "--event": "push",
                    "--commit": actual_sha,
                }
                # More recent unrelated green runs must never satisfy the check.
                rows = [
                    {**expected, "--commit": "0" * 40, "id": "101", "conclusion": "success"},
                    {**expected, "--workflow": "other.yml", "id": "102", "conclusion": "success"},
                    {**expected, "--event": "pull_request", "id": "103", "conclusion": "success"},
                    {**expected, "--repo": "owner/other", "id": "104", "conclusion": "success"},
                    {**expected, "--branch": "feature", "id": "105", "conclusion": "success"},
                ]
                if conclusion is not None:
                    rows.append({**expected, "id": "200", "conclusion": conclusion})
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd == ["gitleaks", "version"]:
                return subprocess.CompletedProcess(cmd, 0, scanner_version, "")
            if cmd[:2] == ["gitleaks", "git"]:
                self.assertIn("--redact=100", cmd)
                self.assertIn("--exit-code=1", cmd)
                self.assertIn("--log-opts=--all --full-history -m HEAD", cmd)
                if scan_exit:
                    raise subprocess.CalledProcessError(scan_exit, cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[0] != "gh":
                return real_run(cmd, **kwargs)
            if cmd[1:3] == ["repo", "create"]:
                self.assertNotIn("--push", cmd)
                self.assertNotIn("--source=.", cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[1] == "api":
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    json.dumps(
                        {
                            "full_name": repo,
                            "owner": {"type": owner_type},
                            "visibility": visibility,
                        }
                    ),
                    "",
                )
            if cmd[1:3] == ["run", "list"]:
                filters = ("--repo", "--workflow", "--branch", "--event", "--commit")
                matches = [
                    row
                    for row in rows
                    if all(
                        flag not in cmd or row[flag] == cmd[cmd.index(flag) + 1] for flag in filters
                    )
                ]
                return subprocess.CompletedProcess(cmd, 0, matches[0]["id"] if matches else "", "")
            if cmd[1:3] in (["run", "watch"], ["run", "view"]):
                row = next(row for row in rows if row["id"] == cmd[3])
                if cmd[1:3] == ["run", "watch"]:
                    code = 0 if row["conclusion"] == "success" else 1
                    return subprocess.CompletedProcess(cmd, code, "", "")
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    json.dumps({"status": "completed", "conclusion": row["conclusion"]}),
                    "",
                )
            self.fail(f"Unexpected GitHub command: {cmd}")

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            target = base / "project"
            target.mkdir()
            bare = base / "remote.git"
            real_run(["git", "init", "--bare", "-q", str(bare)], check=True)
            (target / ".gitignore").write_text("", encoding="utf-8")
            (target / "README.md").write_text("# CI regression test\n", encoding="utf-8")
            progress = {"pushed": False}
            with (
                patch.dict(os.environ, identity),
                patch.object(subprocess, "run", side_effect=fake_run),
                patch.object(bootstrap, "CI_APPEAR_SECONDS", 0),
            ):
                remote = f"https://github.com/{repo}.git" if existing else None
                create = None if existing else repo
                if expected_error is not None:
                    with self.assertRaisesRegex(RuntimeError, expected_error):
                        bootstrap.init_git_and_push(
                            target, remote, create, public, True, True, progress, "Test"
                        )
                    self.assertFalse(progress["pushed"])
                    self.assertFalse(any(cmd[:2] == ["git", "push"] for cmd in calls))
                    self.assertTrue(bootstrap.has_commit(target))
                    return None
                result = bootstrap.init_git_and_push(
                    target, remote, create, public, True, True, progress, "CI regression test"
                )
            self.assertTrue(progress["pushed"])
            push_index = next(i for i, cmd in enumerate(calls) if cmd[:2] == ["git", "push"])
            scan_index = next(i for i, cmd in enumerate(calls) if cmd[:2] == ["gitleaks", "git"])
            self.assertLess(scan_index, push_index)
            self.assertFalse(any(cmd[:2] == ["gh", "secret"] for cmd in calls))
            created = any(cmd[:3] == ["gh", "repo", "create"] for cmd in calls)
            self.assertEqual(created, not existing)
            self.assertEqual(
                subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=target),
                subprocess.check_output(["git", "rev-parse", "refs/heads/main"], cwd=bare),
            )
            return result

    def test_unrelated_green_run_cannot_hide_red_initial_commit(self) -> None:
        self.assertEqual(self.run_scenario("failure"), bootstrap.CiResult("red", "200"))

    def test_unrelated_green_run_cannot_replace_missing_run(self) -> None:
        self.assertEqual(self.run_scenario(None), bootstrap.CiResult("unknown"))

    def test_matching_green_run_is_accepted(self) -> None:
        self.assertEqual(self.run_scenario("success"), bootstrap.CiResult("green", "200"))

    def test_new_org_without_license_can_push(self) -> None:
        self.assertEqual(
            self.run_scenario("success", owner_type="Organization"),
            bootstrap.CiResult("green", "200"),
        )

    def test_existing_org_without_license_can_push(self) -> None:
        self.assertEqual(
            self.run_scenario("success", owner_type="Organization", existing=True),
            bootstrap.CiResult("green", "200"),
        )

    def test_failed_scan_blocks_push(self) -> None:
        for owner in ("User", "Organization"):
            for existing in (False, True):
                with self.subTest(owner=owner, existing=existing):
                    self.run_scenario(
                        None, owner_type=owner, existing=existing, scan_exit=1,
                        expected_error="history scan failed",
                    )  # fmt: skip

    def test_wrong_scanner_version_blocks_push(self) -> None:
        self.run_scenario(None, scanner_version="8.0.0", expected_error="8.30.1 is required")

    def test_unexpected_public_visibility_blocks_push(self) -> None:
        self.run_scenario(None, existing=True, visibility="public", expected_error="visibility")

    def test_authorized_public_creation_can_push(self) -> None:
        self.assertEqual(
            self.run_scenario("success", visibility="public", public=True),
            bootstrap.CiResult("green", "200"),
        )

    def test_unknown_owner_cannot_push(self) -> None:
        self.run_scenario(None, owner_type="Unknown", expected_error="owner type")

    def test_nonempty_remote_cannot_push(self) -> None:
        self.run_scenario(None, existing=True, populated=True, expected_error="not empty")

    def test_remote_url_validation(self) -> None:
        for url in (
            "https://github.com/owner/project.git",
            "git@github.com:owner/project.git",
            "ssh://git@github.com/owner/project.git",
        ):
            self.assertEqual(bootstrap.github_repo_name(url), "owner/project")
        with self.assertRaisesRegex(RuntimeError, "GitHub.com"):
            bootstrap.github_repo_name("https://example.com/owner/project.git")


class ZipInstallationTests(unittest.TestCase):
    def test_release_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            root = Path(bootstrap.__file__).resolve().parents[1]
            shutil.copy2(root / ".gitignore", target / ".gitignore")
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=target, check=True)
            archive = target / "release" / "example-v1.zip"
            archive.parent.mkdir()
            archive.write_bytes(b"local distribution")
            subprocess.run(
                ["git", "check-ignore", "--", "release/example-v1.zip"],
                cwd=target,
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "add", "."], cwd=target, check=True)
            staged = subprocess.check_output(["git", "ls-files"], cwd=target, text=True)
            self.assertEqual(staged.splitlines(), [".gitignore"])

    def test_generated_project_inherits_standard_without_archives(self) -> None:
        root = Path(bootstrap.__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            template = base / "template"
            template.mkdir()
            for path in bootstrap.template_paths(root):
                rel = path.relative_to(root)
                if any(part in bootstrap.SKIP_DIRS for part in rel.parts):
                    continue
                if path.is_dir():
                    continue
                dest = template / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
            archive = template / "release" / "example-v1.zip"
            archive.parent.mkdir(exist_ok=True)
            archive.write_bytes(b"local distribution")

            def verify_generated(target: Path) -> None:
                bootstrap.copy_blueprint(
                    template,
                    target,
                    "example-project",
                    "example_project",
                    "Example project",
                    bootstrap.template_paths(template),
                )
                self.assertFalse((target / "release").exists())
                self.assertFalse((target / "scripts/test_bootstrap_ci.py").exists())
                self.assertIn("/release/", (target / ".gitignore").read_text())
                instructions = (target / "AGENTS.md").read_text(encoding="utf-8")
                self.assertIn("Install a delivered project from a ZIP", instructions)
                self.assertIn("SHA-256", instructions)
                self.assertIn("direct sibling of the ZIP", instructions)
                self.assertNotIn("bootstrap.ps1", instructions)
                self.assertIn("sync-orchestrator.ps1", instructions)
                shared = (target / "deliverables/git-github.md").read_text(encoding="utf-8")
                self.assertIn("Environment and GitHub preflight", shared)
                self.assertTrue((target / "agents/github-agent.md").is_file())
                self.assertTrue((target / "orchestrator.lock").is_file())
                self.assertNotIn("GITLEAKS_LICENSE", instructions)
                self.assertNotIn("gh secret list", instructions)
                self.assertIn("gitleaks git --redact=100 --exit-code=1", shared)
                workflow = (target / ".github/workflows/ci.yml").read_text(encoding="utf-8")
                self.assertNotIn("gitleaks-action", workflow)
                self.assertNotIn("GITLEAKS_LICENSE", workflow)
                self.assertIn("sha256sum --check", workflow)
                self.assertIn("needs: secret-scan", workflow)
                self.assertIn("--all --full-history -m HEAD", workflow)
                self.assertIn("winget install --id=GitHub.cli -e", shared)
                self.assertNotIn("--remote=origin --push", instructions + shared)
                self.assertIn("Install a delivered ZIP", (target / "README.md").read_text())

            verify_generated(base / "untracked-project")
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=template, check=True)
            subprocess.run(["git", "add", "."], cwd=template, check=True)
            # Even an accidentally tracked archive must not propagate into a new project.
            subprocess.run(["git", "add", "-f", str(archive)], cwd=template, check=True)
            verify_generated(base / "tracked-project")
            self.assertEqual(archive.read_bytes(), b"local distribution")


if __name__ == "__main__":
    unittest.main()
