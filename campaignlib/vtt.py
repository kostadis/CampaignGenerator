"""Structural WebVTT parsing — cues you can address, edit, and write back.

``session_doc/io.py:parse_vtt`` is the *lossy* reader: it throws away cue
numbers, timings and structure and hands back speaker dialogue, which is all
the generation stages need. This module is the lossless one. It exists because
the extraction contract (#250, R4) makes ``*.transcript.cleaned.vtt`` a
**generated** file, and generating one means being able to rewrite a single
cue's text and re-emit everything else byte-for-byte.

**Cue index, never file line.** Applying corrections to a transcript shifts
every line number in the document while every cue index stays exactly where it
was — that is the whole reason the contract keys on cues (#250, C2). The parser
preserves the cue number *as written* rather than renumbering, so an index in a
correction file keeps pointing at the same utterance forever.

**Generated NOTE blocks are dropped on read.** A round-trip must be a fixed
point: parse → render → parse gives the same cues and the same generated
header. Anything the generator wrote is therefore not input.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: `00:02:41.730 --> 00:02:42.520`, optionally followed by cue settings.
TIMING_RE = re.compile(
    r"^\d{2}:\d{2}:\d{2}[.,]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[.,]\d{3}(?:\s+\S.*)?$"
)
_CUE_NUMBER_RE = re.compile(r"^\d+$")
_SIGNATURE_RE = re.compile(r"^\ufeff?WEBVTT(?:[ \t].*)?$", re.IGNORECASE)


def speaker_labels(text: str) -> set[str]:
    """Every ``Name:`` prefix that starts a line in ``text``.

    Deliberately the same shape :func:`campaignlib.npc.normalize_vtt_speakers`
    matches — a literal prefix at the start of a line — so "this label is
    present" and "the rewrite will find this label" cannot disagree.

    Takes text rather than a path so attendance can be derived without the
    filesystem. It lived as ``_read_vtt_speakers`` inside
    ``pipelines/workspace/players.py`` until ``sd_plan`` needed the same
    answer; a second copy would have been a second definition of presence
    (Constitution V).

    Structural parsing is deliberately *not* used here. ``parse`` addresses
    cues, and a label is a property of a line inside one; matching the literal
    prefix is what the rewrite does, and agreeing with the rewrite is the whole
    job.
    """
    speakers: set[str] = set()
    for line in text.splitlines():
        if TIMING_RE.match(line.strip()):
            # `00:00:01.000 --> 00:00:04.000` partitions to a head of `00`.
            # The private copy this moved from returned it, harmlessly: its one
            # caller only ever asked whether a *declared* display name was in
            # the set. A shared helper should not hand a cue timing to a caller
            # that reports what it found, so the timing rule is reused from
            # this module rather than restated (Constitution V). No caller can
            # observe the difference — nobody is named `00`.
            continue
        head, sep, _rest = line.partition(":")
        if sep and head and head == head.strip() and len(head) < 60:
            speakers.add(head)
    return speakers

#: Marks a NOTE block this module wrote. Reading drops these; every other NOTE
#: in the file is the author's and is preserved. The dash rather than a colon
#: is historical: ``render`` used to guard against colons because
#: ``session_doc/vtt_voice_compare.py``'s old regex scan had no NOTE rule and
#: would misread a colon inside a generated header as dialogue. That reader
#: was rewired onto structural parsing and the guard was deleted (#263), so
#: this value is no longer constrained — it is kept exactly as
#: ``"cg-generated"``, not changed to the more obvious ``cg:generated``, for
#: compatibility with generated tapes already on disk carrying this mark.
GENERATED_MARK = "cg-generated"


class VttError(ValueError):
    """The file is not WebVTT, or a cue is malformed."""


@dataclass
class Cue:
    """One utterance. ``index`` is the number as written in the file."""

    index: int
    timing: str
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """Payload as one string. Multi-line cues join with a newline."""
        return "\n".join(self.lines)

    def with_text(self, text: str) -> "Cue":
        return Cue(index=self.index, timing=self.timing, lines=text.split("\n"))


@dataclass
class Transcript:
    """A parsed WebVTT file: a header, author NOTE blocks, and cues."""

    signature: str                       # the WEBVTT line, verbatim
    notes: list[list[str]] = field(default_factory=list)   # author NOTE blocks
    cues: list[Cue] = field(default_factory=list)

    def by_index(self) -> dict[int, Cue]:
        return {c.index: c for c in self.cues}

    def cue(self, index: int) -> Cue | None:
        return self.by_index().get(index)


def _is_note(block: list[str]) -> bool:
    return bool(block) and block[0].upper().startswith("NOTE")


def parse(text: str) -> Transcript:
    """Parse WebVTT losslessly enough to write it back.

    Tolerant of CRLF (every line ending is normalised away — see
    :func:`render`, which emits LF and says so). Raises rather than returning
    an empty transcript: a caller that regenerates a tape from a file it could
    not parse would write an empty tape over a real one.
    """
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    if not lines or not lines[0].lstrip("﻿").upper().startswith("WEBVTT"):
        raise VttError("not a WebVTT file — first line is not WEBVTT")

    signature = lines[0].lstrip("﻿")
    blocks: list[list[str]] = []
    current: list[str] = []
    for ln in lines[1:]:
        if ln.strip():
            current.append(ln)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)

    tx = Transcript(signature=signature)
    indices: set[int] = set()
    for block in blocks:
        if _is_note(block):
            if not any(GENERATED_MARK in ln for ln in block):
                tx.notes.append(block)
            continue

        if any(_SIGNATURE_RE.fullmatch(line) for line in block):
            raise VttError("unexpected second WEBVTT header — recordings may be concatenated")

        # A cue is [number] timing payload..., or timing payload... when the
        # producer omitted numbers. Zoom always numbers; handle both.
        head = 0
        index: int | None = None
        if _CUE_NUMBER_RE.match(block[0].strip()):
            index = int(block[0].strip())
            head = 1
        if head >= len(block) or not TIMING_RE.match(block[head].strip()):
            raise VttError(
                f"malformed cue near {block[0]!r} — expected a timing line, got "
                f"{block[head].strip()!r}" if head < len(block)
                else f"malformed cue near {block[0]!r} — no timing line"
            )
        if index is None:
            index = len(tx.cues) + 1
        payload = block[head + 1:]
        if not payload:
            raise VttError(f"cue {index} has a timing line but no text")
        if index in indices:
            raise VttError(f"duplicate cue index {index} — recordings may be concatenated")
        indices.add(index)
        tx.cues.append(Cue(index=index, timing=block[head].strip(), lines=payload))

    if not tx.cues:
        raise VttError("parsed to zero cues — wrong file, or not a WebVTT?")
    return tx


def render(tx: Transcript, generated_note: list[str] | None = None) -> str:
    """Serialise back to WebVTT text. **Always LF**, whatever came in.

    The line-ending normalisation is deliberate and is declared rather than
    silent: the raw Zoom tapes are CRLF, the hand-edited `.cleaned` siblings
    were LF, and nothing downstream cares — but a generator that quietly
    rewrote every line ending would make a byte-comparison between the two
    files useless, which is exactly the check that proves the record complete.
    """
    out: list[str] = [tx.signature, ""]
    if generated_note:
        for ln in generated_note:
            out.append(ln if ln.upper().startswith("NOTE") else f"NOTE {ln}")
        out.append("")
    for block in tx.notes:
        out.extend(block)
        out.append("")
    for cue in tx.cues:
        out.append(str(cue.index))
        out.append(cue.timing)
        out.extend(cue.lines)
        out.append("")
    return "\n".join(out)
