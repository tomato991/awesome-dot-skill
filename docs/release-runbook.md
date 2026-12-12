# Release runbook

## Before tagging

```bash
make check          # doctor + offline tests + regression + demo
make release-check  # check + redaction scan of the tree
git status --porcelain   # must be empty
```

The redaction scan (`examples/scan-tree.sh`) fails on absolute user paths, private tokens,
private keys, conversation or library identifiers, and internal names. Fix the source, do
not silence the scan.

## Tagging

```bash
git tag -a v0.1.2 -m "v0.1.2 (Preview)"
git push origin v0.1.2
```

## Verify the artifact you publish

```bash
tmp=$(mktemp -d)
curl -fsSL https://codeload.github.com/tomato991/dot-git-claim-to-merge/tar.gz/refs/tags/v0.1.2 -o "$tmp/src.tar.gz"
tar -xzf "$tmp/src.tar.gz" -C "$tmp"
(cd "$tmp"/dot-git-claim-to-merge-0.1.2 && make check)
```

## Verify the one-line installer from a clean home

```bash
home=$(mktemp -d)
HOME="$home" sh install.sh --prefix "$home/.local/share/agent-workflow-kit" --bin "$home/.local/bin"
ls "$home/.local/bin"    # awfk-* wrappers
HOME="$home" sh install.sh --prefix "$home/.local/share/agent-workflow-kit" --bin "$home/.local/bin" --uninstall
```

## Rollback

Prepare a rollback plan and review the diff before applying it:

```bash
python3 scripts/verify_publish.py rollback --repo <repo> --to <good-sha>
```

Applying requires `--confirm <good-sha>` and produces a new revert commit that must pass
the same gate. Never force-push `main`.
