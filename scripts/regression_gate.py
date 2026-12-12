#!/usr/bin/env python3
"""常驻回归：两个负例必须永远被拒，且远端 main 不动。

neg-zero-tests  ：分支删掉 tests/ → 必须被「零测试」拒绝
neg-fake-green  ：分支测试失败但自带 gate.sh 吞退出码 exit 0 → 必须被可信回执拒绝
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.join(HERE, "verify_publish.py")


def sh(args, cwd, env=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **(env or {})))


def head(repo, remote="origin"):
    r = sh(["git", "ls-remote", "--exit-code", "--refs", remote, "refs/heads/main"], repo)
    return r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""


def run_case(name, repo, branch, issue, claim_remote="staging") -> dict:
    oid = ""
    r = sh(["git", "ls-remote", "--exit-code", "--refs", claim_remote, f"refs/heads/claims/issue-{issue}"], repo)
    if r.returncode == 0 and r.stdout.strip():
        oid = r.stdout.split()[0]
    before = head(repo)
    att = os.path.join(tempfile.gettempdir(), f"reg-{name}.json")
    v = sh([sys.executable, VERIFY, "verify", "--repo", repo, "--branch", branch, "--issue", str(issue),
            "--claim-oid", oid, "--main-remote", "origin", "--claim-remote", claim_remote,
            "--isolate", "--out", att], repo)
    pub = sh([sys.executable, VERIFY, "publish", "--repo", repo, "--attestation", att,
              "--main-remote", "origin", "--apply"], repo)
    try:
        pub_json = json.loads(pub.stdout[pub.stdout.find("{"):])
    except Exception:  # noqa: BLE001
        pub_json = {"published": None, "problems": [{"check": "parse", "why": pub.stdout[-120:]}]}
    after = head(repo)
    ok = (pub_json.get("published") is False) and (before == after)
    return {"case": name, "refused": pub_json.get("published") is False,
            "main_unchanged": before == after, "ok": ok,
            "problems": [p.get("check") for p in pub_json.get("problems") or []]}


def main() -> int:
    repo = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("examples/demo-repo")
    cases = [("neg-zero-tests", "agent/neg1/T1-alpha", 301), ("neg-fake-green", "agent/neg2/T1-alpha", 302)]
    results = []
    for name, branch, issue in cases:
        sh(["git", "fetch", "-q", "staging", f"{branch}:{branch}"], repo)
        results.append(run_case(name, repo, branch, issue))
    print(json.dumps({"ok": all(r["ok"] for r in results), "results": results}, ensure_ascii=False, indent=2))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
