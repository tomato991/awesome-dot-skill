# Changelog

All notable changes to this project are documented here. This project follows
[Semantic Versioning](https://semver.org/) once it reaches 1.0.

## v0.1.3 — Preview

- Rename the repository to `awesome-dot-skill` — the direct name for what this is:
  the skill set that lets agents **claim Git work from Dot, verify it, and merge
  only after human approval**.
- Installers, bilingual README, release runbook and project links point at the new slug.
- Unchanged on purpose: package name `agent-workflow-kit`, install root
  `~/.local/share/agent-workflow-kit`, cache `~/.cache/agent-workflow-kit`,
  `AWFK_*` env vars and the existing claim namespace. Renaming runtime paths would
  break every existing install.
- Supersedes the two earlier renames (`agent-workflow-kit` → `git-agent-publish-gate`
  → `dot-git-claim-to-merge`). Both old names redirect here.

## v0.1.2 — Preview

- Rename the repository to `dot-git-claim-to-merge` and update both installers,
  documentation, and project links. The package name, install and cache paths,
  `awfk-*` commands, and `AWFK_*` settings are unchanged.

## v0.1.0 — Preview

First public preview. Interfaces and receipt formats may change before 1.0.

### Added

- **Claim protocol** (`scripts/claim.py`): atomic claim refs
  (`refs/heads/claims/issue-<N>`) created with `--force-with-lease=<ref>:`, read-back
  verification, `handover`, `verify`, and `gate` subcommands, branch scheme
  `agent/<batch>/<task>-<agent>`.
- **Merge gate** (`scripts/merge_gate.py`): pre-merge checks on branch, worktree, clean
  tree, claim scope, and trusted tests.
- **Verifier / publisher split** (`scripts/verify_publish.py`): verification runs in an
  independent temporary clone with a cleaned environment; the publisher performs git
  plumbing only, never executes candidate branch code, and requires
  `--confirm <target-sha>`.
- **Trusted receipts** (`scripts/trusted_runner.py`): test results bound to the candidate
  SHA and to an expected test list taken from the base ref.
- **Publish-gate regression** (`scripts/regression_gate.py`): zero-test and false-green
  cases must be refused and must leave `main` untouched.
- **Artifact store** (`scripts/artifact_store.py`): job workspace, ledger, two-stage
  cleanup with a 24-hour grace period, lock-guarded re-check, reference and pin
  protection, inventory mode for unmanaged paths.
- **Channel adapters** (`adapters/`): `Channel` interface with bounded re-fetch of the
  *same* artifact id, local adapter, and receipt verification on byte count and SHA-256.
- **Installers**: POSIX `install.sh` (one-line `curl | sh`, `--prefix`, `--bin`,
  `--version`, `--repo`, `--from`, `--uninstall`, `--dry-run`) and `install.ps1` for
  Windows PowerShell. No `sudo`, no `PATH` rewriting, idempotent.
- **Offline demo** (`examples/local-bare-demo.sh`): two-claim race, commit, trusted
  receipt, and a refused publish — no account, browser, or key required.
- **Offline CI** (`.github/workflows/offline.yml`) and `make check` / `make release-check`.

### Explicitly not included

- No Dot or web-session drivers, no browser download automation, no real credentials.
- No claim of hosted-service compatibility, model or quota availability, or SLA.
