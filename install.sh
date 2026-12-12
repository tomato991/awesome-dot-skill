#!/bin/sh
# awesome-dot-skill installer — POSIX sh, no sudo, idempotent.
#
# One line (macOS / Linux / WSL / Git Bash):
#   curl -fsSL https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.3/install.sh | sh
#
# Options (env or flags):
#   --prefix DIR     install root        (default: $HOME/.local/share/agent-workflow-kit)
#   --bin DIR        wrapper dir         (default: $HOME/.local/bin)
#   --version TAG    release tag         (default: $AWFK_DEFAULT_VERSION, see below)
#   --repo SLUG      owner/repo          (default: tomato991/awesome-dot-skill)
#   --from PATH|URL  install from a local dir or a tarball URL
#   --uninstall      remove wrappers and install root
#   --dry-run        print actions only
set -eu

REPO_SLUG="${AWFK_REPO:-tomato991/awesome-dot-skill}"
AWFK_DEFAULT_VERSION="v0.1.3"
VERSION="${AWFK_VERSION:-$AWFK_DEFAULT_VERSION}"
PREFIX="${AWFK_PREFIX:-$HOME/.local/share/agent-workflow-kit}"
BIN="${AWFK_BIN:-$HOME/.local/bin}"
FROM=""
ACTION=install
DRY=0
TOOLS="claim merge_gate verify_publish trusted_runner regression_gate artifact_store"

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
run() { if [ "$DRY" -eq 1 ]; then say "  would: $*"; else "$@"; fi; }

while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX="$2"; shift 2 ;;
    --bin) BIN="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    --repo) REPO_SLUG="$2"; shift 2 ;;
    --from) FROM="$2"; shift 2 ;;
    --uninstall) ACTION=uninstall; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

# ---------- uninstall ----------
if [ "$ACTION" = uninstall ]; then
  for t in $TOOLS; do run rm -f "$BIN/awfk-$t"; done
  run rm -rf "$PREFIX"
  say "uninstalled (prefix=$PREFIX, bin=$BIN)"
  exit 0
fi

# ---------- preflight ----------
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1; then
    if "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,8) else 1)' 2>/dev/null; then PY="$c"; break; fi
  fi
done
[ -n "$PY" ] || die "Python >= 3.8 not found (macOS: brew install python; Linux: apt/dnf install python3)"
command -v git >/dev/null 2>&1 || die "git not found"

OS="$(uname -s 2>/dev/null || echo unknown)"
say "awesome-dot-skill • os=$OS • python=$PY • version=$VERSION"

# ---------- fetch ----------
TMP="$(mktemp -d 2>/dev/null || mktemp -d -t awfk)"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT INT HUP TERM

SRC=""
if [ -n "$FROM" ]; then
  case "$FROM" in
    http://*|https://*)
      if command -v curl >/dev/null 2>&1; then curl -fsSL "$FROM" -o "$TMP/src.tar.gz"
      elif command -v wget >/dev/null 2>&1; then wget -qO "$TMP/src.tar.gz" "$FROM"
      else die "need curl or wget to download $FROM"; fi
      run tar -xzf "$TMP/src.tar.gz" -C "$TMP"
      SRC="$(find "$TMP" -maxdepth 1 -type d -name '*awesome-dot-skill*' | head -n 1)"
      ;;
    *) SRC="$FROM" ;;
  esac
elif [ -d "./scripts" ] && [ -f "./install.sh" ]; then
  SRC="."
else
  URL="https://codeload.github.com/$REPO_SLUG/tar.gz/refs/tags/$VERSION"
  say "downloading $URL"
  if command -v curl >/dev/null 2>&1; then curl -fsSL "$URL" -o "$TMP/src.tar.gz"
  elif command -v wget >/dev/null 2>&1; then wget -qO "$TMP/src.tar.gz" "$URL"
  else die "need curl or wget"; fi
  run tar -xzf "$TMP/src.tar.gz" -C "$TMP"
  SRC="$(find "$TMP" -maxdepth 1 -type d -name '*awesome-dot-skill*' | head -n 1)"
fi
[ -n "$SRC" ] && [ -d "$SRC" ] || die "source tree not found"

# ---------- install ----------
mkdir -p "$PREFIX" "$BIN"
run rm -rf "$PREFIX/scripts" "$PREFIX/adapters" "$PREFIX/tests" "$PREFIX/docs" "$PREFIX/examples" "$PREFIX/Makefile"
for d in scripts adapters tests docs examples; do
  [ -d "$SRC/$d" ] && run cp -R "$SRC/$d" "$PREFIX/"
done
for f in Makefile README.md README.zh-CN.md LICENSE CHANGELOG.md SECURITY.md; do
  [ -f "$SRC/$f" ] && run cp "$SRC/$f" "$PREFIX/"
done

for t in $TOOLS; do
  target="$PREFIX/scripts/$t.py"
  [ -f "$target" ] || [ -f "$target" ] || { [ -f "$PREFIX/scripts/claim.py" ] || true; }
done

make_wrapper() {
  name="$1"; script="$2"
  w="$BIN/awfk-$name"
  if [ "$DRY" -eq 1 ]; then say "  would write wrapper $w"; return 0; fi
  {
    printf '#!/bin/sh\n'
    printf 'exec %s "%s/scripts/%s" "$@"\n' "$PY" "$PREFIX" "$script"
  } > "$w"
  chmod +x "$w"
}
for t in $TOOLS; do
  if [ -f "$PREFIX/scripts/$t.py" ]; then make_wrapper "$t" "$t.py"; fi
done

if [ "$DRY" -eq 0 ]; then
  "$PY" "$PREFIX/scripts/trusted_runner.py" --help >/dev/null 2>&1 || true
  say ""
  say "installed: $PREFIX"
  say "wrappers : $BIN/awfk-{claim,merge_gate,verify_publish,trusted_runner,regression_gate,artifact_store}"
  case ":$PATH:" in
    *":$BIN:"*) say "PATH ok" ;;
    *) say "add to PATH:  export PATH=\"\$PATH:$BIN\"" ;;
  esac
  say "next: awfk-claim --help   |   make -C \"$PREFIX\" check"
fi
