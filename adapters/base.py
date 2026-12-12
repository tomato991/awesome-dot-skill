"""Channel adapter interface.

A channel is where artifacts come from (a local directory, a shared drive, an
object store...).  The kit only guarantees: an artifact counts as delivered when
it exists locally, its byte length and SHA-256 match the receipt produced by the
producer, and re-fetching the *same* artifact id may be retried without
re-running the producing task.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class FetchResult:
    artifact_id: str
    path: Optional[str] = None
    bytes: int = 0
    sha256: str = ""
    attempts: List[dict] = field(default_factory=list)
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.path is not None and self.error is None


class Channel(abc.ABC):
    """Minimal contract every adapter must implement."""

    @abc.abstractmethod
    def resolve(self, name_hint: str) -> Optional[str]:
        """Return a stable artifact id matching the hint, or None."""

    @abc.abstractmethod
    def fetch_once(self, artifact_id: str, target_dir: str) -> Optional[str]:
        """Attempt exactly one fetch of that artifact id. Return local path or None."""

    def fetch(self, name_hint: str, target_dir: str, retries: int = 3) -> FetchResult:
        artifact_id = self.resolve(name_hint)
        if not artifact_id:
            return FetchResult(artifact_id="", error=f"no artifact matched {name_hint!r}")
        attempts: List[dict] = []
        path = None
        for attempt in range(1, max(1, retries) + 1):
            path = self.fetch_once(artifact_id, target_dir)
            attempts.append({"attempt": attempt, "artifact_id": artifact_id, "path": path})
            if path:
                break
        if not path:
            return FetchResult(artifact_id=artifact_id, attempts=attempts,
                               error=f"artifact id {artifact_id} not delivered after {len(attempts)} attempts")
        return FetchResult(artifact_id=artifact_id, path=path, attempts=attempts)
