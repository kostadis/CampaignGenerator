"""Per-scene narration run record (``*.knobs.json``) — single writer & content-bound reader (#370).

``sd_narrate`` is the sole writer of ``session_doc_scene_NN_<slug>.knobs.json`` (Principle VI:
CLI is the engine, UI is a face). Every record binds itself to the exact ``.md`` bytes written
via ``narration_sha256`` plus a UTC ``rendered_at`` timestamp, and names rulebooks/contracts by
content digest (``narration_genre_sha256`` + ``narration_genre_lines``, never by copy).

Readers classify each sidecar into one of four explicit states (Principle VIII):

- ``fresh``: valid JSON whose ``narration_sha256`` matches the ``.md`` bytes on disk.
- ``stale``: sidecar exists, but is unreadable or its ``narration_sha256`` disagrees with the
  ``.md`` on disk. Consumers must never trust a stale record (``record`` is ``None``).
- ``legacy``: valid JSON from a pre-#370 render lacking ``narration_sha256`` (never certified
  fresh via filesystem mtime; surfaced explicitly as ``legacy``).
- ``absent``: no ``.knobs.json`` file exists beside the narration.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal

from campaignlib.util import atomic_write_text
from session_doc.narrate import GM_ATTRIBUTION_GAP

FreshnessStatus = Literal["fresh", "stale", "legacy", "absent"]


@dataclass(frozen=True)
class RenderRecordStatus:
    """Explicit freshness classification for a scene's ``.knobs.json`` sidecar."""

    status: FreshnessStatus
    record: dict | None


def sidecar_path(narration_path: Path) -> Path:
    return narration_path.with_name(narration_path.stem + ".knobs.json")


def digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def digest_text(text: str | None) -> str | None:
    if not text:
        return None
    return digest_bytes(text.encode("utf-8"))


def write_render_record(
    narration_path: Path,
    *,
    args,
    genre_text: str | None,
    model: str,
    backend: str,
    mode: str = "single",
    bundle_meta: dict | None = None,
    now: Callable[[], datetime] | None = None,
) -> None:
    """Write ``<stem>.knobs.json`` atomically for a scene narration.

    Best-effort: never raises to fail an already-succeeded render. If writing fails,
    best-effort unlinks any pre-existing sidecar so a stale record cannot survive beside
    a rewritten ``.md``.
    """
    sidecar = sidecar_path(narration_path)
    try:
        narration_bytes = narration_path.read_bytes()
        clock = now or (lambda: datetime.now(timezone.utc))
        record: dict = {
            "model": model,
            "backend": backend,
            "mode": mode,
            "prose_mode": bool(getattr(args, "prose_mode", False)),
            "gap_marking": bool(getattr(args, "gap_marking", False)),
            "reflections": bool(getattr(args, "reflections", False)),
            "narrate_tokens": getattr(args, "narrate_tokens", None),
            "narration_genre_file": getattr(args, "narration_genre_file", None),
            "narration_genre_sha256": digest_text(genre_text),
            "narration_genre_lines": len(genre_text.splitlines()) if genre_text else None,
            "rendered_at": clock().isoformat(timespec="seconds"),
            "narration_sha256": digest_bytes(narration_bytes),
        }
        if record["gap_marking"]:
            record["gap_contract"] = "config/agents/session_doc/narrate/gm_attribution_gap.md"
            record["gap_contract_sha256"] = digest_text(GM_ATTRIBUTION_GAP)
        if backend == "claude-code":
            record["claude_code_effort"] = getattr(args, "claude_code_effort", None) or "not set"
            thinking = getattr(args, "claude_code_thinking", None)
            record["claude_code_thinking"] = "not set" if thinking is None else bool(thinking)
        if backend == "agy":
            eff = getattr(args, "agy_effort", None)
            if not eff:
                import os
                raw_env = (os.environ.get("CG_AGY_EFFORT") or "").strip()
                eff = raw_env or None
            record["agy_effort"] = eff or "not set"
        if bundle_meta:
            record.update(bundle_meta)
        atomic_write_text(sidecar, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    except Exception:
        try:
            sidecar.unlink(missing_ok=True)
        except OSError:
            pass


def read_render_record(narration_path: Path | None) -> RenderRecordStatus:
    """Read and classify ``<stem>.knobs.json`` against ``narration_path`` bytes on disk."""
    if narration_path is None:
        return RenderRecordStatus("absent", None)
    sidecar = sidecar_path(narration_path)
    if not sidecar.is_file():
        return RenderRecordStatus("absent", None)
    try:
        raw = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return RenderRecordStatus("stale", None)
    if not isinstance(raw, dict):
        return RenderRecordStatus("stale", None)
    if not narration_path.is_file():
        return RenderRecordStatus("stale", None)
    if "narration_sha256" not in raw:
        return RenderRecordStatus("legacy", raw)
    recorded_sha = raw["narration_sha256"]
    if not isinstance(recorded_sha, str) or not recorded_sha:
        return RenderRecordStatus("stale", None)
    try:
        actual_sha = digest_bytes(narration_path.read_bytes())
    except OSError:
        return RenderRecordStatus("stale", None)
    if actual_sha != recorded_sha:
        return RenderRecordStatus("stale", None)
    return RenderRecordStatus("fresh", raw)
