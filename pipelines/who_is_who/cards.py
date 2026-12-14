"""Emit review-pages-compatible review_items.json and review_map.json (US4).

Read-only on the campaign workspace; writes only to ``--out`` (default
``<run>/cards``) after checking ``git_guard``. Never edits campaign files or
turns proposals into approvals.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from campaignlib.util import atomic_write_text

from .git_guard import require_safe_run_dir
from .schema import POSITIVE_RELATIONS, PolicyRefusal, ValidationError, chapter_key

PICK_KEEP_UNNAMED = "Keep unnamed (as-is)"
PICK_DISTINCT = "Distinct / not this character"


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "who-is-who"


def _surrounding_passage(chapter_text: str, needle: str, *, max_chars: int = 800) -> str:
    """Return the exact paragraph (or bounded slice) of ``chapter_text`` containing ``needle``."""
    if not needle:
        return chapter_text[:max_chars]
    paras = [p.strip() for p in re.split(r"\n\s*\n", chapter_text) if p.strip()]
    for p in paras:
        if needle in p:
            if len(p) <= max_chars:
                return p
            idx = p.find(needle)
            start = max(0, idx - max_chars // 3)
            end = min(len(p), start + max_chars)
            return p[start:end]
    idx = chapter_text.find(needle)
    if idx >= 0:
        start = max(0, idx - max_chars // 3)
        end = min(len(chapter_text), start + max_chars)
        return chapter_text[start:end]
    return chapter_text[:max_chars]


def _resolve_build_pages_script(review_pages_dir: Path | None) -> Path:
    candidates: list[Path] = []
    if review_pages_dir is not None:
        candidates.append(Path(review_pages_dir).expanduser().resolve() / "scripts" / "build_pages.py")
    env_root = os.environ.get("SKILL_ROOT")
    if env_root:
        candidates.append(Path(env_root).expanduser().resolve() / "review-pages" / "scripts" / "build_pages.py")
    candidates.extend(
        [
            Path.home() / ".gemini" / "config" / "skills" / "review-pages" / "scripts" / "build_pages.py",
            Path.home() / ".claude" / "skills" / "review-pages" / "scripts" / "build_pages.py",
        ]
    )
    for c in candidates:
        if c.is_file():
            return c
    raise ValidationError(
        "Could not locate review-pages build_pages.py for --build-bundle. "
        "Pass --review-pages-dir <path-to-review-pages-skill>."
    )


def _format_evidence_html(row: dict[str, Any]) -> str:
    parts: list[str] = []
    badges: list[str] = []
    if row.get("has_forward_leak"):
        chs = ", ".join(f"Ch. {c}" for c in row.get("forward_leak_chapters", []))
        badges.append(
            f"<strong>[FORWARD CLUE — {html.escape(chs)}; do not rewrite Ch. {row['chapter']} summary]</strong>"
        )
    if row.get("canon_note_dependent"):
        badges.append("<strong>[CANON NOTE DEPENDENT]</strong>")
    if badges:
        parts.append(" ".join(badges))

    for ev in row.get("evidence", []):
        if not ev.get("matched"):
            continue
        qtext = ev.get("verbatim_quote") or ev.get("quote") or ""
        trel = ev.get("temporal_relation", "same")
        tag = f"Ch. {ev['chapter']} ({trel})"
        parts.append(f"<em>{html.escape(tag)}:</em> &ldquo;{html.escape(qtext)}&rdquo;")

    reason = row.get("reason") or ""
    if reason:
        parts.append(f"Model reason ({html.escape(row.get('confidence', ''))}): {html.escape(reason)}")
    return "<br>".join(parts)


def run_cards(
    *,
    run_dir: Path | str,
    out_dir: Path | str | None = None,
    arm: str | None = None,
    review_id: str | None = None,
    include_distinct: bool = False,
    include_ambiguous: bool = False,
    build_bundle: bool = False,
    review_pages_dir: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Emit ``review_items.json`` and ``review_map.json`` from an evaluated run."""
    safe_run = require_safe_run_dir(run_dir, label="--run")
    target_out = (
        require_safe_run_dir(out_dir, label="--out")
        if out_dir is not None
        else require_safe_run_dir(safe_run / "cards", label="--out")
    )

    report_path = safe_run / "report.json"
    payload_path = safe_run / "payload.json"
    if not report_path.is_file():
        raise ValidationError(
            f"Evaluation report not found: {report_path}. Run `who_is_who evaluate` first."
        )
    if not payload_path.is_file():
        raise ValidationError(f"Prepared payload not found: {payload_path}.")

    items_path = target_out / "review_items.json"
    map_path = target_out / "review_map.json"
    if (items_path.exists() or map_path.exists()) and not force:
        raise PolicyRefusal(
            f"Card outputs already exist in {target_out}. Pass --force to overwrite."
        )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    arms_report = report.get("arms") or {}

    chosen_arm = arm
    if chosen_arm is None:
        if "cross_chapter" in arms_report:
            chosen_arm = "cross_chapter"
        elif "context" in arms_report:
            chosen_arm = "context"
        else:
            raise ValidationError("No reviewable arm ('cross_chapter' or 'context') found in report.json.")
    elif chosen_arm not in arms_report:
        raise ValidationError(
            f"Arm {chosen_arm!r} not found in report.json; available: {sorted(arms_report)}"
        )

    allowed_relations = set(POSITIVE_RELATIONS)
    if include_distinct:
        allowed_relations.add("distinct_referents")
    if include_ambiguous:
        allowed_relations.add("ambiguous")

    rows = arms_report[chosen_arm].get("rows", [])
    selected: list[dict[str, Any]] = []
    skipped_counts: Counter[str] = Counter()
    for row in rows:
        if row.get("errors"):
            skipped_counts["errored"] += 1
            continue
        if row.get("relation") not in allowed_relations:
            skipped_counts[row.get("relation") or "other"] += 1
            continue
        selected.append(row)

    campaign_name = payload.get("campaign_name") or "campaign"
    source_mode = payload.get("source_mode") or "summaries"
    resolved_review_id = review_id or f"{_slug(campaign_name)}-who-is-who-{_slug(safe_run.name)}"

    # Count occurrences per question ID so item IDs stay unique
    id_totals = Counter(r["id"] for r in selected)
    id_seen: Counter[str] = Counter()

    items: list[dict[str, Any]] = []
    review_map: dict[str, Any] = {}

    for row in selected:
        base_id = row["id"]
        id_seen[base_id] += 1
        item_id = base_id if id_totals[base_id] == 1 else f"{base_id}#{id_seen[base_id]}"

        ch_num = int(row["chapter"])
        ch_entry = payload["chapters"].get(chapter_key(ch_num)) or {}
        ch_text = ch_entry.get("text", "")
        surface = row.get("verbatim_surface") or row.get("surface") or ""
        source_passage = _surrounding_passage(ch_text, surface)

        cand = row.get("candidate") or "(unresolved)"
        rel = row.get("relation", "same_referent")
        after_label = f"{cand} (member)" if rel == "overlap_or_membership" else cand
        full_passage = f'Before: unidentified ("{surface}") -> After: {after_label}'

        ev_chapters = sorted(
            {int(e["chapter"]) for e in row.get("evidence", []) if e.get("matched")}
        )
        has_fwd = bool(row.get("has_forward_leak"))
        fwd_chs = list(row.get("forward_leak_chapters", []))
        canon_dep = bool(row.get("canon_note_dependent"))

        uncertainties: list[str] = []
        if has_fwd:
            uncertainties.append(
                f"Forward clue from later chapter(s) {fwd_chs}: record identity ruling only; "
                f"do not rewrite Ch. {ch_num} summary with future knowledge."
            )
        if canon_dep:
            uncertainties.append(
                "Relies on a canon/registry note rather than the candidate's name appearing in chapter text."
            )
        if row.get("confidence") == "low":
            uncertainties.append("Model confidence is low.")

        if rel in POSITIVE_RELATIONS and not canon_dep and row.get("confidence") in ("high", "medium"):
            guess = "approve"
            guess_why = f"Verified verbatim quote(s) from chapter(s) {ev_chapters} support {after_label}."
        else:
            guess = "reject"
            guess_why = (
                "Canon-note dependent or low-confidence proposal; verify before approving."
                if rel in POSITIVE_RELATIONS
                else f"Non-positive proposal ({rel}); confirm disposition."
            )

        scope = (
            f"Record GM identity ruling for Ch. {ch_num} mention \"{surface}\" "
            f"in docs/identity/identity_rulings.yaml (no chapter/summary/registry text edit)."
        )
        y_text = (
            f"Record {after_label} ({rel}) for Ch. {ch_num} \"{surface}\" in docs/identity/identity_rulings.yaml"
            + (" with summary_rewrite_allowed=false (forward clue)." if has_fwd else ".")
        )
        n_text = (
            f"Do not identify Ch. {ch_num} \"{surface}\" as {after_label}; record rejected ruling in identity_rulings.yaml."
        )

        pick_texts = {
            PICK_KEEP_UNNAMED: (
                f"Keep Ch. {ch_num} \"{surface}\" unnamed (record status=keep_unnamed in identity_rulings.yaml)."
            ),
            PICK_DISTINCT: (
                f"Rule Ch. {ch_num} \"{surface}\" distinct from {after_label} (record status=rejected in identity_rulings.yaml)."
            ),
        }

        item_obj: dict[str, Any] = {
            "id": item_id,
            "session": f"Ch. {ch_num}",
            "t": f"Ch. {ch_num}: {row['question']}",
            "y": y_text,
            "n": n_text,
            "sourcePassage": source_passage,
            "fullPassage": full_passage,
            "ev": _format_evidence_html(row),
            "guess": guess,
            "guessWhy": guess_why,
            "picks": [PICK_KEEP_UNNAMED, PICK_DISTINCT],
            "pickTexts": pick_texts,
        }
        if uncertainties:
            item_obj["uncertainties"] = uncertainties

        items.append(item_obj)
        review_map[item_id] = {
            "scope": scope,
            "review_id": resolved_review_id,
            "question_id": base_id,
            "chapter": ch_num,
            "surface": surface,
            "source_mode": source_mode,
            "arm": chosen_arm,
            "approve": {
                "status": "ruled",
                "candidate": row.get("candidate"),
                "relation": rel,
                "evidence_chapters": ev_chapters,
                "has_forward_leak": has_fwd,
                "forward_leak_chapters": fwd_chs,
                "canon_note_dependent": canon_dep,
            },
            "picks": {
                PICK_KEEP_UNNAMED: {
                    "status": "keep_unnamed",
                    "candidate": None,
                    "relation": "unresolved",
                },
                PICK_DISTINCT: {
                    "status": "rejected",
                    "candidate": None,
                    "relation": "distinct_referents",
                },
            },
            "allow_custom_candidate": True,
        }

    footer_parts = [f"Arm: {chosen_arm} | Source mode: {source_mode} | Emitted cards: {len(items)}"]
    if skipped_counts:
        summary_bits = ", ".join(f"{k}={v}" for k, v in sorted(skipped_counts.items()))
        footer_parts.append(f"Non-card rows retained in report.json: {summary_bits}")
    else:
        footer_parts.append("All evaluated rows emitted as cards.")

    review_items_doc = {
        "title": f"Who Is Who — {campaign_name}",
        "reviewId": resolved_review_id,
        "reviewKind": "decision",
        "lede": (
            "Review verified unnamed-character identity proposals. "
            "Approvals record rulings in docs/identity/identity_rulings.yaml only; "
            "no chapter, summary, or registry file is edited."
        ),
        "footer": " | ".join(footer_parts),
        "items": items,
    }

    target_out.mkdir(parents=True, exist_ok=True)
    atomic_write_text(items_path, json.dumps(review_items_doc, ensure_ascii=False, indent=2) + "\n")
    atomic_write_text(map_path, json.dumps(review_map, ensure_ascii=False, indent=2) + "\n")

    bundle_index_path: str | None = None
    if build_bundle:
        if not items:
            raise ValidationError("Cannot build review-pages HTML bundle with zero review cards.")
        script = _resolve_build_pages_script(review_pages_dir)
        bundle_dir = target_out / "bundle"
        cmd = [
            sys.executable,
            str(script),
            "--items",
            str(items_path),
            "--map",
            str(map_path),
            "--out",
            str(bundle_dir),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise ValidationError(
                f"review-pages build_pages.py failed (rc={proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()}"
            )
        idx = bundle_dir / "index.html"
        bundle_index_path = str(idx) if idx.is_file() else str(bundle_dir)

    return {
        "ok": True,
        "run_dir": str(safe_run),
        "out_dir": str(target_out),
        "arm": chosen_arm,
        "review_id": resolved_review_id,
        "item_count": len(items),
        "skipped": dict(skipped_counts),
        "items_path": str(items_path),
        "map_path": str(map_path),
        "bundle_index_path": bundle_index_path,
    }
