"""Check existing native chapter custody without opening chapter sources at publication time."""
from __future__ import annotations

import hashlib
from pathlib import Path

from pipelines.summary_native.review import custody
from pipelines.summary_native.review.store import _reject_symlinks

from . import custody_store
from .records_io import read_json, write_json

PROOF_DIR = "docs/npcs/summary_native/corrections/custody"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class CorrectionCustody:
    def __init__(self, root: Path, remote, head: str, *, preparing: bool):
        self.root = root
        self.remote = remote
        self.head = head
        self.preparing = preparing
        self.disk = custody.disk_probe(root)
        self.pending: dict[Path, dict] = {}
        self.checked: dict[tuple[str, str], tuple[custody.FileState, str | None]] = {}

    @staticmethod
    def chapter(source) -> bool:
        return (custody.role_of(source.source_id) is custody.SourceRole.summary
                or source.path.startswith(("docs/summaries/", "summaries/")))

    def read(self, source):
        return None if self.chapter(source) else self.disk.read(source)

    def __call__(self, source) -> custody.FileState:
        if not self.chapter(source):
            return self.disk(source)
        key = (source.path, source.sha256)
        if key not in self.checked:
            self.checked[key] = self._chapter(source)
        return self.checked[key][0]

    def _chapter(self, source) -> tuple[custody.FileState, str | None]:
        blob = self.remote.regular_blob_id(self.head, source.path)
        if blob is None:
            return custody.FileState.missing, None
        destination = self.remote.destination
        proof = {"version": 1, "campaign_id": destination.campaign_id,
                 "endpoint": destination.endpoint_sha256, "prefix": destination.campaign_prefix,
                 "path": source.path, "sha256": source.sha256, "blob": blob}
        # The binding is reusable by any review that attests these exact bytes at
        # this path. The accepted review and its dependency set are checked separately.
        key = _digest(repr(sorted(proof.items())).encode())
        path = _reject_symlinks(self.root, self.root / PROOF_DIR / f"{key}.json")
        if path.exists():
            try:
                if read_json(path) == proof:
                    return custody.FileState.current, blob
            except (OSError, ValueError):
                pass
        if not self.preparing:
            return custody.FileState.unreadable, None
        retained = custody_store.get(self.root, source.sha256)
        if retained is not None and self.remote.blob_id(retained) == blob:
            self.pending[path] = proof
            return custody.FileState.current, blob
        data = self.remote.read_at(self.head, source.path)
        if data is None or _digest(data) != source.sha256:
            return custody.FileState.changed, None
        self.pending[path] = proof
        return custody.FileState.current, blob

    def chapter_bindings(self, sources) -> dict[str, dict]:
        return {
            source.path: {"sha256": source.sha256, "blob": self.checked[(source.path, source.sha256)][1]}
            for source in sources if self.chapter(source)
        }

    def save(self) -> None:
        for path, proof in self.pending.items():
            write_json(path, proof)
