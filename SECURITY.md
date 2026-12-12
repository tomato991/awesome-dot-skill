# Security policy

## Reporting a vulnerability

Report privately through GitHub Security Advisories ("Report a vulnerability") on this
repository. Do not open a public issue for a vulnerability, and do not include real
credentials, tokens, session cookies, or private repository URLs in a report.

Expect an acknowledgement within a few days. Please include: affected version or commit,
the exact command used, the observed behaviour, and the smallest reproduction you can
share.

## Scope

This kit is local tooling. In scope:

- a way to make the publisher push a candidate that the verifier did not approve;
- a way to obtain publisher credentials from inside the verifier's execution environment;
- a way to defeat the claim protocol so two agents both believe they own one task;
- a cleanup path that deletes artifacts still referenced, pinned, or unverified.

Out of scope: hosted-service behaviour, account or quota state, and anything requiring
credentials you were not given.

## What this kit does not do

- It does not replace server-side branch protection.
- It does not sandbox arbitrary code. The verifier isolation (independent clone, cleaned
  environment, optional `sandbox-exec` profile on macOS) reduces reachable credentials; it
  is not a security boundary against a determined attacker on the same OS user.
- A matching SHA-256 proves the bytes you received equal the bytes the producer hashed.
  It does not prove the content is safe or that the producer is trustworthy.

## Handling leaks

If a real credential was ever printed, committed, or captured in a log, rotate it. Deleting
the file is not enough: treat the credential as compromised and re-issue it.
