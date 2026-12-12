"""P1 回滚演练：真实协议链路（claim → verify → publish → rollback），不改写 main 历史。

走与 examples/local-bare-demo.sh 相同的最小链路：
  claim.py claim → 候选分支 → verify_publish.py verify（产出 attestation）
  → publish --apply --confirm <sha> → rollback --apply --confirm <sha>

断言三件事：
1. 没有正确 --confirm 时 publish 必须拒绝，main 不动。
2. 带精确 SHA 时 publish 成功，main 前进到候选。
3. rollback 必须是**新提交**（父为原候选），内容回到 base —— force-push 共享历史即失败。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAIM = ROOT / "scripts" / "claim.py"
VERIFY = ROOT / "scripts" / "verify_publish.py"
PY = sys.executable


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def git(cwd, *args):
    r = run(["git", *args], cwd)
    if r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {r.stderr}")
    return r.stdout.strip()


class TestPublishRollback(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.origin = self.root / "origin.git"
        git(self.root, "init", "--bare", "-q", "-b", "main", str(self.origin))

        self.work = self.root / "a"
        git(self.root, "clone", "-q", str(self.origin), str(self.work))
        git(self.work, "config", "user.name", "agent-a")
        git(self.work, "config", "user.email", "a@example.com")

        (self.work / "docs").mkdir()
        (self.work / "docs" / "note.md").write_text("v1\n", encoding="utf-8")
        (self.work / "tests").mkdir()
        (self.work / "tests" / "test_ok.py").write_text(
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "base")
        git(self.work, "push", "-q", "-u", "origin", "main")
        self.base = git(self.work, "rev-parse", "HEAD")

        r = run([PY, str(CLAIM), "claim", "--repo", str(self.work), "--issue", "7",
                 "--batch", "rb", "--task", "T1", "--agent", "a", "--base-sha", self.base], self.work)
        self.assertEqual(r.returncode, 0, f"claim 失败: {r.stderr or r.stdout}")

        self.branch = "agent/rb/T1-a"
        git(self.work, "checkout", "-q", "-B", self.branch)
        (self.work / "docs" / "note.md").write_text("v2\n", encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "candidate")
        self.candidate = git(self.work, "rev-parse", "HEAD")
        git(self.work, "push", "-q", "-f", "origin", f"HEAD:refs/heads/{self.branch}")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def verify(self):
        out = self.root / "att.json"
        r = run([PY, str(VERIFY), "verify", "--repo", str(self.work), "--branch", self.branch,
                 "--issue", "7", "--main-remote", "origin", "--claim-remote", "origin",
                 "--isolate", "--out", str(out)], self.work)
        self.assertEqual(r.returncode, 0, f"verify 失败: {r.stderr or r.stdout}")
        self.assertTrue(out.is_file(), "verify 未产出 attestation")
        return out

    def test_1_publish_refused_with_wrong_confirm(self):
        att = self.verify()
        r = run([PY, str(VERIFY), "publish", "--repo", str(self.work), "--attestation", str(att),
                 "--main-remote", "origin", "--apply", "--confirm", "0" * 40], self.work)
        self.assertNotEqual(r.returncode, 0, "错误的 --confirm 必须被拒绝")
        self.assertEqual(git(self.origin, "rev-parse", "main"), self.base, "main 不得变动")

    def test_2_publish_then_rollback_is_new_commit(self):
        """rollback 的语义（与实现一致）：只生成 revert 提交，**不直接 push**，
        必须再走一次 verify/publish 才能上线。断言这一点，而不是假设它推了。"""
        att = self.verify()
        r = run([PY, str(VERIFY), "publish", "--repo", str(self.work), "--attestation", str(att),
                 "--main-remote", "origin", "--apply", "--confirm", self.candidate], self.work)
        self.assertEqual(r.returncode, 0, f"publish 失败: {r.stderr or r.stdout}")
        pushed = git(self.origin, "rev-parse", "main")
        self.assertEqual(pushed, self.candidate, "main 应前进到候选 SHA")

        r2 = run([PY, str(VERIFY), "rollback", "--repo", str(self.work), "--to", self.base,
                  "--main-remote", "origin", "--apply", "--confirm", self.base], self.work)
        self.assertEqual(r2.returncode, 0, f"rollback 失败: {r2.stderr or r2.stdout}")
        plan = json.loads(r2.stdout)
        self.assertTrue(plan.get("applied"), "rollback 应标记 applied")
        rev = plan.get("revert_commit")
        self.assertTrue(rev, "rollback 必须产出 revert 提交 SHA")

        # 1) 是**新提交**，不是把 main 退回旧 SHA
        self.assertNotEqual(rev, self.base, "回滚必须是新提交，不能重置到 base SHA")
        # 2) 父是候选 -> 历史未改写（force-push 会让这条失败）
        self.assertEqual(git(self.work, "rev-parse", f"{rev}^"), pushed,
                         "revert 提交的父必须是原候选 —— 历史未改写")
        # 3) 内容回到 base
        self.assertIn("v1", git(self.work, "show", f"{rev}:docs/note.md").strip(),
                      "revert 后内容应恢复为 base 内容")
        # 4) 关键边界：rollback 不直接推 main，必须再经过门禁
        self.assertEqual(git(self.origin, "rev-parse", "main"), pushed,
                         "rollback 不得直接推送 main；必须再走 verify/publish")
        self.assertIn("verify/publish", str(plan.get("next", "")),
                      "rollback 输出应明确要求走门禁再发布")


if __name__ == "__main__":
    unittest.main(verbosity=2)
