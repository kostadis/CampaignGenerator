"""Deterministic, Lean-4-verified session-prep queries (`summary_native epistemic query`)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_NOT_INITIALIZED,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_SYMLINK_FORBIDDEN,
    EPISTEMIC_UNAPPROVED_CHAPTERS,
    EPISTEMIC_VIOLATION,
    EPISTEMIC_VOCAB_UNKNOWN,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.lean_runner import (
    eval_ephemeral_preview_snapshot,
    eval_epistemic_snapshot,
    resolve_lake_binary,
)
from pipelines.summary_native.epistemic.locks import (
    assert_no_symlinks_under_epistemic,
    chapter_json_rel_path,
    read_locks,
    safe_campaign_path,
    verify_locks,
)
from pipelines.summary_native.epistemic.models import (
    ChapterRecord,
    ClassifiedDeception,
    DeceptionSnapshot,
    EvaluatedLedgerState,
    FactionSecretRollup,
    KnowEntry,
    QueryResult,
    SecretSpec,
    VocabManifest,
)
from pipelines.summary_native.epistemic.service import (
    check_epistemic_ledger,
    verify_ledger_projections,
)
from pipelines.summary_native.epistemic.transpile import validate_chapter_record
from pipelines.summary_native.epistemic.vocab import (
    SECRETS_REL_PATH,
    load_campaign_vocab,
)

_CHAPTER_FILE_RE = re.compile(r"^ch(\d+)\.json$")
_MAX_INLINE_UNAWARE_ACTORS = 25


def validate_query_mode_selection(
    *,
    secret: str | None = None,
    actor: str | None = None,
    faction: str | None = None,
    matrix: bool = False,
) -> tuple[str, str | None]:
    """Enforce Principle X: exactly one explicit query mode flag must be selected."""
    selected_count = (
        (1 if secret is not None else 0)
        + (1 if actor is not None else 0)
        + (1 if faction is not None else 0)
        + (1 if matrix else 0)
    )
    if selected_count != 1:
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            "Specify exactly one query mode: --secret <id>, --actor <name>, --faction <name>, or --matrix.",
            exit_code=EXIT_USAGE,
        )
    if secret is not None:
        cleaned = secret.strip()
        if not cleaned:
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                "--secret requires a non-empty secret ID.",
                exit_code=EXIT_USAGE,
            )
        return "secret", cleaned
    if actor is not None:
        cleaned = actor.strip()
        if not cleaned:
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                "--actor requires a non-empty actor name or alias.",
                exit_code=EXIT_USAGE,
            )
        return "actor", cleaned
    if faction is not None:
        cleaned = faction.strip()
        if not cleaned:
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                "--faction requires a non-empty faction name or alias.",
                exit_code=EXIT_USAGE,
            )
        return "faction", cleaned
    return "matrix", None


def _scan_chapters_dir(root: Path) -> tuple[dict[int, Path], list[str]]:
    chapters_dir = safe_campaign_path(
        root,
        "docs/epistemic/chapters",
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    if not chapters_dir.exists():
        return {}, []
    if not chapters_dir.is_dir():
        return {}, ["docs/epistemic/chapters"]

    chapter_files: dict[int, Path] = {}
    unexpected_files: list[str] = []
    for entry in sorted(chapters_dir.iterdir(), key=lambda p: p.name):
        rel = entry.relative_to(root).as_posix()
        if not entry.is_file():
            unexpected_files.append(rel)
            continue
        match = _CHAPTER_FILE_RE.match(entry.name)
        if not match:
            unexpected_files.append(rel)
            continue
        ch_num = int(match.group(1))
        if ch_num < 1 or entry.name != f"ch{ch_num:03d}.json":
            unexpected_files.append(rel)
            continue
        chapter_files[ch_num] = entry
    return chapter_files, unexpected_files


def _parse_chapter_events_file(
    path: Path,
    *,
    expected_chapter: int,
    vocab: VocabManifest,
    source_label: str,
) -> ChapterRecord:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Unreadable chapter record {source_label}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "chapter": expected_chapter},
        ) from exc
    return validate_chapter_record(
        raw_text,
        expected_chapter=expected_chapter,
        vocab=vocab,
        source_label=source_label,
    )


def _classify_deceptions(
    raw_deceptions: tuple[DeceptionSnapshot, ...],
    know_entries: tuple[KnowEntry, ...],
    dead_actors: tuple[str, ...],
) -> tuple[ClassifiedDeception, ...]:
    known_pairs = {(entry.actor, entry.secret) for entry in know_entries}
    dead_set = set(dead_actors)
    return tuple(
        ClassifiedDeception(
            listener=dec.listener,
            listener_dead=(dec.listener in dead_set),
            secret=dec.secret,
            speaker=dec.speaker,
            chapter=dec.chapter,
            scene=dec.scene,
            claim=dec.claim,
            status="superseded" if (dec.listener, dec.secret) in known_pairs else "active",
        )
        for dec in raw_deceptions
    )


def _validate_query_target_in_vocab(
    mode: str | None,
    target: str | None,
    vocab: VocabManifest,
) -> None:
    """Fail fast on out-of-vocabulary query targets before spawning Lean `#eval`."""
    if mode is None or target is None:
        return
    if mode == "secret" and vocab.resolve_secret(target) is None:
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Unknown secret {target!r} (not declared in {SECRETS_REL_PATH}).",
            exit_code=EXIT_USAGE,
            details={
                "secret": target,
                "available_secrets": [s.id for s in vocab.secrets],
            },
        )
    if mode == "actor" and vocab.resolve_actor(target) is None:
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Unknown actor {target!r} (not in closed vocabulary).",
            exit_code=EXIT_USAGE,
            details={"actor": target},
        )
    if mode == "faction" and vocab.resolve_faction(target) is None:
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Unknown faction {target!r} (not in closed vocabulary).",
            exit_code=EXIT_USAGE,
            details={
                "faction": target,
                "available_factions": [f.canonical for f in vocab.factions],
            },
        )


def load_evaluated_ledger_state(
    campaign_dir: Path,
    *,
    allow_unapproved: bool = False,
    mode: str | None = None,
    target: str | None = None,
) -> tuple[EvaluatedLedgerState, VocabManifest]:
    """Load and evaluate epistemic state via Lean 4 (strict verified gate by default; ephemeral preview with `allow_unapproved`)."""
    raw_root = Path(campaign_dir).expanduser()
    if raw_root.is_symlink():
        raise EpistemicError(
            EPISTEMIC_SYMLINK_FORBIDDEN,
            f"Symlink refused on campaign root: {campaign_dir}",
            exit_code=EXIT_USAGE,
            details={"campaign_dir": str(campaign_dir)},
        )
    root = raw_root.resolve()
    assert_no_symlinks_under_epistemic(
        root,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )

    if not allow_unapproved:
        lock_manifest = read_locks(root)
        chapter_files, unexpected_files = _scan_chapters_dir(root)
        approved_set = set(lock_manifest.approved_chapters)
        unapproved = sorted(ch for ch in chapter_files if ch not in approved_set)
        if unapproved or unexpected_files:
            reasons: list[str] = []
            if unapproved:
                ch_labels = ", ".join(f"{ch} (ch{ch:03d}.json)" for ch in unapproved)
                approve_hint = " && ".join(
                    f"cg summary_native epistemic approve --chapter {ch}"
                    for ch in unapproved
                )
                reasons.append(
                    f"unapproved chapter draft(s) present on disk: {ch_labels}. "
                    f"Approve with `{approve_hint}`"
                )
            if unexpected_files:
                reasons.append(
                    f"unexpected artifact(s) under docs/epistemic/chapters: {', '.join(unexpected_files)}"
                )
            raise EpistemicError(
                EPISTEMIC_UNAPPROVED_CHAPTERS,
                "Refusing canon epistemic query while workspace has unapproved chapter artifacts ("
                + "; ".join(reasons)
                + "), or pass `--allow-unapproved` for an unverified preview.",
                exit_code=EXIT_VIOLATION,
                details={
                    "approved_chapters": list(lock_manifest.approved_chapters),
                    "unapproved_chapters": unapproved,
                    "unexpected_files": unexpected_files,
                },
            )

        check_epistemic_ledger(root)
        vocab, _ = verify_ledger_projections(root, lock_manifest)
        _validate_query_target_in_vocab(mode, target, vocab)
        lean_dir = safe_campaign_path(root, "docs/epistemic/lean", allow_missing=False)
        dead_actors, know_entries, raw_deceptions, violations = eval_epistemic_snapshot(
            lean_dir,
            chapters=lock_manifest.approved_chapters,
            vocab=vocab,
            build=False,
        )
        if violations:  # pragma: no cover - guarded by `history_consistent` proof in `check_epistemic_ledger`
            summary = "; ".join(v.message for v in violations)
            raise EpistemicError(
                EPISTEMIC_VIOLATION,
                f"Ledger failed continuity verification: {summary}",
                exit_code=EXIT_VIOLATION,
                details={"violations": [v.to_dict() for v in violations]},
            )
        classified = _classify_deceptions(raw_deceptions, know_entries, dead_actors)
        return (
            EvaluatedLedgerState(
                verified=True,
                allow_unapproved=False,
                approved_chapters=lock_manifest.approved_chapters,
                evaluated_chapters=lock_manifest.approved_chapters,
                unapproved_chapters=(),
                drift_warnings=(),
                violations=(),
                dead_actors=dead_actors,
                knows=know_entries,
                deceptions=classified,
            ),
            vocab,
        )

    # `--allow-unapproved` preview path: strictly read-only over `<campaign-dir>`.
    resolve_lake_binary()
    secrets_file = safe_campaign_path(
        root,
        SECRETS_REL_PATH,
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    if not secrets_file.is_file():
        raise EpistemicError(
            EPISTEMIC_NOT_INITIALIZED,
            f"Epistemic ledger is not initialized ({SECRETS_REL_PATH} not found). Run `summary_native epistemic init` first.",
            exit_code=EXIT_USAGE,
            details={"secrets_path": SECRETS_REL_PATH},
        )

    live_vocab = load_campaign_vocab(root)
    drift_warnings: list[str] = []
    approved_chapters: tuple[int, ...] = ()
    try:
        lock_manifest = read_locks(root)
        approved_chapters = lock_manifest.approved_chapters
        try:
            verify_locks(root, lock_manifest)
            locked_vocab, _ = verify_ledger_projections(root, lock_manifest)
            if locked_vocab.to_dict() != live_vocab.to_dict():
                drift_warnings.append(
                    "Live campaign vocabulary (entity_registry.yaml / party.yaml / planning.yaml / secrets.yaml) "
                    "differs from locked docs/epistemic/vocab.json (run `cg summary_native epistemic init --sync` to refresh locks)."
                )
        except EpistemicError as lock_exc:
            if lock_exc.code == EPISTEMIC_SYMLINK_FORBIDDEN:
                raise
            drift_warnings.append(f"[{lock_exc.code}] {lock_exc.message}")
    except EpistemicError as read_exc:
        if read_exc.code == EPISTEMIC_SYMLINK_FORBIDDEN:
            raise
        drift_warnings.append(f"[{read_exc.code}] {read_exc.message}")

    chapter_files, unexpected_files = _scan_chapters_dir(root)
    if unexpected_files:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Unexpected non-chapter artifact(s) under docs/epistemic/chapters: {', '.join(unexpected_files)}",
            exit_code=EXIT_USAGE,
            details={"unexpected_files": unexpected_files},
        )

    chapter_records = [
        _parse_chapter_events_file(
            path,
            expected_chapter=ch,
            vocab=live_vocab,
            source_label=chapter_json_rel_path(ch),
        )
        for ch, path in sorted(chapter_files.items())
    ]
    evaluated_chapters = tuple(sorted(chapter_files.keys()))
    unapproved_chapters = tuple(sorted(set(evaluated_chapters) - set(approved_chapters)))
    _validate_query_target_in_vocab(mode, target, live_vocab)

    dead_actors, know_entries, raw_deceptions, violations = eval_ephemeral_preview_snapshot(
        vocab=live_vocab,
        chapter_records=chapter_records,
    )
    classified = _classify_deceptions(raw_deceptions, know_entries, dead_actors)
    return (
        EvaluatedLedgerState(
            verified=False,
            allow_unapproved=True,
            approved_chapters=approved_chapters,
            evaluated_chapters=evaluated_chapters,
            unapproved_chapters=unapproved_chapters,
            drift_warnings=tuple(drift_warnings),
            violations=violations,
            dead_actors=dead_actors,
            knows=know_entries,
            deceptions=classified,
        ),
        live_vocab,
    )


class _LedgerIndexes:
    """Pre-indexed deterministic lookup tables over `(EvaluatedLedgerState, VocabManifest)`."""

    def __init__(self, state: EvaluatedLedgerState, vocab: VocabManifest) -> None:
        self.state = state
        self.vocab = vocab
        self.dead_set: set[str] = set(state.dead_actors)
        self.secret_by_id: dict[str, SecretSpec] = {spec.id: spec for spec in vocab.secrets}

        actor_factions: dict[str, list[str]] = {entry.canonical: [] for entry in vocab.actors}
        for fac in vocab.factions:
            for member in vocab.faction_members.get(fac.canonical, ()):
                actor_factions.setdefault(member, []).append(fac.canonical)
        self.actor_factions: dict[str, tuple[str, ...]] = {
            actor: tuple(facs)
            for actor, facs in actor_factions.items()
        }

        self.know_by_pair: dict[tuple[str, str], KnowEntry] = {}
        self.knows_by_secret: dict[str, list[KnowEntry]] = {spec.id: [] for spec in vocab.secrets}
        self.knows_by_actor: dict[str, list[KnowEntry]] = {entry.canonical: [] for entry in vocab.actors}
        for k in state.knows:
            self.know_by_pair[(k.actor, k.secret)] = k
            self.knows_by_secret.setdefault(k.secret, []).append(k)
            self.knows_by_actor.setdefault(k.actor, []).append(k)

        self.deceptions_by_secret: dict[str, list[ClassifiedDeception]] = {
            spec.id: [] for spec in vocab.secrets
        }
        self.deceptions_by_listener: dict[str, list[ClassifiedDeception]] = {
            entry.canonical: [] for entry in vocab.actors
        }
        for dec in state.deceptions:
            self.deceptions_by_secret.setdefault(dec.secret, []).append(dec)
            self.deceptions_by_listener.setdefault(dec.listener, []).append(dec)


def build_faction_secret_rollup(
    faction_name: str,
    secret_id: str,
    idx: _LedgerIndexes,
) -> FactionSecretRollup:
    """Compute one faction's knowledge, active/superseded deception, and asymmetry rollup for `secret_id`."""
    members = idx.vocab.faction_members.get(faction_name, ())
    member_set = set(members)
    total_members = len(members)

    knowers = tuple(
        entry
        for entry in idx.knows_by_secret.get(secret_id, ())
        if entry.actor in member_set
    )
    knowing_set = {entry.actor for entry in knowers}
    unaware_members = tuple(m for m in members if m not in knowing_set)

    secret_deceptions = idx.deceptions_by_secret.get(secret_id, ())
    actively_deceived = tuple(
        dec for dec in secret_deceptions if dec.status == "active" and dec.listener in member_set
    )
    superseded_deceived = tuple(
        dec for dec in secret_deceptions if dec.status == "superseded" and dec.listener in member_set
    )

    asymmetric = (0 < len(knowers) < total_members) or (len(actively_deceived) > 0)
    if total_members == 0:
        cell_status = "empty"
    elif len(knowers) == total_members:
        cell_status = "all"
    elif len(knowers) > 0:
        cell_status = "asymmetric"
    elif len(actively_deceived) > 0:
        cell_status = "deceived_only"
    else:
        cell_status = "none"

    return FactionSecretRollup(
        faction=faction_name,
        secret=secret_id,
        total_members=total_members,
        knowers=knowers,
        actively_deceived=actively_deceived,
        superseded_deceived=superseded_deceived,
        unaware_members=unaware_members,
        asymmetric=asymmetric,
        cell_status=cell_status,
    )


def _format_preview_banner(state: EvaluatedLedgerState) -> list[str]:
    if not state.allow_unapproved:
        return []
    lines = [
        "WARNING: UNAPPROVED / UNVERIFIED PREVIEW (--allow-unapproved)",
        f"  Evaluated chapters: {list(state.evaluated_chapters)} "
        f"(approved: {list(state.approved_chapters)}; unapproved: {list(state.unapproved_chapters)})",
    ]
    notes: list[str] = [
        *state.drift_warnings,
        *(f"[VIOLATION] {v.message}" for v in state.violations),
    ]
    if notes:
        lines.append("  Lock/continuity notes:")
        for note in notes:
            lines.append(f"    - {note}")
    else:
        lines.append("  Lock/continuity notes: 0 continuity violations across preview chapters")
    lines.append("")
    return lines


def _format_ledger_status_line(state: EvaluatedLedgerState) -> str:
    if state.verified:
        return f"Ledger Status: VERIFIED (approved chapters: {list(state.approved_chapters)})"
    return (
        f"Ledger Status: UNVERIFIED PREVIEW "
        f"(evaluated: {list(state.evaluated_chapters)}; unapproved: {list(state.unapproved_chapters)})"
    )


def _actor_label(name: str, is_dead: bool) -> str:
    return f"{name} [DEAD]" if is_dead else name


_UNICODE_LINE_BREAK_RE = re.compile(r"\r\n|[\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029]")
_PIPE_ESCAPE_RE = re.compile(r"(\\*)\|")


def _md_cell(text: str) -> str:
    collapsed = _UNICODE_LINE_BREAK_RE.sub(" ", text)
    return _PIPE_ESCAPE_RE.sub(
        lambda m: ("\\" if len(m.group(1)) % 2 == 0 else "") + m.group(0),
        collapsed,
    )


def _format_matrix_cell(rollup: FactionSecretRollup) -> str:
    m = rollup.total_members
    if rollup.cell_status == "empty":
        return "0/0"
    if rollup.cell_status == "all":
        return f"ALL ({m}/{m})"
    if rollup.cell_status == "none":
        return f"0/{m}"
    if rollup.cell_status == "deceived_only":
        victims = list(
            dict.fromkeys(
                f"!{_actor_label(d.listener, d.listener_dead)}"
                for d in rollup.actively_deceived
            )
        )
        return f"LIE 0/{m} ({', '.join(victims)})"
    knower_tags = [f"+{_actor_label(k.actor, k.actor_dead)}" for k in rollup.knowers]
    lie_tags = list(
        dict.fromkeys(
            f"!{_actor_label(d.listener, d.listener_dead)}"
            for d in rollup.actively_deceived
        )
    )
    return f"ASYM {len(rollup.knowers)}/{m} ({', '.join([*knower_tags, *lie_tags])})"


def _build_secret_query(secret_query: str, idx: _LedgerIndexes) -> QueryResult:
    spec = idx.vocab.resolve_secret(secret_query)
    if spec is None:
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Unknown secret {secret_query!r} (not declared in {SECRETS_REL_PATH}).",
            exit_code=EXIT_USAGE,
            details={
                "secret": secret_query,
                "available_secrets": [s.id for s in idx.vocab.secrets],
            },
        )

    knowers = idx.knows_by_secret.get(spec.id, [])
    knowing_set = {k.actor for k in knowers}
    unaffiliated_knowers = [k for k in knowers if not idx.actor_factions.get(k.actor)]

    secret_deceptions = idx.deceptions_by_secret.get(spec.id, [])
    active_deceptions = [d for d in secret_deceptions if d.status == "active"]
    superseded_deceptions = [d for d in secret_deceptions if d.status == "superseded"]

    faction_rollups = [
        build_faction_secret_rollup(fac.canonical, spec.id, idx)
        for fac in idx.vocab.factions
    ]
    unaware_factions = [
        r.faction
        for r in faction_rollups
        if r.total_members > 0 and len(r.knowers) == 0
    ]
    unaware_actors = [
        entry.canonical
        for entry in idx.vocab.actors
        if entry.canonical not in knowing_set
    ]
    unaware_unaffiliated = [
        actor
        for actor in unaware_actors
        if not idx.actor_factions.get(actor)
    ]

    lines = _format_preview_banner(idx.state)
    lines.extend(
        [
            f"Secret: {spec.id}",
            f"Summary: {spec.summary}",
            (
                "Direct Discovery: allowed"
                if spec.allow_direct_discovery
                else "Direct Discovery: forbidden (causal chain required)"
            ),
            _format_ledger_status_line(idx.state),
            "",
            f"Knowers ({len(knowers)} unique):",
        ]
    )
    if not knowers:
        lines.append("  (nobody knows this secret yet)")
    else:
        for r in faction_rollups:
            if r.knowers:
                lines.append(f"  [{r.faction} — {len(r.knowers)}/{r.total_members}]")
                for k in r.knowers:
                    lines.append(
                        f"    - {_actor_label(k.actor, k.actor_dead)} ({k.format_provenance()})"
                    )
        if unaffiliated_knowers:
            lines.append(f"  [Unaffiliated — {len(unaffiliated_knowers)}]")
            for k in unaffiliated_knowers:
                lines.append(
                    f"    - {_actor_label(k.actor, k.actor_dead)} ({k.format_provenance()})"
                )

    lines.extend(["", f"Active Deceptions ({len(active_deceptions)}):"])
    if active_deceptions:
        for d in active_deceptions:
            claim_lit = json.dumps(d.claim, ensure_ascii=False)
            lines.append(
                f"  - {_actor_label(d.listener, d.listener_dead)} <- lied to by {d.speaker} "
                f"[ch{d.chapter:03d} {d.scene}]: {claim_lit}"
            )
    else:
        lines.append("  (none)")

    lines.extend(["", f"Superseded Deceptions ({len(superseded_deceptions)}):"])
    if superseded_deceptions:
        for d in superseded_deceptions:
            claim_lit = json.dumps(d.claim, ensure_ascii=False)
            truth_entry = idx.know_by_pair.get((d.listener, spec.id))
            truth_note = (
                f"learned truth via {truth_entry.format_provenance()}"
                if truth_entry is not None
                else "knows truth"
            )
            lines.append(
                f"  - {_actor_label(d.listener, d.listener_dead)} <- lied to by {d.speaker} "
                f"[ch{d.chapter:03d} {d.scene}]: {claim_lit} (superseded: {truth_note})"
            )
    else:
        lines.append("  (none)")

    lines.extend(["", "Faction Asymmetries & Unaware Rollup:"])
    if faction_rollups:
        for r in faction_rollups:
            if r.cell_status == "empty":
                lines.append(f"  - {r.faction}: 0/0 (no declared members)")
            elif r.cell_status == "all":
                lines.append(f"  - {r.faction}: {r.total_members}/{r.total_members} know [UNIFORM]")
            elif r.asymmetric:
                unaware_lbl = (
                    ", ".join(_actor_label(u, u in idx.dead_set) for u in r.unaware_members)
                    if r.unaware_members
                    else "(none)"
                )
                lie_note = (
                    f"; active lies: {len(r.actively_deceived)}"
                    if r.actively_deceived
                    else ""
                )
                lines.append(
                    f"  - {r.faction}: {len(r.knowers)}/{r.total_members} know [ASYMMETRIC{lie_note}] "
                    f"— unaware: {unaware_lbl}"
                )
            else:
                unaware_lbl = ", ".join(_actor_label(u, u in idx.dead_set) for u in r.unaware_members)
                lines.append(f"  - {r.faction}: 0/{r.total_members} know [UNAWARE] — {unaware_lbl}")
    else:
        lines.append("  (no factions registered)")

    if unaware_unaffiliated:
        if len(unaware_unaffiliated) <= _MAX_INLINE_UNAWARE_ACTORS:
            sample = ", ".join(_actor_label(a, a in idx.dead_set) for a in unaware_unaffiliated)
            lines.append(f"  - Unaffiliated unaware ({len(unaware_unaffiliated)}): {sample}")
        else:
            shown = ", ".join(
                _actor_label(a, a in idx.dead_set)
                for a in unaware_unaffiliated[:20]
            )
            extra = len(unaware_unaffiliated) - 20
            lines.append(
                f"  - Unaffiliated unaware ({len(unaware_unaffiliated)}): {shown} (+{extra} more; see --json)"
            )

    rendered = "\n".join(lines)
    payload: dict[str, Any] = {
        "secret": spec.to_dict(),
        "knowers_count": len(knowers),
        "knowers": [k.to_dict() for k in knowers],
        "unaffiliated_knowers": [k.to_dict() for k in unaffiliated_knowers],
        "active_deceptions": [d.to_dict() for d in active_deceptions],
        "superseded_deceptions": [d.to_dict() for d in superseded_deceptions],
        "factions": [r.to_dict() for r in faction_rollups],
        "unaware_factions": unaware_factions,
        "unaware_actors": unaware_actors,
        "rendered": rendered,
    }
    return QueryResult(
        mode="secret",
        target=spec.id,
        verified=idx.state.verified,
        allow_unapproved=idx.state.allow_unapproved,
        approved_chapters=idx.state.approved_chapters,
        evaluated_chapters=idx.state.evaluated_chapters,
        unapproved_chapters=idx.state.unapproved_chapters,
        drift_warnings=idx.state.drift_warnings,
        violations=idx.state.violations,
        payload=payload,
    )


def _build_actor_query(actor_query: str, idx: _LedgerIndexes) -> QueryResult:
    actor_entry = idx.vocab.resolve_actor(actor_query)
    if actor_entry is None:
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Unknown actor {actor_query!r} (not in closed vocabulary).",
            exit_code=EXIT_USAGE,
            details={"actor": actor_query},
        )

    canonical = actor_entry.canonical
    is_dead = canonical in idx.dead_set
    life_status = "dead" if is_dead else "alive"
    factions = list(idx.actor_factions.get(canonical, ()))

    known_entries = idx.knows_by_actor.get(canonical, [])
    known_ids = {k.secret for k in known_entries}
    actor_deceptions = idx.deceptions_by_listener.get(canonical, [])
    active_deceptions = [d for d in actor_deceptions if d.status == "active"]
    superseded_deceptions = [d for d in actor_deceptions if d.status == "superseded"]
    unknown_specs = [spec for spec in idx.vocab.secrets if spec.id not in known_ids]

    lines = _format_preview_banner(idx.state)
    lines.append(f"Actor: {canonical}")
    if actor_entry.aliases:
        lines.append(f"Aliases: {', '.join(actor_entry.aliases)}")
    lines.extend(
        [
            f"Life Status: {'DEAD [DEAD]' if is_dead else 'ALIVE'}",
            f"Factions: {', '.join(factions) if factions else '(unaffiliated)'}",
            _format_ledger_status_line(idx.state),
            "",
            f"Known Secrets ({len(known_entries)}):",
        ]
    )
    if known_entries:
        for k in known_entries:
            sec_summary = idx.secret_by_id[k.secret].summary
            lines.append(f"  - {k.secret} ({k.format_provenance()}): {sec_summary}")
    else:
        lines.append("  (none)")

    lines.extend(["", f"Active False Beliefs / Deceptions ({len(active_deceptions)}):"])
    if active_deceptions:
        for d in active_deceptions:
            claim_lit = json.dumps(d.claim, ensure_ascii=False)
            lines.append(
                f"  - {d.secret} <- lied to by {d.speaker} [ch{d.chapter:03d} {d.scene}]: {claim_lit}"
            )
    else:
        lines.append("  (none)")

    lines.extend(["", f"Superseded Deceptions ({len(superseded_deceptions)}):"])
    if superseded_deceptions:
        for d in superseded_deceptions:
            claim_lit = json.dumps(d.claim, ensure_ascii=False)
            truth_entry = idx.know_by_pair.get((canonical, d.secret))
            truth_note = (
                f"learned truth via {truth_entry.format_provenance()}"
                if truth_entry is not None
                else "knows truth"
            )
            lines.append(
                f"  - {d.secret} <- lied to by {d.speaker} [ch{d.chapter:03d} {d.scene}]: "
                f"{claim_lit} (superseded: {truth_note})"
            )
    else:
        lines.append("  (none)")

    lines.extend(["", f"Unknown Secrets ({len(unknown_specs)}):"])
    if not idx.vocab.secrets:
        lines.append("  (no tracked secrets in docs/epistemic/secrets.yaml)")
    elif unknown_specs:
        for spec in unknown_specs:
            lines.append(f"  - {spec.id}: {spec.summary}")
    else:
        lines.append("  (none — actor knows all tracked secrets)")

    rendered = "\n".join(lines)
    payload: dict[str, Any] = {
        "actor": actor_entry.to_dict(),
        "life_status": life_status,
        "dead": is_dead,
        "factions": factions,
        "known_secrets": [
            {**k.to_dict(), "summary": idx.secret_by_id[k.secret].summary}
            for k in known_entries
        ],
        "active_deceptions": [d.to_dict() for d in active_deceptions],
        "superseded_deceptions": [d.to_dict() for d in superseded_deceptions],
        "unknown_secrets": [spec.to_dict() for spec in unknown_specs],
        "rendered": rendered,
    }
    return QueryResult(
        mode="actor",
        target=canonical,
        verified=idx.state.verified,
        allow_unapproved=idx.state.allow_unapproved,
        approved_chapters=idx.state.approved_chapters,
        evaluated_chapters=idx.state.evaluated_chapters,
        unapproved_chapters=idx.state.unapproved_chapters,
        drift_warnings=idx.state.drift_warnings,
        violations=idx.state.violations,
        payload=payload,
    )


def _build_faction_query(faction_query: str, idx: _LedgerIndexes) -> QueryResult:
    fac_entry = idx.vocab.resolve_faction(faction_query)
    if fac_entry is None:
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Unknown faction {faction_query!r} (not in closed vocabulary).",
            exit_code=EXIT_USAGE,
            details={
                "faction": faction_query,
                "available_factions": [f.canonical for f in idx.vocab.factions],
            },
        )

    canonical = fac_entry.canonical
    members = idx.vocab.faction_members.get(canonical, ())
    member_dicts = [
        {
            "actor": member,
            "dead": (member in idx.dead_set),
            "life_status": "dead" if member in idx.dead_set else "alive",
        }
        for member in members
    ]
    rollups = [
        build_faction_secret_rollup(canonical, spec.id, idx)
        for spec in idx.vocab.secrets
    ]
    asymmetries = [r for r in rollups if r.asymmetric]
    uniformly_known = [r for r in rollups if r.cell_status == "all"]
    unknown_secrets = [r for r in rollups if r.cell_status == "none"]

    lines = _format_preview_banner(idx.state)
    lines.append(f"Faction: {canonical} ({len(members)} member(s))")
    if fac_entry.aliases:
        lines.append(f"Aliases: {', '.join(fac_entry.aliases)}")
    lines.extend(
        [
            _format_ledger_status_line(idx.state),
            "",
            f"Members ({len(members)}):",
        ]
    )
    if members:
        for member in members:
            lines.append(f"  - {_actor_label(member, member in idx.dead_set)}")
    else:
        lines.append("  (0/0 — no declared members in config/party.yaml or secrets.yaml faction_members)")

    lines.append("")
    if not idx.vocab.secrets:
        lines.append("Tracked Secrets: (no tracked secrets in docs/epistemic/secrets.yaml)")
    elif not members:
        lines.append(
            f"Knowledge Rollup: 0/0 across {len(idx.vocab.secrets)} tracked secret(s) "
            f"(no declared members for {canonical})"
        )
    else:
        lines.append(f"Internal Faction Asymmetries ({len(asymmetries)}):")
        if asymmetries:
            for r in asymmetries:
                sec_summary = idx.secret_by_id[r.secret].summary
                lines.append(f"  - {r.secret} ({len(r.knowers)}/{r.total_members} know): {sec_summary}")
                know_lbl = (
                    ", ".join(
                        f"{_actor_label(k.actor, k.actor_dead)} ({k.format_provenance()})"
                        for k in r.knowers
                    )
                    if r.knowers
                    else "(none)"
                )
                lines.append(f"      Knowers: {know_lbl}")
                if r.actively_deceived:
                    for d in r.actively_deceived:
                        claim_lit = json.dumps(d.claim, ensure_ascii=False)
                        lines.append(
                            f"      Active Deception: {_actor_label(d.listener, d.listener_dead)} "
                            f"<- lied to by {d.speaker} [ch{d.chapter:03d} {d.scene}]: {claim_lit}"
                        )
                unaware_lbl = (
                    ", ".join(_actor_label(u, u in idx.dead_set) for u in r.unaware_members)
                    if r.unaware_members
                    else "(none)"
                )
                lines.append(f"      Unaware: {unaware_lbl}")
        else:
            lines.append("  (none)")

        lines.extend(["", f"Uniformly Known Secrets ({len(uniformly_known)}):"])
        if uniformly_known:
            for r in uniformly_known:
                know_lbl = ", ".join(
                    f"{_actor_label(k.actor, k.actor_dead)} ({k.format_provenance()})"
                    for k in r.knowers
                )
                lines.append(f"  - {r.secret} ({len(r.knowers)}/{r.total_members}): {know_lbl}")
        else:
            lines.append("  (none)")

        lines.extend(["", f"Completely Unknown Secrets ({len(unknown_secrets)}):"])
        if unknown_secrets:
            for r in unknown_secrets:
                lines.append(
                    f"  - {r.secret} (0/{r.total_members}): {idx.secret_by_id[r.secret].summary}"
                )
        else:
            lines.append("  (none)")

    rendered = "\n".join(lines)
    payload: dict[str, Any] = {
        "faction": fac_entry.to_dict(),
        "total_members": len(members),
        "members": member_dicts,
        "asymmetries": [
            {**r.to_dict(), "summary": idx.secret_by_id[r.secret].summary}
            for r in asymmetries
        ],
        "uniformly_known": [
            {**r.to_dict(), "summary": idx.secret_by_id[r.secret].summary}
            for r in uniformly_known
        ],
        "unknown_secrets": [
            {**r.to_dict(), "summary": idx.secret_by_id[r.secret].summary}
            for r in unknown_secrets
        ],
        "rollups": [r.to_dict() for r in rollups],
        "rendered": rendered,
    }
    return QueryResult(
        mode="faction",
        target=canonical,
        verified=idx.state.verified,
        allow_unapproved=idx.state.allow_unapproved,
        approved_chapters=idx.state.approved_chapters,
        evaluated_chapters=idx.state.evaluated_chapters,
        unapproved_chapters=idx.state.unapproved_chapters,
        drift_warnings=idx.state.drift_warnings,
        violations=idx.state.violations,
        payload=payload,
    )


def _build_matrix_query(idx: _LedgerIndexes) -> QueryResult:
    factions = list(idx.vocab.factions)
    secrets = list(idx.vocab.secrets)

    faction_meta = [
        {
            "faction": fac.canonical,
            "total_members": len(idx.vocab.faction_members.get(fac.canonical, ())),
            "members": list(idx.vocab.faction_members.get(fac.canonical, ())),
        }
        for fac in factions
    ]

    faction_matrix: list[dict[str, Any]] = []
    secret_rollups: list[dict[str, Any]] = []

    lines = _format_preview_banner(idx.state)
    lines.extend(
        [
            "# Epistemic Prep Matrix",
            _format_ledger_status_line(idx.state),
            "",
        ]
    )

    if not secrets:
        lines.append("No tracked secrets declared in `docs/epistemic/secrets.yaml`.")
    else:
        # Table 1: Secret x Faction Matrix
        lines.append("## Secret × Faction Matrix")
        fac_headers = [
            _md_cell(f"{fac.canonical} ({len(idx.vocab.faction_members.get(fac.canonical, ()))})")
            for fac in factions
        ]
        header_row = "| Secret | " + " | ".join(fac_headers) + " |"
        sep_row = "| --- | " + " | ".join("---" for _ in factions) + " |"
        lines.extend([header_row, sep_row])

        rollups_by_secret: dict[str, list[FactionSecretRollup]] = {}
        for spec in secrets:
            row_cells_dict: dict[str, Any] = {}
            md_cells: list[str] = [_md_cell(f"`{spec.id}`")]
            sec_fac_rollups: list[FactionSecretRollup] = []
            for fac in factions:
                rollup = build_faction_secret_rollup(fac.canonical, spec.id, idx)
                sec_fac_rollups.append(rollup)
                cell_text = _format_matrix_cell(rollup)
                row_cells_dict[fac.canonical] = {
                    **rollup.to_dict(),
                    "cell_text": cell_text,
                }
                md_cells.append(_md_cell(cell_text))
            rollups_by_secret[spec.id] = sec_fac_rollups
            faction_matrix.append({"secret": spec.id, "cells": row_cells_dict})
            lines.append("| " + " | ".join(md_cells) + " |")

        # Table 2: Secret x Knowers & Active Deceptions (includes unaffiliated actors)
        lines.extend(
            [
                "",
                "## Secret × Knowers & Active Deceptions",
                "| Secret | Knowers | Active Deceptions | Unaware Factions |",
                "| --- | --- | --- | --- |",
            ]
        )
        for spec in secrets:
            knowers = idx.knows_by_secret.get(spec.id, [])
            unaffiliated_knowers = [k for k in knowers if not idx.actor_factions.get(k.actor)]
            sec_deceptions = idx.deceptions_by_secret.get(spec.id, [])
            active_deceptions = [d for d in sec_deceptions if d.status == "active"]
            superseded_deceptions = [d for d in sec_deceptions if d.status == "superseded"]
            sec_fac_rollups = rollups_by_secret[spec.id]

            unaware_facs = [
                r.faction
                for r in sec_fac_rollups
                if r.total_members > 0 and len(r.knowers) == 0
            ]
            if knowers:
                knower_parts: list[str] = []
                for k in knowers:
                    tag = " [unaffiliated]" if not idx.actor_factions.get(k.actor) else ""
                    knower_parts.append(
                        f"{_actor_label(k.actor, k.actor_dead)}{tag} ({k.format_provenance()})"
                    )
                knowers_cell = "; ".join(knower_parts)
            else:
                knowers_cell = "(none)"

            if active_deceptions:
                dec_parts = [
                    f"{_actor_label(d.listener, d.listener_dead)} <- {d.speaker} "
                    f"[ch{d.chapter:03d} {d.scene}]: {json.dumps(d.claim, ensure_ascii=False)}"
                    for d in active_deceptions
                ]
                dec_cell = "; ".join(dec_parts)
            else:
                dec_cell = "(none)"

            if unaware_facs:
                unaware_parts = []
                for r in sec_fac_rollups:
                    if r.total_members > 0 and len(r.knowers) == 0:
                        suffix = " (LIE)" if r.cell_status == "deceived_only" else ""
                        unaware_parts.append(f"{r.faction} (0/{r.total_members}){suffix}")
                unaware_cell = ", ".join(unaware_parts)
            else:
                unaware_cell = "(none)"

            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_cell(f"`{spec.id}`"),
                        _md_cell(knowers_cell),
                        _md_cell(dec_cell),
                        _md_cell(unaware_cell),
                    ]
                )
                + " |"
            )

            secret_rollups.append(
                {
                    "secret": spec.id,
                    "summary": spec.summary,
                    "knowers_count": len(knowers),
                    "knowers": [k.to_dict() for k in knowers],
                    "unaffiliated_knowers": [k.to_dict() for k in unaffiliated_knowers],
                    "active_deceptions": [d.to_dict() for d in active_deceptions],
                    "superseded_deceptions": [d.to_dict() for d in superseded_deceptions],
                    "unaware_factions": unaware_facs,
                }
            )

    rendered = "\n".join(lines)
    payload: dict[str, Any] = {
        "factions": faction_meta,
        "secrets": [spec.to_dict() for spec in secrets],
        "faction_matrix": faction_matrix,
        "secret_rollups": secret_rollups,
        "rendered": rendered,
    }
    return QueryResult(
        mode="matrix",
        target=None,
        verified=idx.state.verified,
        allow_unapproved=idx.state.allow_unapproved,
        approved_chapters=idx.state.approved_chapters,
        evaluated_chapters=idx.state.evaluated_chapters,
        unapproved_chapters=idx.state.unapproved_chapters,
        drift_warnings=idx.state.drift_warnings,
        violations=idx.state.violations,
        payload=payload,
    )


def query_epistemic_ledger(
    campaign_dir: Path,
    *,
    secret: str | None = None,
    actor: str | None = None,
    faction: str | None = None,
    matrix: bool = False,
    allow_unapproved: bool = False,
) -> QueryResult:
    """Execute a verified (or explicit `--allow-unapproved` preview) epistemic prep query."""
    mode, target_arg = validate_query_mode_selection(
        secret=secret,
        actor=actor,
        faction=faction,
        matrix=matrix,
    )
    state, vocab = load_evaluated_ledger_state(
        campaign_dir,
        allow_unapproved=allow_unapproved,
        mode=mode,
        target=target_arg,
    )
    idx = _LedgerIndexes(state, vocab)
    if mode == "secret":
        assert target_arg is not None
        return _build_secret_query(target_arg, idx)
    if mode == "actor":
        assert target_arg is not None
        return _build_actor_query(target_arg, idx)
    if mode == "faction":
        assert target_arg is not None
        return _build_faction_query(target_arg, idx)
    return _build_matrix_query(idx)
