---
name: awesome-dot-skill
description: >-
  Let agents claim Git work from Dot, verify the change with a trusted receipt, and merge
  only after a human approves the exact candidate SHA. Use when an agent must land code in a
  shared branch without gaining direct push rights: claim the task scope, build and test in a
  disposable clone, produce a verification receipt bound to the candidate, then publish
  through a separate publisher that never executes candidate code.
---

# awesome-dot-skill

Agent-facing entry for the tooling in this repository. The six wrappers below are the
whole interface; this file only tells you **when** to use them and **what must be true**
before you call the next one.

## When this applies

Trigger this skill when any of the following is true:

- An agent (Dot room, cloud workspace, sub-agent) must change code in a branch it does
  **not** have push rights to.
- Two or more agents may touch the same task, and double work must be prevented.
- "The tests passed" needs to survive as evidence a **different process** can re-check.
- A change must reach the protected branch only after a human confirms the exact commit.

Do **not** use it for: read-only exploration, one-off local scripts nobody else consumes,
or repos where the agent legitimately owns push rights and no approval is wanted.

## Required inputs before you start

| Input | Why it is required |
|---|---|
| `repo` | Which logical repository the task belongs to (the claim namespace is per repo). |
| `task` | One task per `repo/task`. Two tasks must never share a claim. |
| `base_sha` | The patch must apply on this exact commit; a moving base invalidates the receipt. |
| Allowed paths | The claim scope; writes outside it must be refused, not warned about. |
| Acceptance command | The command the trusted runner will execute to judge the candidate. |

## Boundaries you must not cross

- **Claim before you write.** No writes outside the claimed scope.
- **Never push the protected branch yourself.** Only the publisher writes it, and only
  with `--confirm <full target SHA>`.
- **The verifier must not hold publish credentials.** Verification runs in an isolated
  clone with a cleaned environment.
- **The publisher never executes candidate code.** It does git plumbing only.
- **Zero tests, failed tests, load errors, timeouts → refuse.** "Compile passes" is a
  pre-check, not a pass.
- **A matching hash does not make a file safe or trustworthy.** Verification establishes
  byte identity, not trustworthiness.
- **Do not rewrite shared history.** Rollback is a new commit through the same gate.

## The six actions

| Action | Command | What it does |
|---|---|---|
| Claim | `awfk-claim` | Claim / hand over a task, verify ownership, run claim gates. Subcommands: `claim`, `handover`, `verify`, `release`, `gate`, `branch`. |
| Pre-merge check | `awfk-merge_gate` | Check branch, worktree, clean tree, claim scope, trusted tests before merging. |
| Verify / publish | `awfk-verify_publish` | Verify a candidate in an isolated clone, publish after approval, or prepare a rollback. |
| Trusted tests | `awfk-trusted_runner` | Run the acceptance tests and emit a receipt bound to the candidate SHA and the expected test list from the base ref. |
| Publish-gate regression | `awfk-regression_gate` | Prove that zero-test and false-green candidates are refused and leave `main` untouched. |
| Artifact store | `awfk-artifact_store` | Job workspace, ledger, two-stage cleanup with a 24-hour grace period, inventory. |

## Typical sequence

```bash
awfk-claim claim  --repo <repo> --task <task> --paths "<glob>"      # 1. claim scope
awfk-merge_gate   --repo <repo> --task <task>                        # 2. pre-merge checks
awfk-trusted_runner --base <base_sha> --candidate <sha> -- <cmd>     # 3. trusted receipt
awfk-verify_publish verify   --candidate <sha>                       # 4. independent verify
awfk-verify_publish publish  --candidate <sha> --confirm <sha>       # 5. human-approved publish
awfk-verify_publish rollback --to <sha>                              # (optional) new-commit rollback
```

Each wrapper prints JSON; treat a non-zero exit as "stop and report", not "retry until green".

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.4/install.sh | sh
```

Runtime paths (`~/.local/share/agent-workflow-kit`, `~/.cache/agent-workflow-kit`), the
package name and `AWFK_*` env vars are intentionally unchanged across renames, so existing
installs keep working.

## License

Apache-2.0.
