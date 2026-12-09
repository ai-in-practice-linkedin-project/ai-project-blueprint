# Git and GitHub procedure

Use this procedure for Git and GitHub work in a project that adopts it. The adopting project's
`AGENTS.md` defines its **Checks**, any project-specific installation steps, and its versioning rules.

## Mandatory history scan

Before any push, verify that `gitleaks version` reports exactly 8.30.1. Install the pinned scanner
through the supported package manager if needed and explicitly authorized. Run this command from
the repository root:

```powershell
gitleaks git --redact=100 --exit-code=1 "--log-opts=--all --full-history -m HEAD" .
```

Stop on any nonzero exit. Never bypass the scan or disclose detected secrets. A successful scan
does not prove that the repository contains no secrets.

## One authorization for the installation scope (mandatory)

Apply this rule to ZIP installation, new project generation and initial publication of an existing local project. At the start, establish the exact scope (local-only or publication, destination, and, for publication, exact GitHub `owner/repository` and visibility). Read-only discovery may precede authorization. Obtain one explicit owner authorization in the current conversation covering all as-needed operations in that scope:

- Local extraction or generation, installation of missing Git, and of the prerequisites specified in the local environment instructions, with the supported package manager, local Git identity configuration using owner-provided details, quality gates, initial local Git commit and, for a delivered ZIP, its verified move to `release/`.
- If publication is explicitly included: installation of missing GitHub CLI and Gitleaks CLI 8.30.1, initiation of GitHub authentication and Git credential setup if needed, creation or use of the exact authorized empty repository with the stated visibility, configuration of required repository Actions secrets using authorized secret values, first push of `main` and verification of its CI run.

A single explicit authorization covering these operations is sufficient, including tools discovered missing later. Reuse authorization already given in the current conversation; ask only for missing scope or permission, in one consolidated request where possible. Do not request approval again merely because execution reaches another covered step. Do not infer publication authorization from a local installation request or infer an unspecified repository. Do not treat permission to configure a secret as possession of its value. Initiate interactive authentication or secure secret entry yourself; involve the owner only for information, identity confirmation, unavailable secrets, or mandatory platform approval prompts. Never bypass such prompts. Obtain separate explicit authorization for any out-of-scope operation; this installation authorization does not cover merging, deployment, force-push, deletion, overwriting an existing project or repository, or other unrelated changes. All existing quality and security gates still apply.

## Environment and GitHub preflight (mandatory, AI-executed)

The assistant owns execution, not just advice. Apply this preflight to ZIP installation, new project generation and initial publication of an existing local project. Reuse working tools and credentials; do not reinstall tools unnecessarily. Do not request GitHub access for a local-only installation. The parent projects directory is only a grouping directory, never a Git repository. Apply the one-authorization rule above before making changes; do not request GitHub authorization for a local-only scope.

1. Check executable availability and actual versions: `git --version`, the runtimes and versions required by the local environment instructions; check `gh --version` and `gitleaks version` (must report 8.30.1) only when publication is authorized. Check Git identity with `git var GIT_COMMITTER_IDENT`; obtain missing name/email from the owner and configure locally where possible (or use process-scoped Git author/committer identity variables for the generator), never invent an identity.
2. On Windows, if a required tool is absent, use the existing installation authorization, then execute the local prerequisite installation instructions and, as applicable, `winget install --id=Git.Git -e`, `winget install --id=GitHub.cli -e`, or `winget install --id=Gitleaks.Gitleaks -e --version 8.30.1`. If Gitleaks is present but its version differs, obtain the pinned version under the same authorization using the supported package manager; never silently replace an unrelated tool. Check `winget --version` first. Use the supported package manager on other platforms within the same authorization. Refresh the terminal environment or open a new terminal as needed; recheck every installed tool and its version before continuing. Never silently change system settings, bypass an approval prompt, or report a tool installed solely on exit code. If installation is refused or fails, stop and report the exact blocker.
3. For publication, verify the exact authorized `owner/repository` and visibility; never infer the owner from the local grouping folder. Ensure `GH_HOST` is unset or `github.com`. Run `gh auth status --hostname github.com`. If not authenticated, initiate `gh auth login --hostname github.com` in an interactive terminal and let the owner complete the browser/device authorization. Recheck authentication. Under the existing publication authorization, configure Git credentials using `gh auth setup-git --hostname github.com` if needed. If permissions are insufficient for repository creation, Actions secrets (when a project explicitly needs them) or workflow publication, ask for the required permission, not a token in chat. Never print tokens, enable secret logging, or store credentials in project files.

## Initial publication (only with explicit authorization)

1. Run the project's local **Checks** from the project root, in order, and stop at the first failure. Create the initial local commit only after they pass. Verify the exact GitHub repository, visibility and existing authorization to create/use it and push `main`; do not ask for approval again if already covered. For a new remote, execute `gh repo create <owner>/<repo> --private --description "<description>"` (public only if explicitly requested). Do not use `--push`, `--source`, or initialize remote files. For an existing remote, verify it is the authorized repository. Never create a second repository to recover a failure.
2. Read `gh api --hostname github.com repos/<owner>/<repo>` and verify `full_name`, `owner.type` (`User` or `Organization`) and the authorized visibility. Stop if these cannot be verified. The mandatory Gitleaks CLI scan works for either owner type and requires no license key or repository secret. Run the [mandatory history scan](#mandatory-history-scan) before the initial push.
3. Verify `git ls-remote <authorized-url>` exits successfully and returns no refs; verify the URL identifies the authorized repository. If `origin` is absent, add it; if it differs, stop rather than replacing it without authorization. Confirm the branch is `main` and record `git rev-parse HEAD`. Only then execute `git push -u origin main`. Never force-push. Check `gh run list --repo <owner>/<repo> --workflow <local-workflow> --branch main --event push --commit <sha> --limit 1`; allow for delayed appearance, then watch the exact run with `gh run watch <id> --repo <owner>/<repo> --exit-status`. Confirm the run completed successfully. If no matching successful run can be verified, report remote verification as incomplete and do not archive the ZIP.
4. If interrupted after repository creation or a local commit, preserve both. Resume from the first unverified step after inspecting actual state, without rerunning the generator, recreating the remote, overwriting local files or blindly repeating a push. If refs already exist because a previous push succeeded, verify they match the authorized initial commit and verify its CI instead of republishing. If they differ, stop.

## Public portfolio release (separate explicit authorization)

Keep repositories private by default. Before changing a private repository to public, obtain explicit authorization for that exact repository and visibility change. Create a fresh mirror clone of the authorized remote in a temporary directory outside the project, verify that it contains the advertised refs, and run the [mandatory history scan](#mandatory-history-scan) there (including all refs and HEAD). Stop if cloning, scanning or verification fails, or if the remote refs change after the scan. Verify the required CI on the intended published commit and review the material for non-secret private data, third-party rights and sensitive content before changing visibility. Do not assume a clean scan makes the content safe to publish. Never automatically make an existing repository public as part of installation.

## Branches, pull requests and merges

- Do only what the owner asked. If a request is unclear or can be read two ways, ask before acting.
- Never push to `main` and never force-push. Work on a branch and open a pull request. (The one-time initial publication of a new project to its own empty repository, after explicit owner authorization, is the only exception.)
- Before every commit, run the checks listed in the project's local `AGENTS.md` under **Checks**, from the project root and in the listed order. Stop at the first failure and do not commit.
- Commits and pull requests use Conventional Commits (`feat:`, `fix:`, `chore:`) and carry no tool or vendor attribution lines.
- Never commit secrets. `.env` stays local; only `.env.example` is tracked.
- Merging, deleting files, branches or repositories, and anything else irreversible need the owner's explicit "yes" in the current conversation. A request to save a copy to GitHub, or any request that already says to merge, is that yes for squash-merging its own pull request after CI is green and deleting its working branch; do not ask again. If the owner asks to review first, wait.
- If any command fails: stop, say in plain words what failed and in what state the work was left, and what to do next. Never continue silently and never report success.
- Start work from `main`: first run `git remote -v`. If there is a remote, run `git switch main`, then `git pull --ff-only`. If it prints nothing, the project is local only: work on a branch from local `main`, run the checks and commit, and skip every pull, push and pull request step. Do not invent a remote. Publish only with the owner's explicit authorization for the exact `<owner>/<name>`, following the Environment and GitHub preflight and Initial publication procedure above.
- Create a branch with `git switch -c <type>/<short-name>`. When the work is done: commit. With a remote, then run the [mandatory history scan](#mandatory-history-scan). Only if it passes, run `git push -u origin <branch>`, run `gh pr create --title "<type>: <short summary>" --body-file <file>`, where `<file>` is a copy of the locally specified PR template outside the repository (for example in `$env:TEMP`) with the Summary filled in and only the boxes ticked that you verified, then run `gh pr checks --watch` and report the result. If `gh pr checks --watch` says "no checks reported", wait 15 seconds (`Start-Sleep -Seconds 15`) and run it once more; stop only if it fails again. Merge only when CI is green and the owner's yes covers it (otherwise ask for it then): run `gh pr merge --squash --delete-branch`, then `git switch main` and `git pull --ff-only`.
- When the owner asks to **save a copy to GitHub** (in Polish: "Zapisz kopię na GitHub"), follow the two rules above through to `main`: update `main`; if there are no changes to save, report that and create no empty branch or pull request; otherwise branch, check, commit, scan, push, open a pull request, wait for CI and, when it is green, squash-merge, delete the working branch, update local `main` and verify CI on `main`. This assigns no version numbers, tags or releases. The project needs a GitHub remote.

## Adoption and verification

Record runtime prerequisites, ordered checks, the required workflow and the PR template in the adopting project's AGENTS.md. Keep its repository language rules in force.

After owner approval, freeze the procedure and version notes, update the changelog and publish a byte-identical deliverables/git-github.md. Record the exact snapshot path. Update the source project's AGENTS.md, README and GitHub agent references in the same commit.

For a source ZIP, read AGENTS.md, the selected agent and the referenced deliverable inside the validated archive before extraction. For a consumer ZIP, read the managed section in AGENTS.md and verify its content against the committed manifest offline. Reject a missing or inconsistent procedure. Check the actual release archive and record its SHA-256 separately from the commit SHA.

Before publishing a procedure tag, confirm the required successful push workflow on main for the exact merged commit and test the ZIP built from that commit. Verify the active GitHub rules covering tag creation, update and deletion for the intended name. An authorized publisher may publish git-github-vX.Y.0 for approved document vX.Y. Verify the remote tag resolves to the intended commit. A save request alone does not publish a release.
