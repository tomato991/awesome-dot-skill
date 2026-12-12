#!/usr/bin/env python3
"""多 agent 并行 Git 认领协议（the reviewer 规范，全部走 git ref 原子创建）。

规则：
  - 认领 ref：refs/heads/claims/issue-<ISSUE>，用 --force-with-lease=<ref>:（空预期 = 必须不存在）原子创建；
  - 分支：agent/<batch_id>/<task_id>-<agent>，对应专用 worktree；
  - claim.json 记录 issue/owner/run_id/batch_id/task_id/base_sha/paths/depends_on/expires_at；
  - 回读 OID 一致才算认领成功；过期只告警，不自动抢占。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from typing import Any, Dict, List, Optional

CLAIM_PREFIX = "refs/heads/claims/issue-"


def git(*args: str, cwd: Optional[str] = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def out(*args: str, cwd: Optional[str] = None) -> str:
    return git(*args, cwd=cwd).stdout.strip()


def claim_ref(issue: str) -> str:
    return f"{CLAIM_PREFIX}{issue}"


def branch_name(batch: str, task: str, agent: str) -> str:
    return f"agent/{batch}/{task}-{agent}"


def cmd_claim(args) -> int:
    ref = claim_ref(args.issue)
    exists = subprocess.run(["git", "ls-remote", "--exit-code", "--refs", "origin", ref], capture_output=True, text=True)
    if exists.returncode == 0:
        current = exists.stdout.split()[0]
        print(json.dumps({"ok": False, "reason": "已被认领", "issue": args.issue, "claim_oid": current}, ensure_ascii=False))
        return 2

    claim = {
        "issue": args.issue,
        "owner": args.owner,
        "agent": args.agent,
        "run_id": args.run_id or uuid.uuid4().hex[:12],
        "batch_id": args.batch,
        "task_id": args.task,
        "base_sha": args.base_sha or out("rev-parse", "origin/main"),
        "paths": args.paths or [],
        "depends_on": args.depends_on or [],
        "branch": branch_name(args.batch, args.task, args.agent),
        "created_at": int(time.time()),
        "expires_at": int(time.time()) + args.ttl,
    }

    idx = tempfile.NamedTemporaryFile(delete=False)
    idx.close()
    env = dict(os.environ, GIT_INDEX_FILE=idx.name)
    try:
        subprocess.run(["git", "read-tree", "--empty"], env=env, check=True, capture_output=True)
        blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=json.dumps(claim), text=True,
                              capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},claim.json"], env=env, check=True, capture_output=True)
        tree_oid = subprocess.run(["git", "write-tree"], env=env, capture_output=True, text=True, check=True).stdout.strip()
    finally:
        os.unlink(idx.name)

    commit = subprocess.run(
        ["git", "commit-tree", tree_oid, "-m", f"claim issue {args.issue} by {args.agent} ({args.batch}/{args.task})"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    push = subprocess.run(
        ["git", "push", f"--force-with-lease={ref}:", "origin", f"{commit}:{ref}"],
        capture_output=True, text=True,
    )
    if push.returncode != 0:
        print(json.dumps({"ok": False, "reason": "原子创建失败（可能被抢）", "stderr": push.stderr[-300:]}, ensure_ascii=False))
        return 2

    back = subprocess.run(["git", "ls-remote", "--exit-code", "--refs", "origin", ref], capture_output=True, text=True)
    got = back.stdout.split()[0] if back.returncode == 0 and back.stdout.strip() else ""
    ok = got == commit
    print(json.dumps({"ok": ok, "issue": args.issue, "claim_oid": commit, "readback_oid": got, "claim": claim}, ensure_ascii=False, indent=2))
    return 0 if ok else 3


def _make_claim_commit(claim: Dict[str, Any], msg: str) -> str:
    idx = tempfile.NamedTemporaryFile(delete=False); idx.close()
    env = dict(os.environ, GIT_INDEX_FILE=idx.name)
    try:
        subprocess.run(["git", "read-tree", "--empty"], env=env, check=True, capture_output=True)
        blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], input=json.dumps(claim), text=True,
                              capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},claim.json"], env=env, check=True, capture_output=True)
        tree = subprocess.run(["git", "write-tree"], env=env, capture_output=True, text=True, check=True).stdout.strip()
    finally:
        os.unlink(idx.name)
    return subprocess.run(["git", "commit-tree", tree, "-m", msg], capture_output=True, text=True, check=True).stdout.strip()


def cmd_handover(args) -> int:
    """协调器交接：旧 OID 作预期，原子改派给新 agent；旧认领者此后的提交会被门禁拒绝。"""
    ref = claim_ref(args.issue)
    remote = getattr(args, "remote", "origin") or "origin"
    r = subprocess.run(["git", "ls-remote", "--exit-code", "--refs", remote, ref], capture_output=True, text=True)
    if r.returncode != 0:
        print(json.dumps({"ok": False, "reason": f"无认领可交接（{remote}）"}, ensure_ascii=False)); return 2
    current = r.stdout.split()[0]
    if current != args.expect_old:
        print(json.dumps({"ok": False, "reason": "旧 OID 不匹配，拒绝交接", "current": current, "expect": args.expect_old}, ensure_ascii=False)); return 2
    subprocess.run(["git", "fetch", "--quiet", remote, f"{ref}:{ref}"], capture_output=True)
    try:
        claim = json.loads(out("show", f"{ref}:claim.json"))
    except Exception:
        claim = {"issue": args.issue}
    claim.update({"agent": args.new_agent, "owner": args.new_owner or claim.get("owner"), "run_id": uuid.uuid4().hex[:12],
                  "handover_from": args.expect_old, "created_at": int(time.time()),
                  "expires_at": int(time.time()) + args.ttl})
    commit = _make_claim_commit(claim, f"handover issue {args.issue} -> {args.new_agent}")
    push = subprocess.run(["git", "push", f"--force-with-lease={ref}:{args.expect_old}", remote, f"{commit}:{ref}"], capture_output=True, text=True)
    if push.returncode != 0:
        print(json.dumps({"ok": False, "reason": "交接推送失败", "stderr": push.stderr[-200:]}, ensure_ascii=False)); return 2
    print(json.dumps({"ok": True, "issue": args.issue, "old_oid": args.expect_old, "new_oid": commit, "new_agent": args.new_agent}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args) -> int:
    ref = claim_ref(args.issue)
    r = subprocess.run(["git", "ls-remote", "--exit-code", "--refs", "origin", ref], capture_output=True, text=True)
    if r.returncode != 0:
        print(json.dumps({"ok": False, "reason": "无认领", "ref": ref}, ensure_ascii=False))
        return 2
    oid = r.stdout.split()[0]
    claim = {}
    # 认领提交在 origin 上，先把对象取回本地再读 claim.json
    subprocess.run(["git", "fetch", "--quiet", "origin", f"{ref}:{ref}"], capture_output=True, text=True)
    for rev in (oid, ref):
        try:
            claim = json.loads(out("show", f"{rev}:claim.json"))
            break
        except (subprocess.CalledProcessError, ValueError):
            continue
    expired = claim.get("expires_at", 0) < int(time.time())
    print(json.dumps({"ok": not expired, "ref": ref, "claim_oid": oid, "expired": expired, "claim": claim}, ensure_ascii=False, indent=2))
    return 0 if not expired else 4


def cmd_release(args) -> int:
    ref = claim_ref(args.issue)
    r = subprocess.run(["git", "push", "origin", f":{ref}"], capture_output=True, text=True)
    ok = r.returncode == 0
    print(json.dumps({"ok": ok, "ref": ref, "stderr": "" if ok else r.stderr[-200:]}, ensure_ascii=False))
    return 0 if ok else 2


def cmd_gate(args) -> int:
    """三条本机自检：分支唯一 worktree / 工作树干净 / 认领 OID 一致（+ 可选 PR 检查）。"""
    checks: List[Dict[str, Any]] = []
    br = args.branch
    cur = out("branch", "--show-current")
    checks.append({"check": "on-branch", "ok": cur == br, "actual": cur, "expected": br})
    wt = out("worktree", "list", "--porcelain")
    n = wt.count(f"branch refs/heads/{br}")
    checks.append({"check": "single-worktree", "ok": n == 1, "actual": n, "expected": 1})
    dirty = out("status", "--porcelain")
    checks.append({"check": "clean-tree", "ok": dirty == "", "actual": dirty[:200], "expected": ""})
    if args.issue and args.claim_oid:
        r = subprocess.run(["git", "ls-remote", "--exit-code", "--refs", "origin", claim_ref(args.issue)], capture_output=True, text=True)
        got = r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""
        checks.append({"check": "claim-oid", "ok": got == args.claim_oid, "actual": got, "expected": args.claim_oid})
    ok = all(c["ok"] for c in checks)
    print(json.dumps({"ok": ok, "branch": br, "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="多 agent 并行 Git 认领协议")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("claim")
    p.add_argument("--repo", default=None, help="git working tree to operate in (default: cwd)")
    p.add_argument("--issue", required=True); p.add_argument("--batch", required=True); p.add_argument("--task", required=True)
    p.add_argument("--agent", required=True); p.add_argument("--owner", default=os.environ.get("USER", "agent"))
    p.add_argument("--base-sha", default=""); p.add_argument("--run-id", default="")
    p.add_argument("--paths", action="append", default=[]); p.add_argument("--depends-on", action="append", default=[])
    p.add_argument("--ttl", type=int, default=6 * 3600)
    p.set_defaults(fn=cmd_claim)

    p = sub.add_parser("handover")
    p.add_argument("--repo", default=None)
    p.add_argument("--issue", required=True); p.add_argument("--expect-old", required=True)
    p.add_argument("--new-agent", required=True); p.add_argument("--new-owner", default="")
    p.add_argument("--ttl", type=int, default=6 * 3600); p.add_argument("--remote", default="origin")
    p.set_defaults(fn=cmd_handover)

    p = sub.add_parser("verify")
    p.add_argument("--repo", default=None); p.add_argument("--issue", required=True); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("release")
    p.add_argument("--repo", default=None); p.add_argument("--issue", required=True); p.set_defaults(fn=cmd_release)

    p = sub.add_parser("gate")
    p.add_argument("--repo", default=None)
    p.add_argument("--branch", required=True); p.add_argument("--issue", default=""); p.add_argument("--claim-oid", default="")
    p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("branch")
    p.add_argument("--batch", required=True); p.add_argument("--task", required=True); p.add_argument("--agent", required=True)
    p.set_defaults(fn=lambda a: (print(branch_name(a.batch, a.task, a.agent)) or 0))

    args = ap.parse_args(argv)
    if getattr(args, "repo", None):
        os.chdir(args.repo)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
