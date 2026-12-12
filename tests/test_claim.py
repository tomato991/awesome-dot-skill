"""认领协议：只有一人能抢到、旧认领者迟交被拒。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAIM = os.path.join(ROOT, "scripts", "claim.py")


def run(cmd, cwd, env=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **(env or {})))


def make_repos(tmp):
    origin = os.path.join(tmp, "origin.git")
    run(["git", "init", "-q", "--bare", origin], tmp)
    os.makedirs(os.path.join(tmp, "seed"))
    seed = os.path.join(tmp, "seed")
    run(["git", "init", "-q"], seed)
    run(["git", "config", "user.name", "dev"], seed)
    run(["git", "config", "user.email", "dev@example.com"], seed)
    open(os.path.join(seed, "README.md"), "w").write("seed\n")
    run(["git", "add", "-A"], seed)
    run(["git", "commit", "-qm", "init"], seed)
    run(["git", "branch", "-M", "main"], seed)
    run(["git", "remote", "add", "origin", origin], seed)
    run(["git", "push", "-q", "-u", "origin", "main"], seed)
    clones = []
    for name in ("a", "b"):
        path = os.path.join(tmp, name)
        run(["git", "clone", "-q", origin, path], tmp)
        run(["git", "config", "user.name", "dev"], path)
        run(["git", "config", "user.email", "dev@example.com"], path)
        clones.append(path)
    return origin, clones


class ClaimTest(unittest.TestCase):
    def test_only_one_claimer_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, (a, b) = make_repos(tmp)
            r1 = run([sys.executable, CLAIM, "claim", "--issue", "1", "--batch", "t", "--task", "T1", "--agent", "a"], a)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            oid = json.loads(r1.stdout)["claim_oid"]
            r2 = run([sys.executable, CLAIM, "claim", "--issue", "1", "--batch", "t", "--task", "T1", "--agent", "b"], b)
            self.assertEqual(r2.returncode, 2)
            self.assertIn("已被认领", r2.stdout)
            self.assertEqual(json.loads(r2.stdout)["claim_oid"], oid)

    def test_handover_makes_stale_claimer_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, (a, b) = make_repos(tmp)
            r1 = run([sys.executable, CLAIM, "claim", "--issue", "2", "--batch", "t", "--task", "T1", "--agent", "a"], a)
            old = json.loads(r1.stdout)["claim_oid"]
            h = run([sys.executable, CLAIM, "handover", "--issue", "2", "--expect-old", old, "--new-agent", "b"], b)
            self.assertEqual(h.returncode, 0, h.stdout + h.stderr)
            v = run([sys.executable, CLAIM, "verify", "--issue", "2"], a)
            claim = json.loads(v.stdout)["claim"]
            self.assertEqual(claim["agent"], "b")
            gate = run([sys.executable, CLAIM, "gate", "--branch", run(["git", "branch", "--show-current"], a).stdout.strip(),
                        "--issue", "2", "--claim-oid", old], a)
            self.assertNotEqual(gate.returncode, 0)


if __name__ == "__main__":
    unittest.main()
