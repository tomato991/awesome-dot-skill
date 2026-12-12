# awesome-dot-skill

**English** · [简体中文](README.zh-CN.md)

`v0.1.3` · Preview · Apache-2.0

**Skill entry**: [`SKILL.md`](SKILL.md) — when to claim, what must be true before publishing.

Claim Git tasks, verify each change, and merge only with human approval.

---

## 1. Install

The repository name has changed. The `agent-workflow-kit` package, install and cache paths, `awfk-*` commands, and `AWFK_*` settings stay the same.

These one-line installers execute downloaded code; review the installer at the pinned tag first, or run it from a checkout you trust.

**macOS / Linux / WSL / Git Bash**

```bash
curl -fsSL https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.3/install.sh | sh
```

**Windows (PowerShell 5+)**

```powershell
irm 'https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.3/install.ps1' | iex
```

The POSIX shell installer supports `--prefix`, `--bin`, `--version`, `--repo`, `--from`, `--uninstall`, and `--dry-run`. It never uses `sudo`, never edits `PATH` or shell profiles, never installs dependencies, never logs in, and never creates keys.

From a checkout, preview the install first:

```bash
sh install.sh --dry-run
sh install.sh --prefix "$HOME/.local/share/agent-workflow-kit"
```

Installed wrappers: `awfk-claim`, `awfk-merge_gate`, `awfk-verify_publish`, `awfk-trusted_runner`, `awfk-regression_gate`, `awfk-artifact_store`.

---

## 2. Quick start

From the repository root:

```bash
bash examples/local-bare-demo.sh
```

The demo creates a local bare Git repository, races two claims for the same task, makes a commit, produces a trusted verification receipt, and attempts to publish without human approval. The expected result is that publishing is refused. No account, browser, or key is needed.

```bash
make doctor   # environment check
make check    # everything that runs without network
```

See `examples/config.example.toml` for a starting point.

---

## 3. What's included

| Path | Purpose |
| --- | --- |
| `scripts/claim.py` | Claim and hand over tasks; verify ownership and run claim gates. |
| `scripts/merge_gate.py` | Run pre-merge checks. |
| `scripts/verify_publish.py` | Verify a candidate, publish after approval, or prepare a rollback. |
| `scripts/trusted_runner.py` | Run trusted tests and produce a verification receipt. |
| `scripts/regression_gate.py` | Check that zero tests and false-green results block publishing. |
| `scripts/artifact_store.py` | Initialize a workspace, record and list artifacts, clean up tracked files, and run an inventory. |
| `adapters/base.py` · `adapters/local.py` | Define the `Channel` interface (`resolve`, `fetch_once`, `fetch` with bounded retries) and provide a local adapter. |
| `adapters/artifact_verify.py` | Define `Receipt`; `verify_receipt` checks file existence, byte count, and SHA-256. |

---

## 4. Safety and limitations

- Keep agent writes on **staging**. Agents hold a staging-only write credential.
- Run verification **without** publishing credentials, and keep the publisher separate from code under review. The publisher never executes candidate branch code.
- The local gate does **not** replace server-side branch protection.
- Review the verification receipt and approve the exact candidate before publishing. Reverify and seek approval again if the candidate or the target branch head changes.
- Prepare rollbacks for review rather than force-pushing shared history: rollback creates a new commit and goes through the same gate.
- A fetch is successful only when the file exists locally and its byte count and SHA-256 match the receipt. **A matching hash does not establish that a file is safe or trustworthy.**
- Two-stage cleanup uses a 24-hour grace period and rechecks references under lock before deletion.
- This release includes **no** Dot or web-session drivers, real credentials, or private repository names. It does not promise hosted-service compatibility, account or quota availability, or a stable interface during Preview.

---

## 5. Tests and release checks

```bash
make doctor
make test
make regression
make demo
make check
make release-check
```

Eight test cases run offline across `tests/test_claim.py`, `tests/test_publish_gate.py`, `tests/test_artifact_store.py`, and `tests/test_channel_retry.py`. The CI workflow runs only offline tests and requires no credentials. These tests do not certify live integrations. If GitHub Actions is unavailable for your account, run `make check` locally — it is the same offline suite.

| Make target | Use |
| --- | --- |
| `doctor` | Check the local environment. |
| `test` | Run the offline tests. |
| `regression` | Run the publish-gate regression cases. |
| `demo` | Run the local bare-repository demo. |
| `check` | Run the local checks. |
| `release-check` | Run `check` plus the redaction scan. |
| `install` / `uninstall` | Install or remove the local tools. |

Before publishing a release, run `make release-check` and use `examples/scan-tree.sh` to scan for information that should not ship.

---

## 6. Contributing and reporting

Contributions are welcome through pull requests against `main`; keep changes small and include an offline test. Report security issues privately as described in [SECURITY.md](SECURITY.md) — do not open a public issue for a vulnerability.

## 7. License

Licensed under [Apache-2.0](LICENSE).
