"""Orchestration service for `summary_native epistemic` workflows (`init`, `init --sync`, `approve`, `check`)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

from campaignlib.util import atomic_write_bytes, atomic_write_text
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_ALREADY_INITIALIZED,
    EPISTEMIC_CHAPTER_ALREADY_LOCKED,
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_KERNEL_FAILED,
    EPISTEMIC_LOCK_TAMPERED,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_VIOLATION,
    EPISTEMIC_VOCAB_COLLISION,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.lean_assets import (
    EPISTEMIC_ROOT_LEAN,
    LAKEFILE_TOML,
    LEAN_GITIGNORE,
    LEAN_TOOLCHAIN,
    METATHEORY_LEAN,
    RULES_LEAN,
    render_history_lean,
)
from pipelines.summary_native.epistemic.lean_runner import (
    eval_pre_chapter_state,
    eval_violations,
    resolve_lake_binary,
    run_lake_build,
)
from pipelines.summary_native.epistemic.locks import (
    LOCKS_REL_PATH,
    assert_no_symlinks_under_epistemic,
    build_lock_manifest,
    chapter_json_rel_path,
    chapter_lean_rel_path,
    expected_locked_paths,
    read_locks,
    safe_campaign_path,
    verify_locks,
    write_locks,
)
from pipelines.summary_native.epistemic.models import (
    ChapterRecord,
    LockManifest,
    PreChapterState,
    ViolationReport,
    VocabManifest,
)
from pipelines.summary_native.epistemic.transpile import (
    render_chapter_lean,
    validate_chapter_record,
    write_chapter_and_history_lean,
)
from pipelines.summary_native.epistemic.vocab import (
    SCHEMA_LEAN_REL_PATH,
    SECRETS_REL_PATH,
    SECRETS_SCAFFOLD_YAML,
    VOCAB_REL_PATH,
    load_campaign_vocab,
    render_schema_lean,
    write_vocab_and_schema,
)

_FROZEN_ASSET_MAP: tuple[tuple[str, str], ...] = (
    ("docs/epistemic/lean/lean-toolchain", LEAN_TOOLCHAIN),
    ("docs/epistemic/lean/lakefile.toml", LAKEFILE_TOML),
    ("docs/epistemic/lean/Epistemic.lean", EPISTEMIC_ROOT_LEAN),
    ("docs/epistemic/lean/Epistemic/Rules.lean", RULES_LEAN),
    ("docs/epistemic/lean/Epistemic/Metatheory.lean", METATHEORY_LEAN),
)


def _read_utf8(
    path: Path,
    *,
    rel_label: str,
    error_code: str,
    exit_code: int,
) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EpistemicError(
            error_code,
            f"Unreadable file {rel_label}: {exc}",
            exit_code=exit_code,
            details={"path": rel_label},
        ) from exc


def _load_locked_vocab(campaign_dir: Path) -> VocabManifest:
    vocab_file = safe_campaign_path(campaign_dir, VOCAB_REL_PATH, allow_missing=False)
    text = _read_utf8(
        vocab_file,
        rel_label=VOCAB_REL_PATH,
        error_code=EPISTEMIC_LOCK_TAMPERED,
        exit_code=EXIT_VIOLATION,
    )
    try:
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise ValueError("vocab.json root must be an object")
        return VocabManifest.from_dict(raw)
    except (ValueError, KeyError, TypeError) as exc:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Locked vocabulary manifest {VOCAB_REL_PATH} is malformed: {exc}",
            exit_code=EXIT_VIOLATION,
            details={"path": VOCAB_REL_PATH},
        ) from exc


def verify_ledger_projections(
    campaign_dir: Path,
    lock_manifest: LockManifest,
) -> tuple[VocabManifest, dict[int, ChapterRecord]]:
    """Verify byte-for-byte correspondence of bundled Lean assets, Schema.lean, History.lean, and ChNNN.lean."""
    mismatches: list[str] = []

    for rel_path, expected_content in _FROZEN_ASSET_MAP:
        file_path = safe_campaign_path(campaign_dir, rel_path, allow_missing=False)
        actual_content = _read_utf8(
            file_path,
            rel_label=rel_path,
            error_code=EPISTEMIC_LOCK_TAMPERED,
            exit_code=EXIT_VIOLATION,
        )
        if actual_content != expected_content:
            mismatches.append(rel_path)

    vocab = _load_locked_vocab(campaign_dir)

    schema_file = safe_campaign_path(campaign_dir, SCHEMA_LEAN_REL_PATH, allow_missing=False)
    actual_schema = _read_utf8(
        schema_file,
        rel_label=SCHEMA_LEAN_REL_PATH,
        error_code=EPISTEMIC_LOCK_TAMPERED,
        exit_code=EXIT_VIOLATION,
    )
    if actual_schema != render_schema_lean(vocab):
        mismatches.append(SCHEMA_LEAN_REL_PATH)

    history_rel = "docs/epistemic/lean/Epistemic/History.lean"
    history_file = safe_campaign_path(campaign_dir, history_rel, allow_missing=False)
    actual_history = _read_utf8(
        history_file,
        rel_label=history_rel,
        error_code=EPISTEMIC_LOCK_TAMPERED,
        exit_code=EXIT_VIOLATION,
    )
    if actual_history != render_history_lean(lock_manifest.approved_chapters):
        mismatches.append(history_rel)

    approved_records: dict[int, ChapterRecord] = {}
    for ch in lock_manifest.approved_chapters:
        ch_json_rel = chapter_json_rel_path(ch)
        ch_lean_rel = chapter_lean_rel_path(ch)
        ch_json_file = safe_campaign_path(campaign_dir, ch_json_rel, allow_missing=False)
        ch_lean_file = safe_campaign_path(campaign_dir, ch_lean_rel, allow_missing=False)

        raw_ch_json = _read_utf8(
            ch_json_file,
            rel_label=ch_json_rel,
            error_code=EPISTEMIC_LOCK_TAMPERED,
            exit_code=EXIT_VIOLATION,
        )
        try:
            record = validate_chapter_record(
                raw_ch_json,
                expected_chapter=ch,
                vocab=vocab,
                source_label=ch_json_rel,
            )
        except EpistemicError as exc:
            raise EpistemicError(
                EPISTEMIC_LOCK_TAMPERED,
                f"Locked chapter record {ch_json_rel} is inconsistent with locked vocabulary: {exc.message}",
                exit_code=EXIT_VIOLATION,
                details={"path": ch_json_rel, "cause": exc.code},
            ) from exc

        approved_records[ch] = record
        actual_ch_lean = _read_utf8(
            ch_lean_file,
            rel_label=ch_lean_rel,
            error_code=EPISTEMIC_LOCK_TAMPERED,
            exit_code=EXIT_VIOLATION,
        )
        if actual_ch_lean != render_chapter_lean(record, vocab):
            mismatches.append(ch_lean_rel)

    if mismatches:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Locked Lean projection(s) out of sync with disk source of truth: {', '.join(mismatches)}",
            exit_code=EXIT_VIOLATION,
            details={"mismatched_projections": mismatches},
        )

    return vocab, approved_records


def init_epistemic_ledger(campaign_dir: Path) -> dict[str, Any]:
    """Initialize the closed epistemic ledger, verify all 5 metatheorems, and write SHA-256 locks."""
    raw_root = Path(campaign_dir).expanduser()
    if raw_root.is_symlink():
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Symlink refused on campaign root: {campaign_dir}",
            exit_code=EXIT_USAGE,
            details={"campaign_dir": str(campaign_dir)},
        )
    root = raw_root.resolve()

    # Pre-flight symlink checks before reading or creating any files/directories.
    assert_no_symlinks_under_epistemic(root, error_code=EPISTEMIC_CONFIG_ERROR, exit_code=EXIT_USAGE)
    existing_locks = safe_campaign_path(
        root,
        LOCKS_REL_PATH,
        allow_missing=True,
        error_code=EPISTEMIC_LOCK_TAMPERED,
        exit_code=EXIT_VIOLATION,
    )
    if existing_locks.exists():
        raise EpistemicError(
            EPISTEMIC_ALREADY_INITIALIZED,
            f"Epistemic ledger is already initialized ({LOCKS_REL_PATH} exists); pass `--sync` to refresh vocabulary.",
            exit_code=EXIT_USAGE,
            details={"locks_path": LOCKS_REL_PATH},
        )

    # Fail fast before writing any artifacts if Lean 4 / `lake` is absent.
    resolve_lake_binary()

    epistemic_dir = safe_campaign_path(
        root, "docs/epistemic", allow_missing=True, error_code=EPISTEMIC_CONFIG_ERROR, exit_code=EXIT_USAGE
    )
    chapters_dir = safe_campaign_path(
        root, "docs/epistemic/chapters", allow_missing=True, error_code=EPISTEMIC_CONFIG_ERROR, exit_code=EXIT_USAGE
    )
    lean_dir = safe_campaign_path(
        root, "docs/epistemic/lean", allow_missing=True, error_code=EPISTEMIC_CONFIG_ERROR, exit_code=EXIT_USAGE
    )
    secrets_file = safe_campaign_path(
        root, SECRETS_REL_PATH, allow_missing=True, error_code=EPISTEMIC_CONFIG_ERROR, exit_code=EXIT_USAGE
    )
    vocab_file = safe_campaign_path(
        root, VOCAB_REL_PATH, allow_missing=True, error_code=EPISTEMIC_CONFIG_ERROR, exit_code=EXIT_USAGE
    )

    epistemic_dir_preexisted = epistemic_dir.exists()
    chapters_dir_preexisted = chapters_dir.exists()
    lean_dir_preexisted = lean_dir.exists()
    secrets_preexisted = secrets_file.exists()
    vocab_preexisted = vocab_file.exists()

    scaffolded_secrets = not secrets_preexisted
    if scaffolded_secrets:
        secrets_text = SECRETS_SCAFFOLD_YAML
    else:
        secrets_text = _read_utf8(
            secrets_file,
            rel_label=SECRETS_REL_PATH,
            error_code=EPISTEMIC_SCHEMA_INVALID,
            exit_code=EXIT_USAGE,
        )

    # Validate registry + party + planning + secrets BEFORE writing any files to disk.
    vocab = load_campaign_vocab(root, secrets_text=secrets_text)

    epistemic_mod_dir = lean_dir / "Epistemic"
    try:
        if scaffolded_secrets:
            atomic_write_text(secrets_file, SECRETS_SCAFFOLD_YAML)

        chapters_dir.mkdir(parents=True, exist_ok=True)
        (epistemic_mod_dir / "Chapters").mkdir(parents=True, exist_ok=True)

        atomic_write_text(lean_dir / ".gitignore", LEAN_GITIGNORE)
        atomic_write_text(lean_dir / "lean-toolchain", LEAN_TOOLCHAIN)
        atomic_write_text(lean_dir / "lakefile.toml", LAKEFILE_TOML)
        atomic_write_text(lean_dir / "Epistemic.lean", EPISTEMIC_ROOT_LEAN)
        atomic_write_text(epistemic_mod_dir / "Rules.lean", RULES_LEAN)
        atomic_write_text(epistemic_mod_dir / "Metatheory.lean", METATHEORY_LEAN)
        atomic_write_text(epistemic_mod_dir / "History.lean", render_history_lean(()))
        write_vocab_and_schema(root, vocab)

        run_lake_build(lean_dir, "Epistemic")

        lock_manifest = build_lock_manifest(root, approved_chapters=())
        write_locks(root, lock_manifest)
    except BaseException:
        if not existing_locks.is_symlink():
            existing_locks.unlink(missing_ok=True)
        if not secrets_preexisted and not secrets_file.is_symlink():
            secrets_file.unlink(missing_ok=True)
        if not vocab_preexisted and not vocab_file.is_symlink():
            vocab_file.unlink(missing_ok=True)
        if not lean_dir_preexisted and lean_dir.exists() and not lean_dir.is_symlink():
            shutil.rmtree(lean_dir, ignore_errors=True)
        if not chapters_dir_preexisted and chapters_dir.exists() and not chapters_dir.is_symlink():
            try:
                chapters_dir.rmdir()
            except OSError:
                pass
        if not epistemic_dir_preexisted and epistemic_dir.exists() and not epistemic_dir.is_symlink():
            try:
                epistemic_dir.rmdir()
            except OSError:
                pass
        raise

    return {
        "campaign_dir": str(root),
        "scaffolded_secrets": scaffolded_secrets,
        "actors_count": len(vocab.actors),
        "factions_count": len(vocab.factions),
        "secrets_count": len(vocab.secrets),
        "approved_chapters": [],
        "secrets_path": SECRETS_REL_PATH,
        "vocab_path": VOCAB_REL_PATH,
        "schema_path": SCHEMA_LEAN_REL_PATH,
        "locks_path": LOCKS_REL_PATH,
        "locked_files": sorted(lock_manifest.files.keys()),
    }


def _diagnose_history_violations(
    lean_dir: Path,
    chapters: list[int],
    vocab: VocabManifest,
) -> list[ViolationReport]:
    if not chapters:
        return []
    chapter_targets = [f"Epistemic.Chapters.Ch{ch:03d}" for ch in chapters]
    run_lake_build(lean_dir, ["Epistemic.Rules", *chapter_targets])
    imports = ["Epistemic.Rules", *chapter_targets]
    events_expr = " ++ ".join(f"Epistemic.ch{ch:03d}Events" for ch in chapters)
    return eval_violations(lean_dir, imports=imports, events_expr=events_expr, vocab=vocab)


def get_pre_chapter_state(
    campaign_dir: Path,
    chapter: int,
    *,
    lock_manifest: LockManifest | None = None,
    vocab: VocabManifest | None = None,
) -> PreChapterState:
    """Evaluate verified pre-chapter epistemic state over locked chapters `< chapter`."""
    root = Path(campaign_dir).expanduser().resolve()
    if isinstance(chapter, bool) or not isinstance(chapter, int) or chapter < 1:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"--chapter must be a positive integer (got {chapter!r})",
            exit_code=EXIT_USAGE,
            details={"chapter": chapter},
        )
    resolved_locks = verify_locks(root) if lock_manifest is None else lock_manifest
    resolved_vocab = verify_ledger_projections(root, resolved_locks)[0] if vocab is None else vocab
    prior_chapters = [ch for ch in sorted(resolved_locks.approved_chapters) if ch < chapter]
    lean_dir = safe_campaign_path(root, "docs/epistemic/lean", allow_missing=False)
    return eval_pre_chapter_state(lean_dir, prior_chapters=prior_chapters, vocab=resolved_vocab)


def evaluate_unlocked_candidate(
    campaign_dir: Path,
    record: ChapterRecord,
    *,
    lock_manifest: LockManifest | None = None,
    vocab: VocabManifest | None = None,
) -> list[ViolationReport]:
    """Evaluate non-short-circuiting violations across `sorted(approved_chapters ∪ {record.chapter})` with zero writes to `lean/`."""
    root = Path(campaign_dir).expanduser().resolve()
    resolved_locks = verify_locks(root) if lock_manifest is None else lock_manifest
    resolved_vocab = verify_ledger_projections(root, resolved_locks)[0] if vocab is None else vocab

    if record.chapter in resolved_locks.approved_chapters:
        raise EpistemicError(
            EPISTEMIC_CHAPTER_ALREADY_LOCKED,
            f"Chapter {record.chapter} is already approved and locked in {LOCKS_REL_PATH}.",
            exit_code=EXIT_USAGE,
            details={"chapter": record.chapter, "approved_chapters": list(resolved_locks.approved_chapters)},
        )

    ch_lean_rel = chapter_lean_rel_path(record.chapter)
    ch_lean_path = safe_campaign_path(root, ch_lean_rel, allow_missing=True)
    if ch_lean_path.exists() or ch_lean_path.is_symlink():
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Unexpected unlocked Lean module present under Lean package directory: {ch_lean_rel}",
            exit_code=EXIT_VIOLATION,
            details={"unlocked_files": [ch_lean_rel]},
        )

    lean_dir = safe_campaign_path(root, "docs/epistemic/lean", allow_missing=False)
    locked_chapters = sorted(resolved_locks.approved_chapters)
    locked_targets = [f"Epistemic.Chapters.Ch{ch:03d}" for ch in locked_chapters]
    run_lake_build(lean_dir, ["Epistemic.Rules", *locked_targets])

    rendered_candidate = render_chapter_lean(record, resolved_vocab)
    candidate_inline_lean = "\n".join(
        line
        for line in rendered_candidate.split("\n")
        if not line.lstrip().startswith("import ")
    ).strip()

    candidate_chapters = sorted({*locked_chapters, record.chapter})
    imports = ["Epistemic.Schema", "Epistemic.Rules", *locked_targets]
    events_expr = " ++ ".join(f"Epistemic.ch{ch:03d}Events" for ch in candidate_chapters)
    return eval_violations(
        lean_dir,
        imports=imports,
        events_expr=events_expr,
        extra_lean_code=candidate_inline_lean,
        vocab=resolved_vocab,
    )


def approve_chapter(
    campaign_dir: Path,
    chapter: int,
    *,
    file_path: Path | str | None = None,
) -> dict[str, Any]:
    """Validate candidate chapter `N` against locked history and atomically lock it on pass."""
    root = Path(campaign_dir).expanduser().resolve()
    if isinstance(chapter, bool) or not isinstance(chapter, int) or chapter < 1:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"--chapter must be a positive integer (got {chapter!r})",
            exit_code=EXIT_USAGE,
            details={"chapter": chapter},
        )

    lock_manifest = verify_locks(root)
    vocab, _ = verify_ledger_projections(root, lock_manifest)

    if chapter in lock_manifest.approved_chapters:
        raise EpistemicError(
            EPISTEMIC_CHAPTER_ALREADY_LOCKED,
            f"Chapter {chapter} is already approved and locked in {LOCKS_REL_PATH}.",
            exit_code=EXIT_USAGE,
            details={"chapter": chapter, "approved_chapters": list(lock_manifest.approved_chapters)},
        )

    resolve_lake_binary()

    dest_rel = chapter_json_rel_path(chapter)
    dest_json = safe_campaign_path(root, dest_rel, allow_missing=True)
    ch_lean_rel = chapter_lean_rel_path(chapter)
    ch_lean_path = safe_campaign_path(root, ch_lean_rel, allow_missing=True)
    history_path = safe_campaign_path(root, "docs/epistemic/lean/Epistemic/History.lean", allow_missing=False)
    lean_dir = safe_campaign_path(root, "docs/epistemic/lean", allow_missing=False)

    dest_preexisted = dest_json.is_file()
    try:
        prior_dest_bytes = dest_json.read_bytes() if dest_preexisted else None
    except OSError as exc:
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Unable to read {dest_rel}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": dest_rel},
        ) from exc

    if file_path is not None:
        src = Path(file_path).expanduser()
        if src.is_symlink():
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Symlink refused for --file: {file_path}",
                exit_code=EXIT_USAGE,
                details={"file": str(file_path)},
            )
        src_resolved = src.resolve()
        if not src_resolved.is_file():
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Candidate chapter file not found: {file_path}",
                exit_code=EXIT_USAGE,
                details={"file": str(file_path)},
            )
        raw_candidate = _read_utf8(
            src_resolved,
            rel_label=str(file_path),
            error_code=EPISTEMIC_SCHEMA_INVALID,
            exit_code=EXIT_USAGE,
        )
        record = validate_chapter_record(
            raw_candidate,
            expected_chapter=chapter,
            vocab=vocab,
            source_label=str(file_path),
        )
    else:
        if not dest_preexisted:
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Candidate chapter record not found at {dest_rel}",
                exit_code=EXIT_USAGE,
                details={"path": dest_rel, "chapter": chapter},
            )
        assert prior_dest_bytes is not None
        try:
            raw_candidate = prior_dest_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"Invalid UTF-8 in {dest_rel}: {exc}",
                exit_code=EXIT_USAGE,
                details={"path": dest_rel},
            ) from exc
        record = validate_chapter_record(
            raw_candidate,
            expected_chapter=chapter,
            vocab=vocab,
            source_label=dest_rel,
        )

    prior_history_bytes = history_path.read_bytes()
    candidate_chapters = sorted({*lock_manifest.approved_chapters, chapter})
    canonical_json_text = json.dumps(record.to_dict(), indent=2, ensure_ascii=False) + "\n"

    try:
        # Always persist canonicalized actor/secret identifiers (while preserving verbatim scene & claim).
        atomic_write_text(dest_json, canonical_json_text)
        write_chapter_and_history_lean(root, record, vocab, candidate_chapters)
        try:
            run_lake_build(lean_dir, "Epistemic")
        except EpistemicError as build_err:
            if build_err.code == EPISTEMIC_KERNEL_FAILED:
                violations = _diagnose_history_violations(lean_dir, candidate_chapters, vocab)
                if violations:
                    summary = "; ".join(v.message for v in violations)
                    raise EpistemicError(
                        EPISTEMIC_VIOLATION,
                        f"Chapter {chapter} failed continuity verification ({len(violations)} violation(s)): {summary}",
                        exit_code=EXIT_VIOLATION,
                        details={
                            "chapter": chapter,
                            "violation_count": len(violations),
                            "violations": [v.to_dict() for v in violations],
                        },
                    ) from build_err
            raise
        updated_locks = build_lock_manifest(root, approved_chapters=candidate_chapters)
        write_locks(root, updated_locks)
    except BaseException:
        if not ch_lean_path.is_symlink():
            ch_lean_path.unlink(missing_ok=True)
        if not history_path.is_symlink():
            atomic_write_bytes(history_path, prior_history_bytes)
        if not dest_json.is_symlink():
            if dest_preexisted and prior_dest_bytes is not None:
                atomic_write_bytes(dest_json, prior_dest_bytes)
            else:
                dest_json.unlink(missing_ok=True)
        try:
            run_lake_build(lean_dir, "Epistemic.History")
        except EpistemicError:
            pass
        raise

    return {
        "campaign_dir": str(root),
        "chapter": chapter,
        "events_count": len(record.events),
        "approved_chapters": candidate_chapters,
        "chapter_json": dest_rel,
        "chapter_lean": ch_lean_rel,
        "locks_path": LOCKS_REL_PATH,
    }


def check_epistemic_ledger(campaign_dir: Path) -> dict[str, Any]:
    """Verify every SHA-256 lock, projection correspondence, and Lean 4 proofs across all chapters."""
    root = Path(campaign_dir).expanduser().resolve()
    lock_manifest = verify_locks(root)
    vocab, approved_records = verify_ledger_projections(root, lock_manifest)

    lean_dir = safe_campaign_path(root, "docs/epistemic/lean", allow_missing=False)
    run_lake_build(lean_dir, "Epistemic")

    verified_events = sum(len(record.events) for record in approved_records.values())

    return {
        "campaign_dir": str(root),
        "actors_count": len(vocab.actors),
        "factions_count": len(vocab.factions),
        "secrets_count": len(vocab.secrets),
        "approved_chapters": list(lock_manifest.approved_chapters),
        "approved_chapters_count": len(lock_manifest.approved_chapters),
        "verified_events_count": verified_events,
        "locked_files_count": len(lock_manifest.files),
    }


def sync_epistemic_vocab(campaign_dir: Path) -> dict[str, Any]:
    """Refresh closed vocabulary (`init --sync`) while preserving and re-verifying all locked chapters."""
    root = Path(campaign_dir).expanduser().resolve()
    assert_no_symlinks_under_epistemic(root)
    lock_manifest = read_locks(root)
    resolve_lake_binary()

    expected_all = set(expected_locked_paths(lock_manifest.approved_chapters))
    actual_all = set(lock_manifest.files.keys())
    if actual_all != expected_all:
        raise EpistemicError(
            EPISTEMIC_LOCK_TAMPERED,
            f"Lock manifest entries do not match expected ledger file set in {LOCKS_REL_PATH}",
            exit_code=EXIT_VIOLATION,
            details={
                "missing_lock_entries": sorted(expected_all - actual_all),
                "unexpected_lock_entries": sorted(actual_all - expected_all),
            },
        )

    # Verify every locked file EXCEPT `secrets.yaml`, which the GM intentionally edited before `--sync`.
    protected_paths = [p for p in sorted(expected_all) if p != SECRETS_REL_PATH]
    verify_locks(root, lock_manifest, only_paths=protected_paths)
    _, old_approved_records = verify_ledger_projections(root, lock_manifest)

    safe_campaign_path(root, SECRETS_REL_PATH, allow_missing=False)
    new_vocab = load_campaign_vocab(root)

    # Re-validate all previously approved chapter JSONs against `new_vocab` AND ensure zero historical
    # re-attribution before modifying any locked `.lean` or `vocab.json` file.
    approved_records: list[ChapterRecord] = []
    for ch in lock_manifest.approved_chapters:
        rel_json = chapter_json_rel_path(ch)
        ch_file = safe_campaign_path(root, rel_json, allow_missing=False)
        raw_ch = _read_utf8(
            ch_file,
            rel_label=rel_json,
            error_code=EPISTEMIC_LOCK_TAMPERED,
            exit_code=EXIT_VIOLATION,
        )
        new_record = validate_chapter_record(
            raw_ch,
            expected_chapter=ch,
            vocab=new_vocab,
            source_label=rel_json,
        )
        old_record = old_approved_records[ch]
        if new_record.events != old_record.events:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Vocabulary sync would retroactively alter canonical attribution in locked chapter {ch} ({rel_json})",
                exit_code=EXIT_USAGE,
                details={"chapter": ch, "path": rel_json},
            )
        approved_records.append(new_record)

    lean_dir = safe_campaign_path(root, "docs/epistemic/lean", allow_missing=False)
    snapshots: dict[Path, bytes] = {}
    for rel in (
        VOCAB_REL_PATH,
        SCHEMA_LEAN_REL_PATH,
        "docs/epistemic/lean/Epistemic/History.lean",
        *(chapter_lean_rel_path(ch) for ch in lock_manifest.approved_chapters),
    ):
        target = safe_campaign_path(root, rel, allow_missing=False)
        snapshots[target] = target.read_bytes()

    chapters_list = list(lock_manifest.approved_chapters)
    try:
        write_vocab_and_schema(root, new_vocab)
        for record in approved_records:
            ch_target = safe_campaign_path(root, chapter_lean_rel_path(record.chapter), allow_missing=True)
            atomic_write_text(ch_target, render_chapter_lean(record, new_vocab))
        history_target = safe_campaign_path(root, "docs/epistemic/lean/Epistemic/History.lean", allow_missing=False)
        atomic_write_text(history_target, render_history_lean(chapters_list))

        try:
            run_lake_build(lean_dir, "Epistemic")
        except EpistemicError as build_err:
            if build_err.code == EPISTEMIC_KERNEL_FAILED and chapters_list:
                violations = _diagnose_history_violations(lean_dir, chapters_list, new_vocab)
                if violations:
                    summary = "; ".join(v.message for v in violations)
                    raise EpistemicError(
                        EPISTEMIC_VIOLATION,
                        f"Vocabulary sync invalidated approved chapter history ({len(violations)} violation(s)): {summary}",
                        exit_code=EXIT_VIOLATION,
                        details={
                            "violation_count": len(violations),
                            "violations": [v.to_dict() for v in violations],
                        },
                    ) from build_err
            raise

        updated_locks = build_lock_manifest(root, approved_chapters=chapters_list)
        write_locks(root, updated_locks)
    except BaseException:
        for path, data in snapshots.items():
            if not path.is_symlink():
                atomic_write_bytes(path, data)
        try:
            run_lake_build(lean_dir, "Epistemic")
        except EpistemicError:
            pass
        raise

    return {
        "campaign_dir": str(root),
        "synced": True,
        "actors_count": len(new_vocab.actors),
        "factions_count": len(new_vocab.factions),
        "secrets_count": len(new_vocab.secrets),
        "approved_chapters": chapters_list,
        "verified_events_count": sum(len(r.events) for r in approved_records),
        "locks_path": LOCKS_REL_PATH,
        "locked_files": sorted(updated_locks.files.keys()),
    }
