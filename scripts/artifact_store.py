#!/usr/bin/env python3
"""this kit临时文件治理：任务工作区 + 产物账本 + 引用保护清理（默认 dry-run）。

目录规范（the reviewer 定）：
  ~/.cache/agent-workflow-kit/jobs/<batch_id>/<task_id>/downloads/
  ~/.cache/agent-workflow-kit/ledger.jsonl        ← 账本，永不清理
  ~/.cache/agent-workflow-kit/diag/<batch_id>/    ← 失败诊断，7 天
正式产物不放这里；/tmp/dot-*、~/Downloads、/root/*_probe 只盘点不删。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from typing import Any, Dict, List, Optional

ROOT = os.path.expanduser("~/.cache/agent-workflow-kit")
JOBS = os.path.join(ROOT, "jobs")
DIAG = os.path.join(ROOT, "diag")
LEDGER = os.path.join(ROOT, "ledger.jsonl")
AB = os.path.expanduser("~/miniapps/overseas-content-studio/ab-results")

TTL = {
    "job_temp": 24 * 3600,      # 终态后临时文件
    "diag": 7 * 86400,          # 失败诊断
    "ab_results": 30 * 86400,   # 已结论的 A/B 结果
}
GRACE = 24 * 3600               # 最后一条引用撤销后的「待删」宽限期
LOCK = os.path.join(ROOT, ".cleanup.lock")
NEVER_DELETE = {os.path.realpath(LEDGER)}


# ---------- 账本 ----------
def ledger_read() -> List[Dict[str, Any]]:
    if not os.path.exists(LEDGER):
        return []
    out = []
    with open(LEDGER, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue  # 坏行跳过，不影响其余
    return out


def ledger_append(rec: Dict[str, Any]) -> None:
    os.makedirs(ROOT, exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def now() -> int:
    return int(time.time())


def job_dir(batch_id: str, task_id: str) -> str:
    return os.path.join(JOBS, batch_id, task_id)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- 命令 ----------
def cmd_init(args) -> int:
    d = job_dir(args.batch, args.task)
    os.makedirs(os.path.join(d, "downloads"), exist_ok=True)
    print(json.dumps({"ok": True, "job_dir": d, "downloads": os.path.join(d, "downloads")}, ensure_ascii=False, indent=2))
    return 0


def cmd_record(args) -> int:
    if not os.path.exists(args.path):
        print(json.dumps({"ok": False, "error": "文件不存在", "path": args.path}, ensure_ascii=False))
        return 1
    raw = open(args.path, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    checks = []
    if args.expected_bytes:
        checks.append({"check": "bytes", "ok": len(raw) == args.expected_bytes, "actual": len(raw), "expected": args.expected_bytes})
    if args.expected_sha:
        checks.append({"check": "sha256", "ok": sha == args.expected_sha, "actual": sha, "expected": args.expected_sha})
    verified = all(c["ok"] for c in checks) if checks else False
    rec = {
        "artifact_id": args.artifact_id or f"{args.batch}_{args.task}_{sha[:8]}",
        "batch_id": args.batch,
        "task_id": args.task,
        "path": os.path.abspath(args.path),
        "bytes": len(raw),
        "sha256": sha,
        "library_id": args.library_id,
        "refs": args.ref or [],
        "lease": None,
        "pin": bool(args.pin),
        "status": "verified" if verified else "unverified",
        "created_at": now(),
        "expires_at": now() + TTL["job_temp"],
    }
    ledger_append(rec)
    print(json.dumps({"ok": verified, "record": rec, "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if verified else 1


def cmd_list(args) -> int:
    recs = ledger_read()
    if args.batch:
        recs = [r for r in recs if r.get("batch_id") == args.batch]
    print(json.dumps({"count": len(recs), "records": recs}, ensure_ascii=False, indent=2))
    return 0


def _referenced(rec: Dict[str, Any], all_recs: List[Dict[str, Any]]) -> bool:
    """引用保护：被别人引用 / 有租约 / 被 pin 都不可删。"""
    if rec.get("refs") or rec.get("lease") or rec.get("pin"):
        return True
    aid = rec.get("artifact_id")
    for other in all_recs:
        if other is rec:
            continue
        if aid and aid in (other.get("refs") or []):
            return True
    return False


def _load(path: str):
    recs = ledger_read()
    return recs


def _rewrite(recs) -> None:
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, LEDGER)


def _acquire_lock(timeout: int = 5):
    import fcntl
    os.makedirs(ROOT, exist_ok=True)
    fh = open(LOCK, "w")
    deadline = time.time() + timeout
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except OSError:
            if time.time() > deadline:
                fh.close()
                return None
            time.sleep(0.2)


def cmd_cleanup(args) -> int:
    """两阶段清理：先标 pending_delete（宽限 24h），到期后在锁内重查再删。"""
    t = args.now or now()
    grace = args.grace_hours * 3600 if args.grace_hours is not None else GRACE
    recs = ledger_read()
    flagged: List[Dict[str, Any]] = []
    plan: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    changed = False

    root_real = os.path.realpath(ROOT)
    for rec in recs:
        path = rec.get("path") or ""
        # 两侧都做 realpath 归一（macOS 的 /var 是 /private/var 的软链）
        if not path or not os.path.realpath(path).startswith(root_real):
            skipped.append({"path": path, "why": "不在托管根目录内，跳过"})
            continue
        if os.path.realpath(path) in NEVER_DELETE or os.path.islink(path):
            skipped.append({"path": path, "why": "账本/软链保护"})
            continue
        if rec.get("status") != "verified":
            skipped.append({"path": path, "why": "未验收副本，只报告不删"})
            continue
        if _referenced(rec, recs):
            if rec.pop("pending_delete_at", None) is not None:
                changed = True
                skipped.append({"path": path, "why": "出现新引用 → 已撤销待删"})
            else:
                skipped.append({"path": path, "why": "仍被引用/租约/pin"})
            continue
        if rec.get("expires_at", 0) > t:
            skipped.append({"path": path, "why": "未到 TTL"})
            continue
        if not rec.get("pending_delete_at"):
            rec["pending_delete_at"] = t
            changed = True
            flagged.append({"path": path, "why": f"标待删，宽限 {grace // 3600:.0f}h"})
            continue
        if t - rec["pending_delete_at"] < grace:
            remain = int((grace - (t - rec["pending_delete_at"])) // 60)
            skipped.append({"path": path, "why": f"待删宽限期剩 {remain} 分钟"})
            continue
        plan.append({"path": path, "why": "宽限期满 + 无引用"})

    if changed:
        _rewrite(recs)

    for base, ttl, label in ((DIAG, TTL["diag"], "diag"), (AB, TTL["ab_results"], "ab-results")):
        if not os.path.isdir(base):
            continue
        for entry in os.listdir(base):
            p = os.path.join(base, entry)
            try:
                age = t - os.path.getmtime(p)
            except OSError:
                continue
            if age > ttl:
                plan.append({"path": p, "why": f"{label} 超过 {ttl // 86400} 天"})

    deleted = []
    if args.apply and plan:
        lock = _acquire_lock()
        if lock is None:
            print(json.dumps({"ok": False, "error": "拿不到清理锁，放弃本次删除"}, ensure_ascii=False))
            return 2
        try:
            fresh = {r.get("path"): r for r in ledger_read()}
            for item in plan:
                p = item["path"]
                rec = fresh.get(p)
                if rec is not None:
                    if _referenced(rec, list(fresh.values())) or rec.get("status") != "verified":
                        skipped.append({"path": p, "why": "锁内重查：出现引用/未验收，跳过"})
                        continue
                if os.path.islink(p):
                    skipped.append({"path": p, "why": "锁内重查：软链，跳过"})
                    continue
                try:
                    if os.path.isdir(p) and not os.path.islink(p):
                        shutil.rmtree(p)
                    else:
                        os.remove(p)
                    deleted.append(p)
                except OSError as exc:
                    skipped.append({"path": p, "why": f"删除失败: {exc}"})
        finally:
            lock.close()

    print(json.dumps({
        "dry_run": not args.apply,
        "flagged_pending": len(flagged),
        "ready_to_delete": len(plan),
        "deleted": len(deleted),
        "grace_hours": grace / 3600,
        "plan": plan,
        "flagged": flagged,
        "skipped": skipped[:30],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_inventory(args) -> int:
    """只盘点，不删除（正式纳管前的旧路径）。"""
    targets = [
        ("/tmp", lambda n: n.startswith("dot-") or n == "attach-test"),
        (os.path.expanduser("~/Downloads"), lambda n: n.startswith("probe") or "_probe" in n),
    ]
    out = []
    for base, pred in targets:
        if not os.path.isdir(base):
            continue
        for entry in sorted(os.listdir(base)):
            if not pred(entry):
                continue
            p = os.path.join(base, entry)
            try:
                st = os.lstat(p)
                size = st.st_size if os.path.isfile(p) else 0
            except OSError:
                continue
            out.append({"path": p, "bytes": size, "mtime": int(st.st_mtime), "kind": "file" if os.path.isfile(p) else "dir"})
    print(json.dumps({"mode": "inventory-only", "count": len(out), "items": out}, ensure_ascii=False, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="this kit临时文件治理")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init"); p.add_argument("--batch", required=True); p.add_argument("--task", required=True)
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("record")
    p.add_argument("--batch", required=True); p.add_argument("--task", required=True); p.add_argument("--path", required=True)
    p.add_argument("--expected-bytes", type=int, default=0); p.add_argument("--expected-sha", default="")
    p.add_argument("--library-id", default=""); p.add_argument("--artifact-id", default="")
    p.add_argument("--ref", action="append", default=[]); p.add_argument("--pin", action="store_true")
    p.set_defaults(fn=cmd_record)

    p = sub.add_parser("list"); p.add_argument("--batch", default=""); p.set_defaults(fn=cmd_list)

    p = sub.add_parser("cleanup")
    p.add_argument("--apply", action="store_true", help="真正删除；默认 dry-run")
    p.add_argument("--grace-hours", type=float, default=None, help="待删宽限期，默认 24")
    p.add_argument("--now", type=int, default=0, help="覆盖当前时间戳（测试用）")
    p.set_defaults(fn=cmd_cleanup)

    p = sub.add_parser("inventory"); p.set_defaults(fn=cmd_inventory)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
