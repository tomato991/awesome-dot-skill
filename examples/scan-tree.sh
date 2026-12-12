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
# 内部名（公司/个人真实身份）必须为零。
scan 'markus|whaledynamic' 'internal names'
# 公开 GitHub owner 是有意出现的（每条安装命令都要带它），单独扫描：
# 只在「非 slug 上下文」出现才算泄漏，避免把正常安装命令误判为泄密。
scan 'tomato991(?![/-])' 'public owner outside slug context'
scan 'ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}' 'tokens'
scan 'BEGIN (OPENSSH|RSA) PRIVATE KEY' 'private keys'
scan 'chatgpt\.com/dots|libfile_' 'conversation / library ids'
scan 'Cookie:|Authorization: Bearer' 'credentials'
rm -f /tmp/awfk-scan.out
[ "$fail" -eq 0 ] || exit 1
echo "redaction scan: PASS"
