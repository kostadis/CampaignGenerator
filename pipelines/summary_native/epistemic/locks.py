"""Tamper-evident SHA-256 lockfile management (`docs/epistemic/locks.json`)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import hashlib
import json
import os
from pathlib import Path

from campaignlib.util import atomic_write_text
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_LOCK_MISSING,
    EPISTEMIC_LOCK_TAMPERED,
    EPISTEMIC_NOT_INITIALIZED,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.models import LockManifest

LOCKS_REL_PATH = "docs/epistemic/locks.json"
LEAN_DIR_REL_PATH = "docs/epistemic/lean"
LEAN_GITIGNORE_REL_PATH = "docs/epistemic/lean/.gitignore"
LAKE_MANIFEST_REL_PATH = "docs/epistemic/lean/lake-manifest.json"

BASE_LOCKED_FILES: tuple[str, ...] = (
    "docs/epistemic/lean/Epistemic.lean",
    "docs/epistemic/lean/Epistemic/History.lean",
    "docs/epistemic/lean/Epistemic/Metatheory.lean",
    "docs/epistemic/lean/Epistemic/Rules.lean",
    "docs/epistemic/lean/Epistemic/Schema.lean",
    "docs/epistemic/lean/lakefile.toml",
    "docs/epistemic/lean/lean-toolchain",
    "docs/epistemic/secrets.yaml",
    "docs/epistemic/vocab.json",
)


def locks_path(campaign_dir: Path) -> Path:
    return Path(campaign_dir) / LOCKS_REL_PATH


def chapter_json_rel_path(chapter: int) -> str:
    return f"docs/epistemic/chapters/ch{chapter:03d}.json"


def chapter_lean_rel_path(chapter: int) -> str:
    return f"docs/epistemic/lean/Epistemic/Chapters/Ch{chapter:03d}.lean"


def expected_locked_paths(approved_chapters: Sequence[int] = ()) -> list[str]:
    paths = set(BASE_LOCKED_FILES)
    for ch in approved_chapters:
        paths.add(chapter_json_rel_path(ch))
        paths.add(chapter_lean_rel_path(ch))
    return sorted(paths)


def safe_campaign_path(
    campaign_dir: Path,
    rel_path: str,
    *,
    allow_missing: bool = True,
    error_code: str = EPISTEMIC_LOCK_TAMPERED,
    exit_code: int = EXIT_VIOLATION,
) -> Path:
    """Validate that `rel_path` stays inside `campaign_dir` and traverses zero symlinks."""
    raw_root = Path(campaign_dir).expanduser()
    if raw_root.is_symlink():
        raise EpistemicError(
            error_code,
            f"Symlink refused on campaign root: {campaign_dir}",
            exit_code=exit_code,
            details={"path": str(campaign_dir)},
        )
    root = raw_root.resolve()
    rel = Path(rel_path)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise EpistemicError(
            error_code,
            f"Campaign path escapes root or is invalid: {rel_path}",
            exit_code=exit_code,
            details={"path": rel_path},
        )

    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise EpistemicError(
                error_code,
                f"Symlink refused on campaign path: {rel_path}",
                exit_code=exit_code,
                details={"path": rel_path},
            )

    if not allow_missing and not cursor.exists():
        missing_code = EPISTEMIC_LOCK_MISSING if error_code == EPISTEMIC_LOCK_TAMPERED else error_code
        raise EpistemicError(
            missing_code,
            f"Expected file or directory is missing: {rel_path}",
            exit_code=exit_code,
            details={"path": rel_path},
        )

    resolved = cursor.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise EpistemicError(
            error_code,
            f"Path resolves outside campaign root: {rel_path}",
            exit_code=exit_code,
            details={"path": rel_path},
        ) from exc
    return cursor


def assert_no_symlinks_under_epistemic(
    campaign_dir: Path,
    *,
    error_code: str = EPISTEMIC_LOCK_TAMPERED,
    exit_code: int = EXIT_VIOLATION,
) -> None:
    """Pre-flight scan rejecting any symlink anywhere under `docs` / `docs/epistemic`."""
    safe_campaign_path(campaign_dir, "docs", allow_missing=True, error_code=error_code, exit_code=exit_code)
    ep_dir = safe_campaign_path(
        campaign_dir,
        "docs/epistemic",
        allow_missing=True,
        error_code=error_code,
        exit_code=exit_code,
    )
    if not ep_dir.exists():
        return
    root = Path(campaign_dir).expanduser().resolve()
    for dirpath, dirnames, filenames in os.walk(ep_dir, topdown=True, followlinks=False):
        dp = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in dirnames:
            dpath = dp / dname
            if dpath.is_symlink():
                rel = dpath.relative_to(root).as_posix()
                raise EpistemicError(
                    error_code,
                    f"Symlink refused under epistemic directory: {rel}",
                    exit_code=exit_code,
                    details={"path": rel},
                )
            if dname != ".lake":
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs
        for fname in filenames:
            fpath = dp / fname
            if fpath.is_symlink():
                rel = fpath.relative_to(root).as_posix()
                raise EpistemicError(
                    error_code,
                    f"Symlink refused under epistemic directory: {rel}",
                    exit_code=exit_code,
                    details={"path": rel},
                )


def sha256_file(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Unable to read locked file {path}: {exc}",
            exit_code=EXIT_VIOLATION,
            details={"path": str(path)},
        ) from exc


def build_lock_manifest(campaign_dir: Path, approved_chapters: Sequence[int] = ()) -> LockManifest:
    assert_no_symlinks_under_epistemic(campaign_dir)
    ordered_chapters = tuple(sorted(set(int(ch) for ch in approved_chapters)))
    files: dict[str, str] = {}
    missing: list[str] = []
    for rel in expected_locked_paths(ordered_chapters):
        target = safe_campaign_path(campaign_dir, rel, allow_missing=True)
        if not target.is_file():
            missing.append(rel)
        else:
            files[rel] = sha256_file(target)
    if missing:
        raise EpistemicError(
            EPISTEMIC_LOCK_MISSING,
            f"Cannot lock missing epistemic artifact(s): {', '.join(missing)}",
            exit_code=EXIT_VIOLATION,
            details={"missing_files": missing},
        )
    return LockManifest(version=1, approved_chapters=ordered_chapters, files=files)


def read_locks(campaign_dir: Path) -> LockManifest:
    path = safe_campaign_path(campaign_dir, LOCKS_REL_PATH, allow_missing=True)
    if not path.is_file():
        raise EpistemicError(
            EPISTEMIC_NOT_INITIALIZED,
            f"Epistemic ledger is not initialized ({LOCKS_REL_PATH} not found). Run `summary_native epistemic init` first.",
            exit_code=EXIT_USAGE,
            details={"locks_path": LOCKS_REL_PATH},
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Malformed or unreadable {LOCKS_REL_PATH}: {exc}",
            exit_code=EXIT_VIOLATION,
            details={"path": LOCKS_REL_PATH},
        ) from exc

    if not isinstance(raw, dict) or set(raw.keys()) - {"version", "approved_chapters", "files"}:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Invalid structure in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={"path": LOCKS_REL_PATH},
        )
    version = raw.get("version")
    if isinstance(version, bool) or version != 1:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Unsupported lock version {version!r} in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={"path": LOCKS_REL_PATH},
        )
    chapters_raw = raw.get("approved_chapters")
    files_raw = raw.get("files")
    if not isinstance(chapters_raw, list) or any(isinstance(c, bool) or not isinstance(c, int) or c < 1 for c in chapters_raw):
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Invalid approved_chapters in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={"path": LOCKS_REL_PATH},
        )
    if not isinstance(files_raw, dict) or any(
        not isinstance(k, str) or not isinstance(v, str) or len(v) != 64
        for k, v in files_raw.items()
    ):
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Invalid files digest map in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={"path": LOCKS_REL_PATH},
        )
    if len(set(chapters_raw)) != len(chapters_raw):
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Duplicate chapter numbers in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={"path": LOCKS_REL_PATH},
        )
    return LockManifest(
        version=1,
        approved_chapters=tuple(sorted(chapters_raw)),
        files=dict(sorted(files_raw.items())),
    )


def _verify_no_unlocked_lean_files(campaign_dir: Path, locked_files: set[str]) -> None:
    """Reject any unexpected/unlocked file under `docs/epistemic/lean/` (e.g. `lakefile.lean`, stray `Ch999.lean`)."""
    root = Path(campaign_dir).expanduser().resolve()
    lean_dir = safe_campaign_path(campaign_dir, LEAN_DIR_REL_PATH, allow_missing=True)
    if not lean_dir.is_dir():
        return

    unlocked: list[str] = []
    for dirpath, dirnames, filenames in os.walk(lean_dir, topdown=True, followlinks=False):
        dp = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in dirnames:
            dpath = dp / dname
            if dpath.is_symlink():
                rel = dpath.relative_to(root).as_posix()
                raise EpistemicError(
                    EPISTEMIC_LOCK_TAMPERED,
                    f"Symlink refused under Lean package directory: {rel}",
                    exit_code=EXIT_VIOLATION,
                    details={"path": rel},
                )
            if not (dp == lean_dir and dname == ".lake"):
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in filenames:
            fpath = dp / fname
            rel = fpath.relative_to(root).as_posix()
            if fpath.is_symlink():
                raise EpistemicError(
                    EPISTEMIC_LOCK_TAMPERED,
                    f"Symlink refused under Lean package directory: {rel}",
                    exit_code=EXIT_VIOLATION,
                    details={"path": rel},
                )
            if rel == LEAN_GITIGNORE_REL_PATH:
                continue
            if rel == LAKE_MANIFEST_REL_PATH:
                try:
                    manifest_raw = json.loads(fpath.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, ValueError) as exc:
                    raise EpistemicError(
                        EPISTEMIC_LOCK_TAMPERED,
                        f"Malformed or unreadable {LAKE_MANIFEST_REL_PATH}: {exc}",
                        exit_code=EXIT_VIOLATION,
                        details={"path": LAKE_MANIFEST_REL_PATH},
                    ) from exc
                if not isinstance(manifest_raw, dict) or manifest_raw.get("packages") != []:
                    raise EpistemicError(
                        EPISTEMIC_LOCK_TAMPERED,
                        f"Tampered {LAKE_MANIFEST_REL_PATH}: external packages are forbidden",
                        exit_code=EXIT_VIOLATION,
                        details={"path": LAKE_MANIFEST_REL_PATH},
                    )
                continue
            if rel not in locked_files:
                unlocked.append(rel)

    if unlocked:
        unlocked_sorted = sorted(unlocked)
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Unexpected unlocked file(s) under {LEAN_DIR_REL_PATH}: {', '.join(unlocked_sorted)}",
            exit_code=EXIT_VIOLATION,
            details={"unlocked_files": unlocked_sorted},
        )


def verify_locks(
    campaign_dir: Path,
    manifest: LockManifest | None = None,
    *,
    only_paths: Iterable[str] | None = None,
) -> LockManifest:
    """Verify every locked file's SHA-256 digest against disk and reject stray Lean files."""
    assert_no_symlinks_under_epistemic(campaign_dir)
    loaded = read_locks(campaign_dir) if manifest is None else manifest
    expected_set = set(expected_locked_paths(loaded.approved_chapters))
    actual_set = set(loaded.files.keys())
    if only_paths is None and actual_set != expected_set:
        missing_entries = sorted(expected_set - actual_set)
        unexpected_entries = sorted(actual_set - expected_set)
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Lock manifest entries do not match expected ledger file set in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={
                "missing_lock_entries": missing_entries,
                "unexpected_lock_entries": unexpected_entries,
            },
        )

    targets = sorted(loaded.files.keys() if only_paths is None else set(only_paths))
    missing_files: list[str] = []
    tampered_files: list[dict[str, str]] = []
    for rel in targets:
        if rel not in loaded.files:
            raise EpistemicError(
                EPISTEMIC_LOCK_TAMPERED,
                f"Expected lock entry missing from {LOCKS_REL_PATH}: {rel}",
                exit_code=EXIT_VIOLATION,
                details={"path": rel},
            )
        target = safe_campaign_path(campaign_dir, rel, allow_missing=True)
        if not target.is_file():
            missing_files.append(rel)
            continue
        actual_sha = sha256_file(target)
        expected_sha = loaded.files[rel]
        if actual_sha != expected_sha:
            tampered_files.append(
                {
                    "path": rel,
                    "expected_sha256": expected_sha,
                    "actual_sha256": actual_sha,
                }
            )

    if missing_files:
        raise EpistemicError(
            EPISTEMIC_LOCK_MISSING,
            f"Locked epistemic file(s) missing on disk: {', '.join(missing_files)}",
            exit_code=EXIT_VIOLATION,
            details={"missing_files": missing_files, "tampered_files": tampered_files},
        )
    if tampered_files:
        names = ", ".join(item["path"] for item in tampered_files)
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Locked epistemic file(s) modified after approval: {names}",
            exit_code=EXIT_VIOLATION,
            details={"tampered_files": tampered_files},
        )

    _verify_no_unlocked_lean_files(campaign_dir, actual_set)
    return loaded


def write_locks(campaign_dir: Path, manifest: LockManifest) -> Path:
    path = safe_campaign_path(campaign_dir, LOCKS_REL_PATH, allow_missing=True)
    atomic_write_text(path, json.dumps(manifest.to_dict(), indent=2, sort_keys=True) + "\n")
    return path
