# Architecture

```
 agent A ─┐                    ┌─ verifier (no write credential) ─┐
 agent B ─┼─► staging mirror ──┤  independent clone, clean env     ├─► receipt ─► human
 agent C ─┘   (agent-writable) └─ trusted tests, expected list ──┘   approval
                                                                        │
                                                        publisher (only writer)
                                                        git plumbing + gate
                                                                        │
                                                                     main
```

## Pieces

- **Claim refs** — `refs/heads/claims/issue-<N>`. Created atomically with
  `git push --force-with-lease=<ref>:`, i.e. the ref must not exist. The OID is read back
  and compared before any work starts.
- **Staging mirror** — the only remote agents may write to. `main` is written by the
  publisher alone.
- **Verifier** — checks out the candidate in an independent temporary clone (no shared
  `.git`, refs, hooks, or config), runs the trusted runner, and emits a receipt bound to
  the candidate SHA, the base ref, and the expected test list.
- **Publisher** — verifies the receipt, re-reads the claim OID and target head, checks the
  tree hash and fast-forward relation, then pushes. It never executes branch code.
- **Artifact store** — ledger of artifacts with references, leases, pins, and expiry.
  Cleanup is two-stage: mark for deletion, wait 24h, then re-check under a lock.

## Invariants

1. An agent holds a staging-only write credential; the publisher holds the only `main`
   write credential.
2. Verification happens without publishing credentials; publishing executes no candidate
   code.
3. Publishing requires a receipt with a non-empty passed set, no failures, no runner
   errors, and every expected test present.
4. If the claim OID, the target head, or the candidate tree changes, the receipt is void.
5. An artifact counts as delivered only when it exists locally with matching bytes and
   SHA-256.
6. Deletion requires: terminal state, expiry, no references, no lease, not pinned, and a
   re-check inside the cleanup lock.
