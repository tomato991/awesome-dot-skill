#!/usr/bin/env python3
"""本地合并门禁：私有仓库没 GitHub Pro 时，服务端 required checks 开不了，
改成「合并前必须在本机跑完三道门禁」——不通过不许合。

用法：
  merge_gate.py --repo examples/demo-repo --branch agent/rc2/T2-alpha --issue 43 --claim-oid <OID>
  merge_gate.py ... --apply     # 三道全过才 rebase 到 main 并推送
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any, Dict, List


def sh(args: List[str], cwd: str, env: Dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **(env or {})))


def run_check(name: str, cmd: List[str], cwd: str, env: Dict[str, str] | None = None) -> Dict[str, Any]:
    r = sh(cmd, cwd, env)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    return {"check": name, "ok": r.returncode == 0, "exit": r.returncode, "output": out[-300:]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="三道门禁 + 合并")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--branch", required=True)
    ap.add_argument("--issue", required=True)
    ap.add_argument("--claim-oid", required=True)
    ap.add_argument("--apply", action="store_true", help="三道全过才真正 rebase+push")
    args = ap.parse_args(argv)

    repo = os.path.abspath(args.repo)
    checks: List[Dict[str, Any]] = []

    cur = sh(["git", "branch", "--show-current"], repo)
    checks.append({"check": "on-branch", "ok": cur.stdout.strip() == args.branch, "output": cur.stdout.strip()})
    wt = sh(["git", "worktree", "list", "--porcelain"], repo)
    n = wt.stdout.count(f"branch refs/heads/{args.branch}")
    checks.append({"check": "single-worktree", "ok": n == 1, "output": f"count={n}"})
    st = sh(["git", "status", "--porcelain"], repo)
    dirty = [l for l in st.stdout.splitlines() if "__pycache__" not in l and not l.strip().endswith(".pyc")]
    checks.append({"check": "clean-tree", "ok": not dirty, "output": "\n".join(dirty)[:200]})

    env = {"ISSUE": args.issue, "CLAIM_OID": args.claim_oid}
    checks.append(run_check("claim-scope", [sys.executable, "scripts/claim_scope.py"], repo, env))
    checks.append(run_check("build-test", [sys.executable, "scripts/build_test.py"], repo))
    checks.append(run_check("integration", [sys.executable, "scripts/integration.py"], repo))

    ok = all(c["ok"] for c in checks)
    result: Dict[str, Any] = {"ok": ok, "applied": False, "checks": checks}

    if ok and args.apply:
        rb = sh(["git", "rebase", "origin/main"], repo)
        if rb.returncode != 0:
            sh(["git", "rebase", "--abort"], repo)
            result.update({"ok": False, "error": "rebase 冲突，需作者自行解决", "output": (rb.stdout + rb.stderr)[-300:]})
        else:
            push = sh(["git", "push", "origin", f"{args.branch}:main"], repo)
            result["applied"] = push.returncode == 0
            if push.returncode != 0:
                result.update({"ok": False, "error": "推送 main 失败（可能被保护）", "output": push.stderr[-300:]})
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
