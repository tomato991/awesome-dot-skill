"""Delivery verification: a channel result only counts as done when the local
file exists and its byte length / SHA-256 match the producer receipt."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, asdict
from typing import Optional


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Receipt:
    artifact_id: str
    bytes: int
    sha256: str
    name: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def verify_receipt(path: str, receipt: Receipt) -> dict:
    if not os.path.exists(path):
        return {"ok": False, "checks": [{"check": "exists", "ok": False, "path": path}]}
    raw = open(path, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    checks = [
        {"check": "exists", "ok": True},
        {"check": "bytes", "ok": len(raw) == receipt.bytes, "expected": receipt.bytes, "actual": len(raw)},
        {"check": "sha256", "ok": sha == receipt.sha256, "expected": receipt.sha256, "actual": sha},
    ]
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "sha256": sha, "bytes": len(raw)}
