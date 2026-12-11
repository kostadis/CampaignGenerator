"""``python -m pipelines.summary_native.excerpt_misses --range DIR``: why do support excerpts miss?

A diagnostic for spec 060 (SC-002, quickstart step 2). It re-reads a range's raw extraction output
(``state/notes/chunk*.out.md``), and for every ``@support`` excerpt that does **not** occur at its cited
target, as :func:`notes.locate_excerpt` sees it, says what kind of miss it is:

``quote-only``    found once curly/straight quotation marks and apostrophes are folded (the gate does that
                  already, so any count here is a defect in the gate)
``dash``          found once dashes are folded too
``emphasis``      found once ``*``, ``_`` and backticks are removed as well
``whitespace``    found once runs of whitespace (line wraps) are collapsed as well
``case``          found once letter case is folded as well
``wrong-offset``  the model gave an ``offset`` that is not where the excerpt is, though it does occur
``other-target``  found (exactly, or after all of the above) in a *different* target of the chunk
``near-copy``     similarity to its own target of at least 0.8, but not a copy
``absent``        not in the source

The steps are cumulative, in the order above, and the first at which the miss resolves names it: the
last normalisation the excerpt needed. No model
call, no write: the module reads files and prints counts (guarded by ``tests/test_summary_native_no_llm.py``).
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from pipelines.summary_native import freshness, notes, npc_check

CATEGORIES = ("quote-only", "dash", "emphasis", "whitespace", "case", "wrong-offset",
              "other-target", "near-copy", "absent")
NEAR_COPY = 0.8

_SUPPORT_RE = re.compile(r"^[ \t]*@support\s+(.*)$")
_CHUNK_RE = re.compile(r"^chunk\d+\.(\d{3})-(\d{3})\.out\.md$")
_DASHES = str.maketrans({"—": "-", "–": "-"})
_STEPS = (
    ("quote-only", npc_check.fold_typography),
    ("dash", lambda s: s.translate(_DASHES)),
    ("emphasis", lambda s: re.sub(r"[*_`]", "", s)),
    ("whitespace", lambda s: re.sub(r"\s+", " ", s).strip()),
    ("case", str.casefold),
)


def _resolved_by(excerpt: str, context: str) -> str | None:
    """The first cumulative normalisation step after which ``excerpt`` occurs in ``context``."""
    a, b = excerpt, context
    for name, fold in _STEPS:
        a, b = fold(a), fold(b)
        if a in b:
            return name
    return None


def _normal(text: str) -> str:
    for _, fold in _STEPS:
        text = fold(text)
    return text


def _similarity(excerpt: str, context: str) -> float:
    """The share of the normalised excerpt covered by matching blocks of the normalised context."""
    a, b = _normal(excerpt), _normal(context)
    if not a:
        return 0.0
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks) / len(a)


def classify(excerpt: str, offset: int | None, context: str, others: list[str]) -> str | None:
    """The category of a miss, or ``None`` when ``excerpt`` is located at its target (not a miss)."""
    if notes.locate_excerpt(context, excerpt, offset) != notes.EXCERPT_NOT_AT_TARGET:
        return None  # located, or ambiguous (its position is missing, which is not a miss)
    if offset is not None and not isinstance(notes.locate_excerpt(context, excerpt), str):
        return "wrong-offset"
    step = _resolved_by(excerpt, context)
    if step is not None:
        return step
    if any(not isinstance(notes.locate_excerpt(other, excerpt), str) or _resolved_by(excerpt, other)
           for other in others):
        return "other-target"
    return "near-copy" if _similarity(excerpt, context) >= NEAR_COPY else "absent"


def _refs(raw: str):
    for line in raw.splitlines():
        match = _SUPPORT_RE.match(line)
        if not match:
            continue
        try:
            ref = json.loads(match.group(1))
        except (ValueError, RecursionError):
            continue
        if (isinstance(ref, dict) and type(ref.get("chapter")) is int and isinstance(ref.get("target"), str)
                and isinstance(ref.get("excerpt"), str)):
            offset = ref.get("offset")
            yield ref["chapter"], ref["target"], ref["excerpt"], offset if type(offset) is int and offset >= 0 else None


def scan(range_dir: Path, summaries_dir: Path) -> tuple[int, Counter]:
    """``(support lines read, misses by category)`` for the range's raw extraction output."""
    nd = freshness.notes_dir(range_dir)
    manifest = json.loads((nd / freshness.NOTES_MANIFEST).read_text(encoding="utf-8"))
    span = manifest.get("range") or {}
    chapters = {c.number: c for c in notes.load_chapters(summaries_dir, span["since"], span["until"])}
    read, misses = 0, Counter()
    for path in sorted(nd.glob("chunk*.out.md")):
        match = _CHUNK_RE.match(path.name)
        if not match:
            continue
        chunk = [chapters[n] for n in range(int(match[1]), int(match[2]) + 1) if n in chapters]
        targets: dict[tuple[int, str], list[str]] = {}
        for chapter in chunk:
            for target in chapter.targets:
                text = notes.target_text(chapter, target)
                if text and text not in targets.setdefault((chapter.number, target), []):
                    targets[(chapter.number, target)].append(text)
        for chapter_number, target, excerpt, offset in _refs(path.read_text(encoding="utf-8")):
            contexts = targets.get((chapter_number, target), [])
            if len(contexts) != 1:
                continue  # not a miss at a target: a different drop reason
            read += 1
            others = [t for key, texts in targets.items() if key != (chapter_number, target) for t in texts]
            category = classify(excerpt, offset, contexts[0], others)
            if category is not None:
                misses[category] += 1
    return read, misses


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipelines.summary_native.excerpt_misses", description=__doc__.split("\n\n")[0])
    ap.add_argument("--range", required=True, type=Path, help="a range directory, docs/summary_native/chNNN-MMM")
    ap.add_argument("--summaries-dir", type=Path, default=None,
                    help="the session summaries (default: docs/summaries beside docs/summary_native)")
    args = ap.parse_args(argv)
    range_dir = args.range
    summaries = args.summaries_dir or range_dir.resolve().parent.parent / "summaries"
    try:
        read, misses = scan(range_dir, summaries)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Error: cannot read {range_dir}: {exc}", file=sys.stderr)
        return 2
    print(f"{read} support lines read; {sum(misses.values())} do not occur at their cited target")
    for name in CATEGORIES:
        print(f"  {name}: {misses.get(name, 0)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
