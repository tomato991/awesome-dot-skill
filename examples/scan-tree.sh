#!/bin/sh
# 脱敏扫描 / redaction scan: fail if the tree still contains local paths,
# private tokens or conversation identifiers.
set -eu
fail=0
scan() {
  pattern="$1"; label="$2"
  if grep -rIn --exclude-dir=.git --exclude=scan-tree.sh -E "$pattern" . >/tmp/awfk-scan.out 2>/dev/null; then
    printf 'FAIL: %s\n' "$label"; head -n 5 /tmp/awfk-scan.out; fail=1
  else
    printf 'ok: %s\n' "$label"
  fi
}
scan '/Users/[a-z]+' 'absolute user paths'
scan 'markus|whaledynamic|tomato991' 'internal names'
scan 'ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}' 'tokens'
scan 'BEGIN (OPENSSH|RSA) PRIVATE KEY' 'private keys'
scan 'chatgpt\.com/dots|libfile_' 'conversation / library ids'
scan 'Cookie:|Authorization: Bearer' 'credentials'
rm -f /tmp/awfk-scan.out
[ "$fail" -eq 0 ] || exit 1
echo "redaction scan: PASS"
