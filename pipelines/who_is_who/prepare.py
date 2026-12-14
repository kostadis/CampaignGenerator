"""Freeze a campaign-agnostic who_is_who run package (zero LLM calls).

Reads campaign inputs from disk, optionally freezes cross-chapter hits via
``retrieval.py``, and writes ``payload.json``, ``input_hashes.json``, and
``registration.json`` atomically into a private/git-ignored ``--run`` dir.
"""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from campaignlib.util import atomic_write_text

from .git_guard import require_safe_run_dir
from .retrieval import build_doc_frequencies, retrieve_cross_chapter_hits
from .schema import (
    ChapterPayload,
    DEFAULT_MAX_CROSS_HITS,
    FrozenRunPackage,
    PolicyRefusal,
    PreparedQuestion,
    SCHEMA_VERSION,
    SourceMode,
    SourceSnapshot,
    chapter_key,
)
from .sources import (
    load_canon_candidates,
    load_party_roster,
    load_questions_file,
    match_canon_candidates,
    resolve_source_documents,
    sha256_bytes,
)


def run_prepare(
    *,
    campaign_dir: Path | str,
    questions_path: Path | str,
    run_dir: Path | str,
    source_mode: SourceMode = "summaries",
    summaries_dir: Path | None = None,
    known_additions_path: Path | None = None,
    max_cross_hits: int = DEFAULT_MAX_CROSS_HITS,
    palace: str | None = None,
    no_index: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Prepare and freeze a who_is_who run directory.

    Enforces git safety, non-clobber unless ``force=True``, single-source
    provenance (no silent fallback), and dynamic party/canon assembly.
    """
    camp = Path(campaign_dir).expanduser().resolve()
    safe_run = require_safe_run_dir(run_dir, label="--run")

    if (safe_run / "payload.json").exists() and not force:
        raise PolicyRefusal(
            f"Run directory already contains payload.json: {safe_run}. "
            "Pass --force to overwrite."
        )

    questions = load_questions_file(questions_path)
    party = load_party_roster(camp)
    canon, reg_campaign_name = load_canon_candidates(
        camp,
        party,
        known_additions_path=known_additions_path,
    )

    required_chapters = {q.chapter for q in questions}
    all_docs, source_root_rel = resolve_source_documents(
        camp,
        source_mode=source_mode,
        summaries_dir=summaries_dir,
        required_chapters=required_chapters,
    )

    cross_enabled = max_cross_hits > 0
    doc_freq = build_doc_frequencies(all_docs) if cross_enabled else {}

    by_chapter: dict[int, list] = defaultdict(list)
    for q in questions:
        by_chapter[q.chapter].append(q)

    hashes: dict[str, str] = {}
    chapters_out: dict[str, ChapterPayload] = {}
    cross_sources: dict[str, SourceSnapshot] = {}
    total_cross_hits = 0

    for ch in sorted(by_chapter):
        doc = all_docs[ch]
        ckey = chapter_key(ch)
        hashes[doc.rel_path] = doc.sha256
        prepared_qs: list[PreparedQuestion] = []
        for q in by_chapter[ch]:
            cands = match_canon_candidates(
                canon,
                surface=q.surface,
                question=q.question,
                reviewer_evidence=q.reviewer_evidence,
            )
            hits = (
                retrieve_cross_chapter_hits(
                    question_chapter=ch,
                    surface=q.surface,
                    question=q.question,
                    canon_candidates=cands,
                    all_docs=all_docs,
                    doc_freq=doc_freq,
                    source_mode=source_mode,
                    max_hits=max_cross_hits,
                    palace=palace,
                    no_index=no_index,
                )
                if cross_enabled
                else []
            )
            total_cross_hits += len(hits)
            for hit in hits:
                hdoc = all_docs[hit.chapter]
                hkey = chapter_key(hit.chapter)
                hashes[hdoc.rel_path] = hdoc.sha256
                if hkey not in cross_sources:
                    cross_sources[hkey] = SourceSnapshot(
                        chapter=hdoc.chapter,
                        file=hdoc.rel_path,
                        sha256=hdoc.sha256,
                        text=hdoc.text,
                    )
            prepared_qs.append(
                PreparedQuestion(
                    id=q.id,
                    surface=q.surface,
                    question=q.question,
                    reviewer_evidence=q.reviewer_evidence,
                    canon_candidates=cands,
                    cross_chapter_hits=hits,
                )
            )
        chapters_out[ckey] = ChapterPayload(
            chapter=ch,
            file=doc.rel_path,
            sha256=doc.sha256,
            text=doc.text,
            questions=prepared_qs,
        )

    campaign_name = reg_campaign_name or camp.name
    package = FrozenRunPackage(
        schema_version=SCHEMA_VERSION,
        campaign_name=campaign_name,
        source_mode=source_mode,
        source_root_rel=source_root_rel,
        cross_chapter_enabled=cross_enabled,
        party=party,
        chapters=chapters_out,
        cross_chapter_sources=cross_sources,
    )

    if safe_run.exists() and force:
        shutil.rmtree(safe_run)
    safe_run.mkdir(parents=True, exist_ok=True)

    payload_text = json.dumps(package.to_dict(), ensure_ascii=False, indent=2) + "\n"
    hashes_text = json.dumps(dict(sorted(hashes.items())), ensure_ascii=False, indent=2) + "\n"
    payload_sha = sha256_bytes(payload_text.encode("utf-8"))
    hashes_sha = sha256_bytes(hashes_text.encode("utf-8"))

    registration = {
        "schema_version": SCHEMA_VERSION,
        "prepared_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "campaign_name": campaign_name,
        "source_mode": source_mode,
        "source_root_rel": source_root_rel,
        "cross_chapter_enabled": cross_enabled,
        "payload_sha256": payload_sha,
        "input_hashes_sha256": hashes_sha,
        "chapters": len(chapters_out),
        "questions": len(questions),
        "status": "proposals only — every identification requires a GM ruling",
    }
    reg_text = json.dumps(registration, ensure_ascii=False, indent=2) + "\n"

    atomic_write_text(safe_run / "payload.json", payload_text)
    atomic_write_text(safe_run / "input_hashes.json", hashes_text)
    atomic_write_text(safe_run / "registration.json", reg_text)

    return {
        "ok": True,
        "run_dir": str(safe_run),
        "campaign_name": campaign_name,
        "source_mode": source_mode,
        "source_root_rel": source_root_rel,
        "cross_chapter_enabled": cross_enabled,
        "chapters": len(chapters_out),
        "questions": len(questions),
        "with_canon_candidates": sum(
            1 for ch in chapters_out.values() for q in ch.questions if q.canon_candidates
        ),
        "cross_chapter_hits": total_cross_hits,
        "payload_sha256": payload_sha,
    }
