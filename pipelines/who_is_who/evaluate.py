"""Deterministic verification for who_is_who runs (zero LLM imports)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from campaignlib.util import atomic_write_text

from .git_guard import require_safe_run_dir
from .schema import (
    ARMS,
    CONFIDENCES,
    POSITIVE_RELATIONS,
    RELATIONS,
    TemporalRelation,
    ValidationError,
    VerificationRow,
    VerifiedQuote,
)

_QUOTE_TRANS = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
)


def normalize_typographic_quotes(text: str) -> str:
    """1-to-1 curly-to-straight quote/apostrophe normalization (preserves indices)."""
    return text.translate(_QUOTE_TRANS)


def locate_verbatim_span(needle: str, haystack: str) -> tuple[str | None, bool]:
    """Return ``(exact_source_substring, used_quote_normalization)`` or ``(None, False)``."""
    if not needle:
        return None, False
    idx = haystack.find(needle)
    if idx >= 0:
        return haystack[idx : idx + len(needle)], False
    norm_needle = normalize_typographic_quotes(needle)
    norm_hay = normalize_typographic_quotes(haystack)
    idx = norm_hay.find(norm_needle)
    if idx >= 0:
        return haystack[idx : idx + len(norm_needle)], True
    return None, False


def _temporal_relation(quote_chapter: int, question_chapter: int) -> TemporalRelation:
    if quote_chapter < question_chapter:
        return "earlier"
    if quote_chapter > question_chapter:
        return "later"
    return "same"


def _chapter_text_index(payload: dict[str, Any]) -> dict[int, str]:
    texts: dict[int, str] = {}
    for ch in (payload.get("chapters") or {}).values():
        texts[int(ch["chapter"])] = ch["text"]
    for src in (payload.get("cross_chapter_sources") or {}).values():
        texts.setdefault(int(src["chapter"]), src["text"])
    return texts


def _candidate_in_texts(candidate: str, texts: list[str]) -> bool:
    norm_cand = normalize_typographic_quotes(candidate).casefold()
    for t in texts:
        if norm_cand in normalize_typographic_quotes(t).casefold():
            return True
    return False


def _evaluate_arm(
    *,
    run_dir: Path,
    arm: str,
    payload: dict[str, Any],
    all_texts: dict[int, str],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    arm_dir = run_dir / arm

    for ckey, ch in sorted(payload["chapters"].items(), key=lambda kv: int(kv[1]["chapter"])):
        resp_path = arm_dir / f"{ckey}.response.json"
        if not resp_path.is_file():
            missing.append(ckey)
            continue

        q_chapter = int(ch["chapter"])
        ch_text = ch["text"]
        qs = {q["id"]: q for q in ch["questions"]}
        resp_data = json.loads(resp_path.read_text(encoding="utf-8"))

        seen_ids: set[str] = set()
        for res in resp_data.get("results", []):
            qid = res.get("id")
            if qid not in qs:
                continue
            seen_ids.add(qid)
            q = qs[qid]
            canon_names = {
                c["name"] for c in q.get("canon_candidates", [])
            } | {
                al for c in q.get("canon_candidates", []) for al in c.get("aliases", [])
            }
            canon_names_cf = {n.casefold() for n in canon_names}

            for ref in res.get("referents", []):
                surface = ref.get("surface") or ""
                cand = ref.get("candidate")
                relation = ref.get("relation") or ""
                confidence = ref.get("confidence") or ""
                reason = ref.get("reason") or ""
                errs: list[str] = []

                if relation not in RELATIONS:
                    errs.append(f"invalid relation {relation!r}")
                if confidence not in CONFIDENCES:
                    errs.append(f"invalid confidence {confidence!r}")

                verbatim_surface: str | None = None
                if arm in ("context", "cross_chapter"):
                    if surface:
                        vsurf, _ = locate_verbatim_span(surface, ch_text)
                        if vsurf is None:
                            errs.append("surface not in chapter")
                        else:
                            verbatim_surface = vsurf

                verified_evidence: list[VerifiedQuote] = []
                cited_texts: list[str] = [ch_text] if arm in ("context", "cross_chapter") else []
                for ev in ref.get("evidence", []):
                    quote = ev.get("quote") or ""
                    ev_ch = ev.get("chapter")
                    if ev_ch is None:
                        ev_ch = q_chapter
                    if isinstance(ev_ch, bool) or not isinstance(ev_ch, int):
                        errs.append(f"invalid evidence chapter {ev_ch!r}")
                        continue
                    temporal = _temporal_relation(ev_ch, q_chapter)

                    if arm == "question_only":
                        verified_evidence.append(
                            VerifiedQuote(
                                chapter=ev_ch,
                                quote=quote,
                                verbatim_quote=None,
                                matched=False,
                                normalized_quotes=False,
                                temporal_relation=temporal,
                            )
                        )
                        continue

                    target_text = all_texts.get(ev_ch)
                    if target_text is None:
                        errs.append(f"cited chapter {ev_ch} not in supplied texts")
                        verified_evidence.append(
                            VerifiedQuote(
                                chapter=ev_ch,
                                quote=quote,
                                verbatim_quote=None,
                                matched=False,
                                normalized_quotes=False,
                                temporal_relation=temporal,
                            )
                        )
                        continue

                    vquote, used_norm = locate_verbatim_span(quote, target_text)
                    if vquote is not None:
                        cited_texts.append(target_text)
                        verified_evidence.append(
                            VerifiedQuote(
                                chapter=ev_ch,
                                quote=quote,
                                verbatim_quote=vquote,
                                matched=True,
                                normalized_quotes=used_norm,
                                temporal_relation=temporal,
                            )
                        )
                    else:
                        other_ch: int | None = None
                        for cand_ch, cand_text in sorted(all_texts.items()):
                            if cand_ch == ev_ch:
                                continue
                            if locate_verbatim_span(quote, cand_text)[0] is not None:
                                other_ch = cand_ch
                                break
                        if other_ch is not None:
                            errs.append(
                                f"quote not in cited chapter {ev_ch} (found in chapter {other_ch})"
                            )
                        else:
                            errs.append(f"quote not in cited chapter {ev_ch}")
                        verified_evidence.append(
                            VerifiedQuote(
                                chapter=ev_ch,
                                quote=quote,
                                verbatim_quote=None,
                                matched=False,
                                normalized_quotes=False,
                                temporal_relation=temporal,
                                found_in_other_chapter=other_ch,
                            )
                        )

                if arm in ("context", "cross_chapter") and relation in POSITIVE_RELATIONS:
                    if not any(v.matched for v in verified_evidence):
                        errs.append("positive id without verified evidence")

                in_canon = bool(cand and cand.casefold() in canon_names_cf)
                in_text = bool(cand and arm in ("context", "cross_chapter") and _candidate_in_texts(cand, cited_texts))
                if cand and not in_canon and not in_text:
                    errs.append("candidate not supplied or in cited text")

                forward_chapters = sorted(
                    {
                        v.chapter
                        for v in verified_evidence
                        if v.matched and v.temporal_relation == "later"
                    }
                )
                has_forward_leak = bool(forward_chapters)
                canon_note_dep = bool(
                    cand
                    and relation in POSITIVE_RELATIONS
                    and in_canon
                    and not in_text
                ) or ("canon note" in reason.lower() and not in_text)

                row = VerificationRow(
                    chapter=q_chapter,
                    id=qid,
                    question=q["question"],
                    arm=arm,
                    surface=surface,
                    verbatim_surface=verbatim_surface,
                    candidate=cand,
                    relation=relation,
                    confidence=confidence,
                    reason=reason,
                    evidence=verified_evidence,
                    has_forward_leak=has_forward_leak,
                    forward_leak_chapters=forward_chapters,
                    canon_note_dependent=canon_note_dep,
                    errors=errs,
                )
                rows.append(row.to_dict())

        missing_qs = sorted(set(qs) - seen_ids)
        for mqid in missing_qs:
            rows.append(
                VerificationRow(
                    chapter=q_chapter,
                    id=mqid,
                    question=qs[mqid]["question"],
                    arm=arm,
                    surface=qs[mqid]["surface"],
                    verbatim_surface=None,
                    candidate=None,
                    relation="ambiguous",
                    confidence="low",
                    reason="",
                    evidence=[],
                    has_forward_leak=False,
                    forward_leak_chapters=[],
                    canon_note_dependent=False,
                    errors=["question missing from chapter response"],
                ).to_dict()
            )

    rel_counts = dict(Counter(r["relation"] for r in rows))
    pos_conf = dict(
        Counter(
            r["confidence"]
            for r in rows
            if r["relation"] in POSITIVE_RELATIONS and not r["errors"]
        )
    )
    summary: dict[str, Any] = {
        "missing": missing,
        "referents": len(rows),
        "relations": rel_counts,
        "positive_by_confidence": pos_conf,
        "rows_with_errors": sum(1 for r in rows if r["errors"]),
        "forward_leak_positives": sum(
            1 for r in rows if r["relation"] in POSITIVE_RELATIONS and r["has_forward_leak"]
        ),
        "canon_note_positives": sum(
            1 for r in rows if r["relation"] in POSITIVE_RELATIONS and r["canon_note_dependent"]
        ),
        "rows": rows,
    }
    if arm == "question_only":
        amb = rel_counts.get("ambiguous", 0)
        summary["control_abstention_rate"] = round(amb / len(rows), 4) if rows else 1.0
    return summary


def _compute_cross_chapter_lift(arms_report: dict[str, Any]) -> dict[str, Any] | None:
    if "context" not in arms_report or "cross_chapter" not in arms_report:
        return None
    ctx_clean_pos = {
        r["id"]
        for r in arms_report["context"]["rows"]
        if r["relation"] in POSITIVE_RELATIONS and not r["errors"]
    }
    earlier_or_same: list[str] = []
    forward_only: list[str] = []
    seen: set[str] = set()
    for r in arms_report["cross_chapter"]["rows"]:
        qid = r["id"]
        if qid in ctx_clean_pos or qid in seen:
            continue
        if r["relation"] in POSITIVE_RELATIONS and not r["errors"]:
            seen.add(qid)
            if r["has_forward_leak"]:
                forward_only.append(qid)
            else:
                earlier_or_same.append(qid)
    return {
        "resolved_from_ambiguous": len(earlier_or_same) + len(forward_only),
        "earlier_or_same_only": sorted(earlier_or_same),
        "requires_forward_leak": sorted(forward_only),
    }


def _render_report_md(report: dict[str, Any]) -> str:
    lines = [
        f"# Who-Is-Who Evaluation Report — {report.get('campaign_name', '')}",
        "",
        f"- **Source mode:** `{report.get('source_mode')}`",
        "",
        "## Arm Summary",
        "",
        "| Arm | Referents | Positive (clean) | Ambiguous | Errors | Forward Clues | Canon-Note | Missing Chapters |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm_name, entry in report["arms"].items():
        pos = sum(entry["positive_by_confidence"].values())
        amb = entry["relations"].get("ambiguous", 0)
        lines.append(
            f"| `{arm_name}` | {entry['referents']} | {pos} | {amb} | "
            f"{entry['rows_with_errors']} | {entry['forward_leak_positives']} | "
            f"{entry['canon_note_positives']} | {len(entry['missing'])} |"
        )
    if "question_only" in report["arms"]:
        rate = report["arms"]["question_only"].get("control_abstention_rate", 0.0)
        lines += ["", f"- **Question-only control abstention rate:** {rate:.1%}"]
    lift = report.get("cross_chapter_lift")
    if lift is not None:
        lines += [
            f"- **Cross-chapter lift over single-chapter context:** "
            f"{lift['resolved_from_ambiguous']} resolved "
            f"(earlier/same: {len(lift['earlier_or_same_only'])}, forward-clue: {len(lift['requires_forward_leak'])})"
        ]

    # List errors and forward leaks for quick GM inspection
    error_rows = [
        r for arm in report["arms"].values() for r in arm["rows"] if r["errors"]
    ]
    if error_rows:
        lines += ["", "## Verification Errors", ""]
        for r in error_rows:
            lines.append(
                f"- `{r['arm']}` Ch. {r['chapter']} `{r['id']}` ({r['surface']!r}): "
                + "; ".join(r["errors"])
            )

    fwd_rows = [
        r
        for arm in report["arms"].values()
        for r in arm["rows"]
        if r["relation"] in POSITIVE_RELATIONS and r["has_forward_leak"]
    ]
    if fwd_rows:
        lines += [
            "",
            "## Forward-Leak Clues (Do Not Rewrite Earlier Chapter Summaries)",
            "",
        ]
        for r in fwd_rows:
            lines.append(
                f"- `{r['arm']}` Ch. {r['chapter']} `{r['id']}` -> **{r['candidate']}** "
                f"(later chapter(s): {r['forward_leak_chapters']})"
            )

    return "\n".join(lines) + "\n"


def run_evaluate(*, run_dir: Path | str) -> dict[str, Any]:
    """Deterministically verify every arm present in ``run_dir``."""
    safe_run = require_safe_run_dir(run_dir, label="--run")
    payload_path = safe_run / "payload.json"
    if not payload_path.is_file():
        raise ValidationError(
            f"Prepared payload not found: {payload_path}. Run `who_is_who prepare` first."
        )

    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    all_texts = _chapter_text_index(payload)

    arms_present = [arm for arm in ARMS if (safe_run / arm).is_dir()]
    if not arms_present:
        raise ValidationError(
            f"No arm directories found under {safe_run}. Run `who_is_who run` first."
        )

    arms_report: dict[str, Any] = {}
    for arm in arms_present:
        arms_report[arm] = _evaluate_arm(
            run_dir=safe_run,
            arm=arm,
            payload=payload,
            all_texts=all_texts,
        )

    report = {
        "campaign_name": payload.get("campaign_name"),
        "source_mode": payload.get("source_mode"),
        "arms": arms_report,
        "cross_chapter_lift": _compute_cross_chapter_lift(arms_report),
    }

    report_json = safe_run / "report.json"
    report_md = safe_run / "report.md"
    atomic_write_text(report_json, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    atomic_write_text(report_md, _render_report_md(report))

    compact_arms = {
        arm: {k: v for k, v in data.items() if k != "rows"}
        for arm, data in arms_report.items()
    }
    return {
        "ok": True,
        "run_dir": str(safe_run),
        "report_json": str(report_json),
        "report_md": str(report_md),
        "arms": compact_arms,
        "cross_chapter_lift": report["cross_chapter_lift"],
    }
