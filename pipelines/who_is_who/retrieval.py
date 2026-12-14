"""Pure cross-chapter retrieval for who_is_who prepare (Constitution Principle III).

This module performs corpus retrieval ONLY and MUST NEVER import or invoke any
LLM render/call API (enforced by ``tests/test_retrieve_render_isolation.py``).

In ``summaries`` mode, optionally queries ``MempalaceClient`` when a palace is
configured and ``no_index`` is False, verifying every candidate excerpt
verbatim against the authoritative summary file on disk (Principle I). Always
augments / falls back to deterministic lexical cue scoring across the single
declared source layer so preparation works cleanly offline and in
``--source chapters`` mode.
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from pipelines.rlm.mempalace_client import MempalaceClient

from .schema import CanonCandidate, CrossChapterHit, SourceMode
from .sources import SourceDocument

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]{1,}")
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "that", "with", "this", "from", "have", "were",
        "they", "their", "them", "what", "when", "where", "which", "while",
        "about", "into", "over", "after", "before", "between", "through",
        "could", "would", "should", "there", "these", "those", "being",
        "other", "some", "such", "than", "then", "very", "just", "only",
        "also", "been", "does", "doing", "done", "each", "more", "most",
        "much", "many", "who", "whom", "whose", "here", "does", "says",
        "said", "asked", "told", "mentioned", "chapter", "unnamed", "character",
        "person", "figure", "referring", "refers", "identity", "known",
    }
)
_EXCERPT_MAX_CHARS = 700


def extract_distinctive_cues(
    *,
    surface: str,
    question: str,
    canon_candidates: list[CanonCandidate],
) -> tuple[list[str], set[str]]:
    """Deterministically extract distinctive search tokens and proper/rare cues."""
    raw_tokens: list[str] = []
    proper_cues: set[str] = set()
    for text in (surface, question):
        for idx, m in enumerate(_TOKEN_RE.finditer(text)):
            tok = m.group(0)
            low = tok.lower().strip("'-")
            if len(low) >= 3 and low not in _STOPWORDS:
                raw_tokens.append(low)
                if idx > 0 and tok[0].isupper():
                    proper_cues.add(low)
    for cand in canon_candidates:
        for form in (cand.name, *cand.aliases):
            for tok in _TOKEN_RE.findall(form):
                low = tok.lower().strip("'-")
                if len(low) >= 3 and low not in _STOPWORDS:
                    raw_tokens.append(low)
                    proper_cues.add(low)
    seen: set[str] = set()
    cues: list[str] = []
    for tok in raw_tokens:
        if tok not in seen:
            seen.add(tok)
            cues.append(tok)
    return cues, proper_cues


def _paragraphs(text: str) -> list[str]:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    return blocks if blocks else ([text.strip()] if text.strip() else [])


def _slice_excerpt(text: str, cues: list[str], *, max_chars: int = _EXCERPT_MAX_CHARS) -> str:
    """Return the highest-cue-density verbatim paragraph (or bounded substring) from ``text``."""
    paras = _paragraphs(text)
    if not paras:
        return ""
    best_para = paras[0]
    best_hits = -1
    for p in paras:
        low = p.lower()
        hits = sum(1 for c in cues if c in low)
        if hits > best_hits:
            best_hits = hits
            best_para = p
    if len(best_para) <= max_chars:
        return best_para
    # Bound around the earliest cue occurrence while keeping an exact substring of text
    low = best_para.lower()
    first_pos = min((low.find(c) for c in cues if c in low), default=0)
    start = max(0, first_pos - max_chars // 4)
    end = min(len(best_para), start + max_chars)
    return best_para[start:end]


def _lexical_retrieve(
    *,
    question_chapter: int,
    surface: str,
    cues: list[str],
    proper_cues: set[str],
    all_docs: dict[int, SourceDocument],
    doc_freq: dict[str, int],
    max_hits: int,
) -> list[CrossChapterHit]:
    if not cues or max_hits <= 0:
        return []
    n_docs = max(1, len(all_docs))
    surface_low = surface.lower().strip()
    scored: list[CrossChapterHit] = []
    for ch, doc in all_docs.items():
        if ch == question_chapter:
            continue
        low = doc.text.lower()
        matched = [c for c in cues if c in low]
        if not matched:
            continue
        # IDF-weighted token overlap + proper-cue bonus + exact surface phrase bonus
        score = sum(
            (math.log((n_docs + 1.0) / (doc_freq.get(c, 1) + 1.0)) + 1.0)
            * (1.5 if c in proper_cues else 1.0)
            for c in matched
        )
        if len(surface_low) >= 6 and surface_low in low:
            score += 4.0
        # Require >= 2 cues, a proper-noun cue, exact surface match, or short query (<3 cues)
        has_proper = any(c in proper_cues for c in matched)
        if (
            len(matched) == 1
            and len(cues) >= 3
            and not has_proper
            and (len(surface_low) < 6 or surface_low not in low)
        ):
            continue
        excerpt = _slice_excerpt(doc.text, matched)
        if not excerpt or excerpt not in doc.text:
            continue
        scored.append(
            CrossChapterHit(
                chapter=ch,
                file=doc.rel_path,
                excerpt=excerpt,
                retrieval_method="lexical",
                matched_cues=matched,
                score=round(score, 4),
            )
        )
    scored.sort(key=lambda h: (-h.score, h.chapter))
    return scored[:max_hits]


def _extract_mempalace_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        for key in ("results", "hits", "drawers", "items"):
            val = raw.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def _match_disk_doc(
    item: dict[str, Any],
    all_docs: dict[int, SourceDocument],
    by_rel: dict[str, SourceDocument],
    by_name: dict[str, SourceDocument],
) -> SourceDocument | None:
    for key in ("source_file", "file", "path", "rel_path", "document"):
        val = item.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        norm = val.strip().replace("\\", "/")
        if norm in by_rel:
            return by_rel[norm]
        base = Path(norm).name
        if base in by_name:
            return by_name[base]
    ch = item.get("chapter")
    if isinstance(ch, int) and ch in all_docs:
        return all_docs[ch]
    return None


def _mempalace_retrieve(
    *,
    question_chapter: int,
    surface: str,
    question: str,
    cues: list[str],
    all_docs: dict[int, SourceDocument],
    palace: str,
    max_hits: int,
) -> list[CrossChapterHit]:
    """Query MemPalace and verify every candidate excerpt verbatim on disk."""
    by_rel = {d.rel_path: d for d in all_docs.values()}
    by_name = {d.path.name: d for d in all_docs.values()}
    query = f"{surface} {question}".strip()[:240]
    try:
        with MempalaceClient(palace=palace) as mp:
            raw = mp.search_hierarchical(query, limit=max_hits * 2)
    except Exception as exc:
        logger.warning("who_is_who retrieval: MemPalace unavailable (%s); falling back to lexical.", exc)
        return []

    hits: list[CrossChapterHit] = []
    seen_chapters: set[int] = set()
    for item in _extract_mempalace_items(raw):
        doc = _match_disk_doc(item, all_docs, by_rel, by_name)
        if doc is None or doc.chapter == question_chapter or doc.chapter in seen_chapters:
            continue
        snippet = item.get("content") or item.get("excerpt") or item.get("text") or ""
        if not isinstance(snippet, str):
            continue
        snippet = snippet.strip()
        # Disk is Truth (Principle I): only accept a snippet verbatim on disk!
        if not snippet or snippet not in doc.text:
            continue
        score = float(item.get("score") or 1.0)
        matched = [c for c in cues if c in snippet.lower()] or cues[:3]
        hits.append(
            CrossChapterHit(
                chapter=doc.chapter,
                file=doc.rel_path,
                excerpt=snippet[:_EXCERPT_MAX_CHARS] if snippet[:_EXCERPT_MAX_CHARS] in doc.text else snippet,
                retrieval_method="mempalace",
                matched_cues=matched,
                score=round(score, 4),
            )
        )
        seen_chapters.add(doc.chapter)
        if len(hits) >= max_hits:
            break
    return hits


def build_doc_frequencies(all_docs: dict[int, SourceDocument]) -> dict[str, int]:
    """Precompute token document frequencies once per prepare run."""
    df: Counter[str] = Counter()
    for doc in all_docs.values():
        toks = {t.lower().strip("'-") for t in _TOKEN_RE.findall(doc.text)}
        for t in toks:
            if len(t) >= 3 and t not in _STOPWORDS:
                df[t] += 1
    return dict(df)


def retrieve_cross_chapter_hits(
    *,
    question_chapter: int,
    surface: str,
    question: str,
    canon_candidates: list[CanonCandidate],
    all_docs: dict[int, SourceDocument],
    doc_freq: dict[str, int],
    source_mode: SourceMode,
    max_hits: int,
    palace: str | None = None,
    no_index: bool = False,
) -> list[CrossChapterHit]:
    """Return top-K verbatim cross-chapter hits from the single declared source layer."""
    if max_hits <= 0:
        return []
    cues, proper_cues = extract_distinctive_cues(
        surface=surface,
        question=question,
        canon_candidates=canon_candidates,
    )
    hits: list[CrossChapterHit] = []
    seen_chapters: set[int] = set()

    if source_mode == "summaries" and palace and not no_index:
        mp_hits = _mempalace_retrieve(
            question_chapter=question_chapter,
            surface=surface,
            question=question,
            cues=cues,
            all_docs=all_docs,
            palace=palace,
            max_hits=max_hits,
        )
        for h in mp_hits:
            hits.append(h)
            seen_chapters.add(h.chapter)

    if len(hits) < max_hits:
        lex_hits = _lexical_retrieve(
            question_chapter=question_chapter,
            surface=surface,
            cues=cues,
            proper_cues=proper_cues,
            all_docs=all_docs,
            doc_freq=doc_freq,
            max_hits=max_hits,
        )
        for h in lex_hits:
            if h.chapter in seen_chapters:
                continue
            hits.append(h)
            seen_chapters.add(h.chapter)
            if len(hits) >= max_hits:
                break

    return hits[:max_hits]
