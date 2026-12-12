"""清理：过期+无引用才删；pin / 引用 / 未验收一律保留。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "scripts", "artifact_store.py")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.env = dict(os.environ, HOME=self.home)
        os.makedirs(os.path.join(self.home, ".cache", "agent-workflow-kit"), exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_store(self, *args):
        return subprocess.run([sys.executable, STORE, *args], capture_output=True, text=True, env=self.env)

    def _make(self, task, pin=False):
        d = json.loads(self.run_store("init", "--batch", "b1", "--task", task).stdout)["downloads"]
        p = os.path.join(d, f"{task}.txt")
        open(p, "w").write(task)
        sha = subprocess.run(["shasum", "-a", "256", p], capture_output=True, text=True).stdout.split()[0]
        r = self.run_store("record", "--batch", "b1", "--task", task, "--path", p,
                           "--expected-bytes", str(len(task)), "--expected-sha", sha, *(["--pin"] if pin else []))
        self.assertEqual(r.returncode, 0, r.stdout)
        return p

    def _expire(self):
        ledger = os.path.join(self.home, ".cache", "agent-workflow-kit", "ledger.jsonl")
        recs = [json.loads(l) for l in open(ledger, encoding="utf-8") if l.strip()]
        for r in recs:
            r["expires_at"] = 0
            r["refs"] = []
            r.pop("pending_delete_at", None)
        open(ledger, "w", encoding="utf-8").write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs))

    def test_pinned_survives_and_unreferenced_is_removed(self):
        keep = self._make("pinned", pin=True)
        drop = self._make("free")
        self._expire()
        self.run_store("cleanup", "--grace-hours", "0")
        out = json.loads(self.run_store("cleanup", "--grace-hours", "0", "--apply").stdout)
        self.assertEqual(out["deleted"], 1, out)
        self.assertTrue(os.path.exists(keep))
        self.assertFalse(os.path.exists(drop))


if __name__ == "__main__":
    unittest.main()
