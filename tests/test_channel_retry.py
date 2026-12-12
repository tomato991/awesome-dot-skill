"""产物通道：同 ID 限次重试不重跑任务；哈希不符即失败。"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from adapters.artifact_verify import Receipt, sha256_file, verify_receipt  # noqa: E402
from adapters.local import LocalDirChannel  # noqa: E402


class ChannelRetryTest(unittest.TestCase):
    def test_same_id_retry_after_transient_miss(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = os.path.join(tmp, "inbox")
            os.makedirs(inbox)
            payload = os.path.join(inbox, "batch1_T1_out.txt")
            open(payload, "w").write("0123456789abcdef")
            ch = LocalDirChannel(inbox, fail_first_n=1)
            res = ch.fetch("batch1_T1_out", os.path.join(tmp, "dl"), retries=3)
            self.assertTrue(res.ok, res)
            self.assertEqual(len(res.attempts), 2)
            self.assertEqual({a["artifact_id"] for a in res.attempts}, {res.artifact_id})
            receipt = Receipt(artifact_id=res.artifact_id, bytes=16, sha256=sha256_file(payload))
            self.assertTrue(verify_receipt(res.path, receipt)["ok"])

    def test_hash_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "f.txt")
            open(p, "w").write("abc")
            bad = Receipt(artifact_id="x", bytes=3, sha256="0" * 64)
            self.assertFalse(verify_receipt(p, bad)["ok"])


if __name__ == "__main__":
    unittest.main()
