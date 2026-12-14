"""Record GM review decisions into <campaign-dir>/docs/identity/identity_rulings.yaml (US4).

Deterministic, idempotent, conflict-safe:
- Preserves all unrelated pre-existing rulings verbatim.
- Refuses conflicting rulings for an already-ruled question ID or
  (chapter, surface) pair unless ``--force`` is passed (recording ``supersedes``).
- Leaves ``discuss`` items pending without heuristic note parsing.
- Sets ``summary_rewrite_allowed: false`` whenever ``has_forward_leak`` is true.
- Never edits chapters, summaries, or ``docs/entity_registry.yaml``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from campaignlib.util import atomic_write_text

from .schema import CUSTOM_RELATIONS, IdentityRuling, PolicyRefusal, ValidationError


def _normalize_decisions(raw: Any) -> list[dict[str, Any]]:
    """Accept either review-pages read_results.py output or direct decisions JSON."""
    if isinstance(raw, list):
        entries = raw
    elif isinstance(raw, dict):
        if isinstance(raw.get("decisions"), list):
            entries = raw["decisions"]
        elif isinstance(raw.get("decisions"), dict):
            entries = [
                {"id": k, **(v if isinstance(v, dict) else {"decision": v})}
                for k, v in raw["decisions"].items()
            ]
        elif isinstance(raw.get("items"), list):
            entries = raw["items"]
        elif isinstance(raw.get("results"), list):
            entries = raw["results"]
        else:
            raise ValidationError(
                "Decisions JSON object must contain 'decisions', 'items', or 'results'"
            )
    else:
        raise ValidationError("Decisions JSON must be a list or object")

    out: list[dict[str, Any]] = []
    for idx, item in enumerate(entries):
        if not isinstance(item, dict):
            raise ValidationError(f"Decision row {idx}: expected object")
        item_id = item.get("id") or item.get("item_id")
        if not isinstance(item_id, str) or not item_id.strip():
            raise ValidationError(f"Decision row {idx}: missing string 'id'")
        verdict = item.get("decision") or item.get("verdict") or item.get("status")
        pick = item.get("pick") or item.get("selected_pick")
        if verdict is None and pick is not None:
            verdict = "pick"
        if not isinstance(verdict, str) or not verdict.strip():
            raise ValidationError(f"Decision row {idx} ({item_id!r}): missing decision/verdict")
        out.append(
            {
                "id": item_id.strip(),
                "decision": verdict.strip().lower(),
                "pick": pick.strip() if isinstance(pick, str) and pick.strip() else None,
                "custom_candidate": item.get("custom_candidate"),
                "relation": item.get("relation"),
                "note": item.get("note"),
                "decided_at": item.get("decided_at"),
            }
        )
    return out


def _ruling_signature(r: dict[str, Any]) -> tuple[Any, ...]:
    return (r.get("status"), r.get("candidate"), r.get("relation"))


def run_record(
    *,
    campaign_dir: Path | str,
    decisions_path: Path | str,
    map_path: Path | str,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Import saved GM review decisions into ``docs/identity/identity_rulings.yaml``."""
    camp = Path(campaign_dir).expanduser().resolve()
    dpath = Path(decisions_path).expanduser().resolve()
    mpath = Path(map_path).expanduser().resolve()

    if not dpath.is_file():
        raise ValidationError(f"Decisions file not found: {dpath}")
    if not mpath.is_file():
        raise ValidationError(f"Review map file not found: {mpath}")

    try:
        raw_decisions = json.loads(dpath.read_text(encoding="utf-8"))
        review_map = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Malformed JSON input: {exc}") from exc

    if not isinstance(review_map, dict):
        raise ValidationError(f"Review map {mpath} must be a JSON object keyed by item ID")

    decisions = _normalize_decisions(raw_decisions)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    rulings_path = camp / "docs" / "identity" / "identity_rulings.yaml"
    existing_doc: dict[str, Any] = {"version": 1, "rulings": []}
    if rulings_path.is_file():
        loaded = yaml.safe_load(rulings_path.read_text(encoding="utf-8"))
        if loaded is not None:
            if not isinstance(loaded, dict) or not isinstance(loaded.get("rulings", []), list):
                raise ValidationError(f"Malformed existing rulings file: {rulings_path}")
            existing_doc = dict(loaded)
            existing_doc.setdefault("version", 1)
            existing_doc["rulings"] = list(loaded.get("rulings") or [])

    existing_rulings: list[dict[str, Any]] = existing_doc["rulings"]

    pending_discuss: list[dict[str, Any]] = []
    incoming: list[dict[str, Any]] = []

    for dec in decisions:
        item_id = dec["id"]
        if item_id not in review_map:
            raise ValidationError(
                f"Decision item {item_id!r} not found in review map {mpath}"
            )
        m = review_map[item_id]
        verdict = dec["decision"]
        note = dec.get("note")
        decided_at = dec.get("decided_at") or now_iso
        approve_meta = m.get("approve") or {}
        ev_chapters = list(approve_meta.get("evidence_chapters", []))
        has_fwd = bool(approve_meta.get("has_forward_leak", False))
        fwd_chs = list(approve_meta.get("forward_leak_chapters", []))
        canon_dep = bool(approve_meta.get("canon_note_dependent", False))

        if verdict == "discuss":
            pending_discuss.append(
                {
                    "id": item_id,
                    "question_id": m.get("question_id", item_id),
                    "chapter": m["chapter"],
                    "surface": m["surface"],
                    "note": note,
                }
            )
            continue

        if verdict == "approve":
            status = approve_meta.get("status", "ruled")
            candidate = approve_meta.get("candidate")
            relation = approve_meta.get("relation", "same_referent")
            decision_source = "review_pages"
        elif verdict == "reject":
            status = "rejected"
            candidate = None
            relation = "distinct_referents"
            decision_source = "review_pages"
        elif verdict == "pick":
            pick_label = dec.get("pick")
            picks_map = m.get("picks") or {}
            if not pick_label or pick_label not in picks_map:
                raise ValidationError(
                    f"Decision item {item_id!r}: unknown pick {pick_label!r}; "
                    f"valid picks: {sorted(picks_map)}"
                )
            p_act = picks_map[pick_label]
            status = p_act["status"]
            candidate = p_act.get("candidate")
            relation = p_act.get("relation", "unresolved")
            decision_source = "review_pages"
        elif verdict == "custom":
            custom_cand = dec.get("custom_candidate")
            if not isinstance(custom_cand, str) or not custom_cand.strip():
                raise ValidationError(
                    f"Decision item {item_id!r}: decision='custom' requires non-empty 'custom_candidate'"
                )
            rel = dec.get("relation") or "same_referent"
            if rel not in CUSTOM_RELATIONS:
                raise ValidationError(
                    f"Decision item {item_id!r}: custom 'relation' must be one of {CUSTOM_RELATIONS} (got {rel!r})"
                )
            status = "ruled"
            candidate = custom_cand.strip()
            relation = rel
            decision_source = "gm_custom"
        else:
            raise ValidationError(
                f"Decision item {item_id!r}: unsupported decision {verdict!r} "
                "(expected approve, reject, pick, custom, or discuss)"
            )

        ruling = IdentityRuling(
            id=m.get("question_id", item_id),
            chapter=int(m["chapter"]),
            surface=m["surface"],
            status=status,
            candidate=candidate,
            relation=relation,
            source_mode=m.get("source_mode", "summaries"),
            evidence_chapters=ev_chapters,
            has_forward_leak=has_fwd,
            forward_leak_chapters=fwd_chs,
            summary_rewrite_allowed=not has_fwd,
            canon_note_dependent=canon_dep,
            decision_source=decision_source,
            review_id=m.get("review_id"),
            decided_at=decided_at,
            note=note,
            supersedes=None,
        )
        incoming.append(ruling.to_dict())

    # Merge against existing rulings with conflict detection
    updated = [dict(r) for r in existing_rulings]
    conflicts: list[str] = []
    recorded_count = 0
    superseded_count = 0
    unchanged_count = 0

    for new_r in incoming:
        match_idx: int | None = None
        for i, old_r in enumerate(updated):
            same_id = old_r.get("id") == new_r["id"]
            same_mention = (
                int(old_r.get("chapter", -1)) == new_r["chapter"]
                and str(old_r.get("surface", "")).casefold() == new_r["surface"].casefold()
            )
            if same_id or same_mention:
                match_idx = i
                break

        if match_idx is None:
            updated.append(new_r)
            recorded_count += 1
            continue

        old_r = updated[match_idx]
        if _ruling_signature(old_r) == _ruling_signature(new_r):
            unchanged_count += 1
            continue

        if not force:
            conflicts.append(
                f"{new_r['id']} (Ch. {new_r['chapter']} {new_r['surface']!r}): "
                f"existing={_ruling_signature(old_r)} vs incoming={_ruling_signature(new_r)}"
            )
            continue

        new_r["supersedes"] = {
            "previous_status": old_r.get("status"),
            "previous_candidate": old_r.get("candidate"),
            "previous_relation": old_r.get("relation"),
            "previous_decided_at": old_r.get("decided_at"),
        }
        updated[match_idx] = new_r
        superseded_count += 1

    if conflicts:
        raise PolicyRefusal(
            "Conflicting existing rulings detected (pass --force to supersede):\n  - "
            + "\n  - ".join(conflicts)
        )

    if not dry_run and (recorded_count > 0 or superseded_count > 0 or not rulings_path.exists()):
        rulings_path.parent.mkdir(parents=True, exist_ok=True)
        existing_doc["rulings"] = updated
        atomic_write_text(
            rulings_path,
            yaml.safe_dump(existing_doc, sort_keys=False, allow_unicode=True),
        )

    return {
        "ok": True,
        "rulings_path": str(rulings_path),
        "dry_run": dry_run,
        "recorded": recorded_count,
        "superseded": superseded_count,
        "unchanged": unchanged_count,
        "total_rulings": len(updated),
        "pending_discuss": pending_discuss,
    }
