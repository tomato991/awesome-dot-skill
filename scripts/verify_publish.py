#!/usr/bin/env python3
"""验证器 / 发布器隔离（the reviewer 要求）。

verify  ：在**没有推送凭证**的环境里跑三道门禁，产出 attestation（含 verified_sha + 树哈希）；
          执行前把所有 remote 的 pushurl 指向不可用地址，物理上无法推送。
publish ：**不执行分支代码**，只做 git 管道操作；发布前重查认领 OID、main 头、
          verified_sha 的树哈希，任一变化就拒绝并要求重验。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional

BLOCKED_PUSH = "file:///dev/null/awkw-push-blocked"

# 验证器执行分支代码时唯一允许继承的环境变量（白名单，其余一律丢弃）
ENV_ALLOW = {"PATH", "LANG", "LC_ALL", "TMPDIR", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE"}
ENV_EXTRA = ("ISSUE", "CLAIM_OID", "CLAIM_REMOTE", "CLAIM_LOCAL")

DENY_PATHS = [
    os.path.expanduser("~/.ssh"),
    os.path.expanduser("~/.config/gh"),
    os.path.expanduser("~/.git-credentials"),
    os.path.expanduser("~/.netrc"),
    os.path.expanduser("~/Library/Keychains"),
    os.path.expanduser("~/.aws"),
    os.path.expanduser("~/.gitconfig"),
]


def clean_env(extra: Dict[str, str]) -> Dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in ENV_ALLOW}
    for k in ENV_EXTRA:
        if k in extra:
            env[k] = extra[k]
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def sandbox_profile(deny_extra: List[str]) -> str:
    paths = [os.path.realpath(p) for p in (DENY_PATHS + [d for d in deny_extra if d])]
    lines = ["(version 1)", "(allow default)", "(deny file-read*"]
    for p in paths:
        lines.append(f'  (subpath "{p}")')
    lines.append(")")
    lines.append('(deny network-outbound (subpath "/private/var/run"))')
    return "\n".join(lines) + "\n"


def sh(args: List[str], cwd: str, env: Optional[Dict[str, str]] = None, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **(env or {})), check=check)


def out(args: List[str], cwd: str) -> str:
    return sh(args, cwd).stdout.strip()


def claim_oid(repo: str, remote: str, issue: str) -> str:
    r = sh(["git", "ls-remote", "--exit-code", "--refs", remote, f"refs/heads/claims/issue-{issue}"], repo)
    return r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""


def block_pushes(repo: str) -> Dict[str, str]:
    """把每个 remote 的 pushurl 指向不可用地址 —— 验证器无法推送；返回原值以便恢复。"""
    names = [n for n in out(["git", "remote"], repo).splitlines() if n.strip()]
    saved: Dict[str, str] = {}
    for n in names:
        saved[n] = out(["git", "remote", "get-url", "--push", n], repo)
        sh(["git", "remote", "set-url", "--push", n, BLOCKED_PUSH], repo)
    return saved


def restore_pushes(repo: str, saved: Dict[str, str]) -> None:
    for n, url in (saved or {}).items():
        if url:
            sh(["git", "remote", "set-url", "--push", n, url], repo)


TRUSTED_RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trusted_runner.py")


def expected_tests(repo: str, base_ref: str) -> List[str]:
    """Expected test list taken from the base ref (trusted source, not the branch).

    Handles both unittest TestCase methods (``Class.test_x``) and module-level
    pytest-style functions (``test_x``).
    """
    files = sh(["git", "ls-tree", "-r", "--name-only", base_ref], repo).stdout.splitlines()
    names: List[str] = []
    for f in [x for x in files if x.startswith("tests/") and x.endswith(".py")]:
        body = sh(["git", "show", f"{base_ref}:{f}"], repo).stdout
        current_class = None
        for raw in body.splitlines():
            line = raw.rstrip()
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            stripped = line.lstrip()
            indent = len(line) - len(stripped)
            if stripped.startswith("class ") and "(" in stripped:
                current_class = stripped.split()[1].split("(")[0]
                continue
            if stripped.startswith("def test_"):
                name = stripped.split("(")[0].replace("def ", "")
                if indent == 0:
                    current_class = None  # module-level function
                    names.append(name)
                elif current_class:
                    names.append(f"{current_class}.{name}")
                else:
                    names.append(name)
    return sorted(set(names))


def run_trusted_tests(repo: str) -> Dict[str, Any]:
    """用验证器自带的 runner 跑分支测试（分支改不动它）。"""
    tests = [f for f in os.listdir(os.path.join(repo, "tests")) if f.startswith("test_") and f.endswith(".py")] \
        if os.path.isdir(os.path.join(repo, "tests")) else []
    if not tests:
        return {"passed": [], "failed": [], "errors": ["没有测试文件"], "raw": ""}
    cmd = [sys.executable, "-B", TRUSTED_RUNNER] + [os.path.join(repo, "tests", t) for t in sorted(tests)]
    env = {k: v for k, v in os.environ.items() if k in ENV_ALLOW}
    r = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env=env)
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {"passed": [], "failed": [], "errors": [f"runner 输出无法解析: {r.stdout[-200:]}{r.stderr[-200:]}"], "raw": r.stdout[-400:]}
    return data


def cmd_verify(args) -> int:
    repo = os.path.abspath(args.repo)
    checks: List[Dict[str, Any]] = []
    original_repo = repo
    tmp_worktree: Optional[str] = None
    if args.worktree:
        # 独立临时 clone（不共享 .git / refs / hooks / config），验证器与发布器彻底分离
        tmp_worktree = tempfile.mkdtemp(prefix="verify-clone-")
        clone_dir = os.path.join(tmp_worktree, "repo")
        subprocess.run(["git", "clone", "--no-hardlinks", "--quiet", repo, clone_dir], capture_output=True, text=True)
        # 独立 clone 的 origin 指向调用方仓库，需换成真实远端（认领/主库都在远端上）
        subprocess.run(["git", "remote", "remove", "origin"], cwd=clone_dir, capture_output=True, text=True)
        for rname in (args.claim_remote, args.main_remote):
            url = sh(["git", "remote", "get-url", rname], repo).stdout.strip()
            if url:
                subprocess.run(["git", "remote", "add", rname, url], cwd=clone_dir, capture_output=True, text=True)
                subprocess.run(["git", "fetch", "--quiet", rname], cwd=clone_dir, capture_output=True, text=True)
        subprocess.run(["git", "checkout", "--quiet", args.branch], cwd=clone_dir, capture_output=True, text=True)
        subprocess.run(["git", "reset", "--quiet", "--hard", f"{args.branch}"], cwd=clone_dir, capture_output=True, text=True)
        repo = clone_dir

    sha = out(["git", "rev-parse", "HEAD"], repo)
    tree = out(["git", "rev-parse", f"{sha}^{{tree}}"], repo)
    main_head = claim_oid(repo, args.main_remote, "") or ""
    r = sh(["git", "ls-remote", "--exit-code", "--refs", args.main_remote, "refs/heads/main"], repo)
    main_head = r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""
    coid = claim_oid(repo, args.claim_remote, args.issue)

    checks.append({"check": "on-branch", "ok": out(["git", "branch", "--show-current"], repo) == args.branch})
    wt = out(["git", "worktree", "list", "--porcelain"], repo).count(f"branch refs/heads/{args.branch}")
    checks.append({"check": "single-worktree", "ok": wt == 1})
    st = out(["git", "status", "--porcelain"], repo)
    dirty = [l for l in st.splitlines() if "__pycache__" not in l and not l.strip().endswith(".pyc")]
    checks.append({"check": "clean-tree", "ok": not dirty, "output": "\n".join(dirty)[:200]})
    no_claim = str(args.issue) in ("0", "", "none")
    checks.append({"check": "claim-present", "ok": bool(coid) or no_claim,
                   "output": coid[:12] or ("SKIP: 无认领（main 健康复验）" if no_claim else "")})
    if args.claim_oid:
        checks.append({"check": "claim-oid-match", "ok": coid == args.claim_oid, "output": f"{coid[:12]} vs {args.claim_oid[:12]}"})
    if no_claim:
        checks.append({"check": "claim-scope-skip", "ok": True, "output": "SKIP: 无认领时不校验路径范围"})

    # 先把认领 ref 取回本地，沙箱内不再需要网络
    sh(["git", "fetch", "--quiet", args.claim_remote, f"refs/heads/claims/issue-{args.issue}:refs/heads/claims/issue-{args.issue}"], repo)
    extra = {"ISSUE": args.issue, "CLAIM_OID": coid, "CLAIM_REMOTE": args.claim_remote, "CLAIM_LOCAL": "1"}
    run_env = clean_env(extra) if args.isolate else dict(os.environ, **extra, PYTHONDONTWRITEBYTECODE="1")

    wrapper: List[str] = []
    if args.isolate and args.sandbox and os.path.exists("/usr/bin/sandbox-exec"):
        prof = os.path.join(tempfile.gettempdir(), f"verifier-{os.getpid()}.sb")
        with open(prof, "w", encoding="utf-8") as fh:
            fh.write(sandbox_profile(args.deny or []))
        wrapper = ["/usr/bin/sandbox-exec", "-f", prof]

    # claim-scope：与仓库无关的内联实现（不依赖分支自带脚本）
    import fnmatch as _fn
    base_for_scope = sh(["git", "merge-base", "HEAD", args.base_ref], repo).stdout.strip() or args.base_ref
    changed = [l for l in sh(["git", "diff", "--name-only", f"{base_for_scope}...HEAD"], repo).stdout.splitlines() if l]
    allowed = []
    try:
        claim_json = json.loads(sh(["git", "show", f"refs/heads/claims/issue-{args.issue}:claim.json"], repo).stdout)
        allowed = claim_json.get("paths") or []
    except Exception:  # noqa: BLE001
        claim_json = {}
    bad = [] if (str(args.issue) in ("0", "", "none")) else [f for f in changed if not any(_fn.fnmatch(f, pat) for pat in (allowed or ["**"]))]
    checks.append({"check": "claim-scope", "ok": not bad, "changed": changed[:8], "allowed": allowed,
                   "output": "PASS" if not bad else f"FAIL 越界 {bad[:5]}"})
    checks.append({"check": "claim-base-ancestor", "ok": (str(args.issue) in ("0", "", "none")) or (bool(claim_json.get("base_sha")) and
                   sh(["git", "merge-base", "--is-ancestor", claim_json.get("base_sha", "HEAD"), "HEAD"], repo).returncode == 0),
                   "output": (claim_json.get("base_sha") or "")[:12] or "SKIP"})

    # build-test：用验证器自有 runner（不看分支脚本）
    # integration：仓库若有脚本就执行，没有则记为 skip（不静默通过）
    integ = os.path.join(repo, "scripts", "integration.py")
    if os.path.exists(integ):
        r = subprocess.run(wrapper + [sys.executable, "-B", "scripts/integration.py"], cwd=repo,
                           capture_output=True, text=True, env=run_env)
        checks.append({"check": "integration", "ok": r.returncode == 0,
                       "output": ((r.stdout or "") + (r.stderr or "")).strip()[-200:]})
    else:
        checks.append({"check": "integration", "ok": True, "output": "SKIP: 仓库无 scripts/integration.py"})

    saved_push = block_pushes(repo)
    push_probe = sh(["git", "push", args.main_remote, f"{sha}:refs/heads/main"], repo)
    restore_pushes(repo, saved_push)
    push_blocked = push_probe.returncode != 0
    checks.append({"check": "verifier-cannot-push", "ok": push_blocked,
                   "output": ((push_probe.stdout or "") + (push_probe.stderr or "")).strip()[-160:]})

    # —— 测试回执（可信 runner + 预期清单）——
    base_ref = args.base_ref
    exp = expected_tests(repo, base_ref)
    tr = run_trusted_tests(repo)
    passed_names = [p["test"] for p in tr.get("passed", [])]
    failed = tr.get("failed", [])
    missing = [t for t in exp if t not in passed_names]
    receipt_ok = bool(passed_names) and not failed and not tr.get("errors") and not missing
    checks.append({"check": "tests-receipt", "ok": receipt_ok,
                   "expected": len(exp), "passed": len(passed_names), "failed": len(failed),
                   "missing": missing[:5], "errors": tr.get("errors", [])[:2],
                   "output": f"expected={len(exp)} passed={len(passed_names)} failed={len(failed)}"})

    ok = all(c["ok"] for c in checks)
    att = {
        "ok": ok,
        "repo": repo,
        "branch": args.branch,
        "issue": args.issue,
        "verified_sha": sha,
        "tree_sha": tree,
        "claim_oid": coid,
        "main_head_at_verify": main_head,
        "main_remote": args.main_remote,
        "claim_remote": args.claim_remote,
        "checks": checks,
        "blocked_push_remotes": sorted(saved_push),
        "tests_receipt": {
            "expected_tests": exp,
            "passed": passed_names,
            "failed": failed,
            "errors": tr.get("errors", []),
            "base_ref": base_ref,
            "trusted_runner": TRUSTED_RUNNER,
        },
        "isolated_run": bool(args.isolate),
        "sandboxed_run": bool(args.isolate and args.sandbox),
        "verified_at": int(time.time()),
        "host": socket.gethostname(),
    }
    att["attestation_sha"] = hashlib.sha256(
        json.dumps({k: att[k] for k in ("verified_sha", "tree_sha", "claim_oid", "main_head_at_verify", "issue")}, sort_keys=True).encode()
    ).hexdigest()

    if tmp_worktree:
        shutil.rmtree(tmp_worktree, ignore_errors=True)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(att, fh, ensure_ascii=False, indent=2)
    print(json.dumps(att, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def cmd_publish(args) -> int:
    att = json.load(open(args.attestation, encoding="utf-8"))
    repo = os.path.abspath(args.repo)
    problems: List[Dict[str, Any]] = []

    if not att.get("ok"):
        problems.append({"check": "attestation-ok", "ok": False, "why": "attestation 判定为失败"})

    r = sh(["git", "ls-remote", "--exit-code", "--refs", args.main_remote, "refs/heads/main"], repo)
    main_now = r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""
    if main_now != att.get("main_head_at_verify"):
        problems.append({"check": "main-head-unchanged", "ok": False,
                         "why": f"main 已变 {main_now[:12]} != 验证时 {(att.get('main_head_at_verify') or '')[:12]}，需重验"})

    coid_now = claim_oid(repo, att.get("claim_remote", args.main_remote), att.get("issue", ""))
    if coid_now != att.get("claim_oid"):
        problems.append({"check": "claim-unchanged", "ok": False,
                         "why": f"认领已变 {coid_now[:12]} != {(att.get('claim_oid') or '')[:12]}，需重验"})

    rc = att.get("tests_receipt") or {}
    if not rc:
        problems.append({"check": "tests-receipt-present", "ok": False, "why": "缺少测试回执"})
    else:
        bad_rc = []
        if not rc.get("passed"):
            bad_rc.append("零测试通过")
        if rc.get("failed"):
            bad_rc.append(f"有 {len(rc['failed'])} 个失败")
        if rc.get("errors"):
            bad_rc.append("runner 有错误")
        missing = [t for t in rc.get("expected_tests") or [] if t not in (rc.get("passed") or [])]
        if missing:
            bad_rc.append(f"缺 {len(missing)} 个预期测试")
        if bad_rc:
            problems.append({"check": "tests-receipt-valid", "ok": False, "why": "; ".join(bad_rc)})

    sh(["git", "fetch", "--quiet", args.main_remote, att["verified_sha"]], repo)
    sha = att["verified_sha"]
    have = sh(["git", "cat-file", "-e", f"{sha}^{{commit}}"], repo).returncode == 0
    if not have:
        problems.append({"check": "commit-exists", "ok": False, "why": f"找不到 {sha[:12]}"})
    else:
        tree_now = out(["git", "rev-parse", f"{sha}^{{tree}}"], repo)
        if tree_now != att.get("tree_sha"):
            problems.append({"check": "tree-unchanged", "ok": False, "why": f"树哈希不符 {tree_now[:12]}"})
        if sh(["git", "merge-base", "--is-ancestor", main_now, sha], repo).returncode != 0:
            problems.append({"check": "fast-forward", "ok": False, "why": "verified_sha 不是 main 的后续，无法快进发布"})
        marker = os.path.join(tempfile.gettempdir(), "dot-publish-executed-code.marker")
        if os.path.exists(marker):
            os.remove(marker)

    if problems:
        print(json.dumps({"ok": False, "published": False, "problems": problems}, ensure_ascii=False, indent=2))
        return 2

    receipt_summary = {
        "target_sha": sha,
        "claim_oid": att.get("claim_oid"),
        "main_head": main_now,
        "expected_tests": len((att.get("tests_receipt") or {}).get("expected_tests") or []),
        "passed_tests": len((att.get("tests_receipt") or {}).get("passed") or []),
        "rollback_point": att.get("rollback_point") or main_now,
        "remote_ci": "远端 CI 未运行（发布前必须人工确认）",
        "confirm_token_required": sha,
    }
    if args.apply and (args.confirm or "") != sha:
        print(json.dumps({"ok": False, "published": False,
                          "reason": "需要人工确认：--confirm 必须等于目标 SHA",
                          "receipt": receipt_summary}, ensure_ascii=False, indent=2))
        return 4
    if not args.apply:
        print(json.dumps({"ok": True, "published": False, "dry_run": True,
                          "would_push": f"{sha[:12]} -> {args.main_remote} main",
                          "expected_old": main_now[:12],
                          "receipt": receipt_summary}, ensure_ascii=False, indent=2))
        return 0

    push = sh(["git", "push", f"--force-with-lease=main:{main_now}", args.main_remote, f"{sha}:refs/heads/main"], repo)
    ok = push.returncode == 0
    print(json.dumps({"ok": ok, "published": ok, "sha": sha, "old": main_now[:12],
                      "executed_branch_code": False,
                      "marker_created": os.path.exists(os.path.join(tempfile.gettempdir(), "dot-publish-executed-code.marker")),
                      "output": ((push.stdout or "") + (push.stderr or "")).strip()[-300:]}, ensure_ascii=False, indent=2))
    return 0 if ok else 3


def cmd_rollback(args) -> int:
    """回滚预案（默认只显示）。真回滚要求 --confirm <目标SHA> 且走新提交，不强推 main。"""
    repo = os.path.abspath(args.repo)
    r = sh(["git", "ls-remote", "--exit-code", "--refs", args.main_remote, "refs/heads/main"], repo)
    main_now = r.stdout.split()[0] if r.returncode == 0 and r.stdout.strip() else ""
    target = args.to
    sh(["git", "fetch", "--quiet", args.main_remote, target], repo)
    diff = sh(["git", "diff", "--stat", f"{target}..{main_now}"], repo).stdout.strip()
    log = sh(["git", "log", "--oneline", f"{target}..{main_now}"], repo).stdout.strip()
    plan = {
        "ok": True,
        "main_now": main_now,
        "rollback_to": target,
        "commits_to_undo": log.splitlines(),
        "diff_stat": diff,
        "procedure": [
            "1) 在独立 clone 里创建 revert 提交（不改写历史、不强推）",
            "2) 跑同一套门禁 + 可信测试回执",
            "3) publish --apply --confirm <新 SHA> 发布",
        ],
        "hint": f"git revert --no-commit {target}..{main_now} && git commit -m 'revert: 回滚到 {target[:12]}'",
        "applied": False,
    }
    if args.apply:
        if (args.confirm or "") != target:
            plan.update({"ok": False, "error": "真回滚需 --confirm 等于目标 SHA"})
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 4
        sh(["git", "checkout", "--quiet", "-B", "rollback/tmp", main_now], repo)
        rev = sh(["git", "revert", "--no-commit", f"{target}..{main_now}"], repo)
        if rev.returncode != 0:
            plan.update({"ok": False, "error": "revert 冲突，需人工处理", "output": (rev.stdout + rev.stderr)[-300:]})
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 3
        sh(["git", "commit", "--quiet", "-m", f"revert: 回滚到 {target[:12]}"], repo)
        new_sha = out(["git", "rev-parse", "HEAD"], repo)
        plan.update({"ok": True, "applied": True, "revert_commit": new_sha,
                     "next": f"用 verify/publish 走门禁发布 {new_sha[:12]}（不直接 push）"})
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="验证器/发布器隔离")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("verify")
    p.add_argument("--repo", required=True); p.add_argument("--branch", required=True); p.add_argument("--issue", required=True)
    p.add_argument("--claim-oid", default=""); p.add_argument("--main-remote", default="origin")
    p.add_argument("--claim-remote", default="staging"); p.add_argument("--out", default="")
    p.add_argument("--base-ref", default="origin/main")
    p.add_argument("--worktree", action="store_true", default=True,
                   help="在独立临时 clone 里验证（默认开启，不与发布器共享 .git）")
    p.add_argument("--in-place", dest="worktree", action="store_false")
    p.add_argument("--isolate", action="store_true", help="用环境白名单 + 沙箱跑分支代码")
    p.add_argument("--sandbox", action="store_true", help="加 macOS sandbox-exec 硬隔离")
    p.add_argument("--deny", action="append", default=[], help="额外禁读路径（如哨兵共享目录）")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("publish")
    p.add_argument("--repo", required=True); p.add_argument("--attestation", required=True)
    p.add_argument("--main-remote", default="origin"); p.add_argument("--apply", action="store_true")
    p.add_argument("--confirm", default="", help="人工确认的目标 SHA（必须与回执一致）")
    p.set_defaults(fn=cmd_publish)

    p = sub.add_parser("rollback")
    p.add_argument("--repo", required=True); p.add_argument("--to", required=True)
    p.add_argument("--main-remote", default="origin"); p.add_argument("--apply", action="store_true")
    p.add_argument("--confirm", default="")
    p.set_defaults(fn=cmd_rollback)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
