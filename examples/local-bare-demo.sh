#!/bin/sh
# 五分钟快跑 / five-minute demo — needs no account, no browser, no real key.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PY:-python3}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
trap 'exit 1' INT HUP TERM

say() { printf '%s\n' "$*"; }
g() { git -C "$1" "${@:2}"; }

say "== 1/5 create a bare origin + two agent clones =="
git init -q --bare "$TMP/origin.git"
git clone -q "$TMP/origin.git" "$TMP/seed"
g "$TMP/seed" config user.name dev
g "$TMP/seed" config user.email dev@example.com
mkdir -p "$TMP/seed/tests"
cat > "$TMP/seed/tests/test_ok.py" <<'PY'
def test_ok():
    assert 1 + 1 == 2
PY
echo "demo" > "$TMP/seed/README.md"
g "$TMP/seed" add -A
g "$TMP/seed" commit -qm init
g "$TMP/seed" branch -M main
g "$TMP/seed" push -q -u origin main
for n in a b; do
  git clone -q "$TMP/origin.git" "$TMP/$n"
  g "$TMP/$n" config user.name "agent-$n"
  g "$TMP/$n" config user.email "$n@example.com"
done

say "== 2/5 agent a claims issue 1, agent b is refused =="
"$PY" "$ROOT/scripts/claim.py" claim --repo "$TMP/a" --issue 1 --batch demo --task T1 --agent a >"$TMP/a.json"
cat "$TMP/a.json" | "$PY" -c "import json,sys;d=json.load(sys.stdin);print('  claim a:',d['ok'],d['claim_oid'][:12])"
"$PY" "$ROOT/scripts/claim.py" claim --repo "$TMP/b" --issue 1 --batch demo --task T1 --agent b >"$TMP/b.json" || true
cat "$TMP/b.json" | "$PY" -c "import json,sys;d=json.load(sys.stdin);print('  claim b:',d['ok'],d.get('reason'))"

say "== 3/5 agent a commits inside the claimed scope =="
g "$TMP/a" checkout -q -B agent/demo/T1-a
mkdir -p "$TMP/a/docs"
echo "claimed change" > "$TMP/a/docs/note.md"
g "$TMP/a" add -A
g "$TMP/a" commit -qm "docs: claimed change"
g "$TMP/a" push -q -f origin HEAD:refs/heads/agent/demo/T1-a

say "== 4/5 verifier produces a trusted receipt (isolated clone) =="
"$PY" "$ROOT/scripts/verify_publish.py" verify \
  --repo "$TMP/a" --branch agent/demo/T1-a --issue 1 \
  --main-remote origin --claim-remote origin --isolate --out "$TMP/att.json" \
  | "$PY" -c "import json,sys;d=json.load(sys.stdin);r=d['tests_receipt'];print('  verify:',d['ok'],'tests',len(r['passed']),'/',len(r['expected_tests']))"

say "== 5/5 publisher refuses without human confirmation =="
"$PY" "$ROOT/scripts/verify_publish.py" publish --repo "$TMP/a" --attestation "$TMP/att.json" \
  --main-remote origin --apply | "$PY" -c "import json,sys;d=json.load(sys.stdin);print('  publish:',d.get('published'),'|',d.get('reason'))"

say ""
say "demo done — nothing was pushed to a real main branch."
