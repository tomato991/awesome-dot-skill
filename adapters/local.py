"""Local directory adapter — used by the demo and by tests."""
from __future__ import annotations

import os
import shutil
from typing import Optional

from .base import Channel


class LocalDirChannel(Channel):
    def __init__(self, inbox: str, fail_first_n: int = 0):
        self.inbox = os.path.abspath(inbox)
        self.fail_first_n = fail_first_n
        self._resolve_cache: dict[str, str] = {}
        self._seen = 0

    def resolve(self, name_hint: str) -> Optional[str]:
        for entry in sorted(os.listdir(self.inbox)):
            if name_hint in entry:
                aid = f"local:{entry}"
                self._resolve_cache[aid] = os.path.join(self.inbox, entry)
                return aid
        return None

    def fetch_once(self, artifact_id: str, target_dir: str) -> Optional[str]:
        self._seen += 1
        if self._seen <= self.fail_first_n:
            return None  # injected transient failure: artifact not delivered this round
        src = self._resolve_cache.get(artifact_id)
        if not src or not os.path.exists(src):
            return None
        os.makedirs(target_dir, exist_ok=True)
        dst = os.path.join(target_dir, os.path.basename(src))
        shutil.copy2(src, dst)
        return dst
