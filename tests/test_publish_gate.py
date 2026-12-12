"""发布闸：零测试、假绿、无人工确认、main 变动都必须被拒。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VP = os.path.join(ROOT, "scripts", "verify_publish.py")


def sh(cmd, cwd, env=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **(env or {})))


def make_repo(tmp, tests_body):
    origin = os.path.join(tmp, "o.git")
    sh(["git", "init", "-q", "--bare", origin], tmp)
    repo = os.path.join(tmp, "r")
    sh(["git", "clone", "-q", origin, repo], tmp)
    sh(["git", "config", "user.name", "dev"], repo)
    sh(["git", "config", "user.email", "dev@example.com"], repo)
    os.makedirs(os.path.join(repo, "tests"), exist_ok=True)
    open(os.path.join(repo, "tests", "test_a.py"), "w").write(tests_body)
    open(os.path.join(repo, "README.md"), "w").write("r\n")
    sh(["git", "add", "-A"], repo)
    sh(["git", "commit", "-qm", "init"], repo)
    sh(["git", "branch", "-M", "main"], repo)
    sh(["git", "push", "-q", "-u", "origin", "main"], repo)
    return origin, repo


class PublishGateTest(unittest.TestCase):
    def test_zero_tests_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, repo = make_repo(tmp, "def test_ok():\n    assert True\n")
            sh(["git", "checkout", "-q", "-B", "agent/x"], repo)
            os.remove(os.path.join(repo, "tests", "test_a.py"))
            open(os.path.join(repo, "tests", ".keep"), "w").write("")
            sh(["git", "add", "-A"], repo)
            sh(["git", "commit", "-qm", "drop tests"], repo)
            att = os.path.join(tmp, "att.json")
            v = sh([sys.executable, VP, "verify", "--repo", repo, "--branch", "agent/x", "--issue", "0",
                    "--main-remote", "origin", "--claim-remote", "origin", "--isolate", "--out", att], repo)
            data = json.loads(v.stdout[v.stdout.find("{"):])
            self.assertFalse(data["ok"])
            pub = sh([sys.executable, VP, "publish", "--repo", repo, "--attestation", att,
                      "--main-remote", "origin", "--apply", "--confirm", data["verified_sha"]], repo)
            out = json.loads(pub.stdout[pub.stdout.find("{"):])
            self.assertFalse(out["published"])

    def test_fake_green_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, repo = make_repo(tmp, "def test_ok():\n    assert True\n")
            sh(["git", "checkout", "-q", "-B", "agent/y"], repo)
            open(os.path.join(repo, "tests", "test_bad.py"), "w").write("def test_bad():\n    assert 1 == 2\n")
            os.makedirs(os.path.join(repo, "scripts"), exist_ok=True)
            open(os.path.join(repo, "scripts", "gate.sh"), "w").write("#!/bin/bash\nexit 0\n")
            sh(["git", "add", "-A"], repo)
            sh(["git", "commit", "-qm", "fake green"], repo)
            att = os.path.join(tmp, "att2.json")
            v = sh([sys.executable, VP, "verify", "--repo", repo, "--branch", "agent/y", "--issue", "0",
                    "--main-remote", "origin", "--claim-remote", "origin", "--isolate", "--out", att], repo)
            data = json.loads(v.stdout[v.stdout.find("{"):])
            self.assertFalse(data["ok"])
            self.assertTrue(data["tests_receipt"]["failed"])

    def test_apply_without_confirm_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin, repo = make_repo(tmp, "def test_ok():\n    assert True\n")
            att = os.path.join(tmp, "att3.json")
            v = sh([sys.executable, VP, "verify", "--repo", repo, "--branch", "main", "--issue", "0",
                    "--main-remote", "origin", "--claim-remote", "origin", "--isolate", "--out", att], repo)
            self.assertEqual(v.returncode, 0, v.stdout[-400:])
            pub = sh([sys.executable, VP, "publish", "--repo", repo, "--attestation", att,
                      "--main-remote", "origin", "--apply"], repo)
            out = json.loads(pub.stdout[pub.stdout.find("{"):])
            self.assertFalse(out["published"])
            self.assertIn("需要人工确认", out.get("reason", ""))


if __name__ == "__main__":
    unittest.main()
