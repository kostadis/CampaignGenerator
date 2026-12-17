"""Deterministic outcomes from the GM's reviewed planning notes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from textwrap import indent

from pipelines.summary_native.authority import AuthorityRecord, Classification, NoteRecord
from pipelines.summary_native.parse import iso_date
from pipelines.summary_native.thread_attach import ThreadState


PLANNING_ONLY = frozenset({Classification.OPEN, Classification.PREP, Classification.OVERLAY})


def source_ref(record: AuthorityRecord) -> str:
    return " ".join(f"{record.source.path}#{record.source.anchor}".splitlines())


def _code(value: str) -> str:
    ticks = "`" * (1 + max((len(run) for run in re.findall(r"`+", value)), default=0))
    return f"{ticks} {value} {ticks}"


@dataclass(frozen=True)
class PlotOrdering:
    threads: list[ThreadState]
    applied: list[dict]
    warnings: list[str]

    def draft_notes(self) -> str:
        lines = [
            f"> Reviewed order: {_code(edge['before'])} before {_code(edge['after'])}. "
            + "Sources: " + ", ".join(_code(source) for source in edge["sources"])
            for edge in self.applied
        ]
        if self.warnings:
            lines.append("> Activity order is used where a reviewed instruction could not be applied. See the run warnings.")
        return "\n".join(lines)


def resolve_order(baseline: list[ThreadState], records: list[AuthorityRecord]) -> PlotOrdering:
    eligible = {thread.id for thread in baseline}
    edges: dict[tuple[str, str], list[NoteRecord]] = {}
    warnings = []
    for record in records:
        if not isinstance(record, NoteRecord) or record.plot_order is None:
            continue
        before, after = record.plot_order.before, record.plot_order.after
        if before not in eligible or after not in eligible:
            warnings.append(f"plot order needs review: {record.id} ({source_ref(record)}): "
                            f"{before} before {after} includes a plot outside Active Plots")
            continue
        edges.setdefault((before, after), []).append(record)

    successors = {thread.id: set() for thread in baseline}
    for before, after in edges:
        successors[before].add(after)

    reachable = {}
    for start in successors:
        visited = set()
        todo = list(successors[start])
        while todo:
            node = todo.pop()
            if node not in visited:
                visited.add(node)
                todo.extend(successors[node] - visited)
        reachable[start] = visited

    predecessors = {thread.id: set() for thread in baseline}
    applied = []
    for (before, after), sources in edges.items():
        if before in reachable[after]:
            warnings.extend(f"plot order needs review: {record.id} ({source_ref(record)}): "
                            f"{before} before {after} is part of a cycle" for record in sources)
            continue
        predecessors[after].add(before)
        applied.append({"before": before, "after": after, "records": [record.id for record in sources],
                        "sources": [source_ref(record) for record in sources]})

    ordered = []
    remaining = eligible.copy()
    while remaining:
        first = next(thread for thread in baseline
                     if thread.id in remaining and not predecessors[thread.id].intersection(remaining))
        ordered.append(first)
        remaining.remove(first.id)
    return PlotOrdering(ordered, applied, warnings)


def labeled_notes(records: list[AuthorityRecord], sections: dict[str, str]) -> str:
    labels = {Classification.OPEN: "Unresolved", Classification.PREP: "Future prep",
              Classification.OVERLAY: "Current planning direction"}
    blocks = []
    for record in records:
        label = labels.get(record.classification)
        if label:
            blocks.append(f"**{record.classification.value} — {label}** "
                          f"({_code(source_ref(record))})\n\n"
                          + indent(sections[record.id].rstrip("\n"), "    "))
    return "\n\n".join(blocks)


def prep_warnings(records: list[AuthorityRecord], latest_chapter: int | None, latest_date: date | None = None) -> list[str]:
    warnings = []
    for record in records:
        if not isinstance(record, NoteRecord) or record.classification not in {Classification.PREP, Classification.OVERLAY}:
            continue
        reference = f"{record.id} ({source_ref(record)})"
        timing = (record.planning_date or "").strip()
        match = re.fullmatch(r"(?:chapter[-:\s]*)?([0-9]{1,9})", timing, re.I)
        calendar = iso_date(timing)
        chapter = int(match[1]) if match else record.planning_chapter
        if match and record.planning_chapter is not None and chapter != record.planning_chapter:
            warnings.append(f"cannot check future planning authority: {reference}: chapter references disagree")
            continue
        comparisons = []
        if chapter and latest_chapter is not None:
            comparisons.append((chapter <= latest_chapter, f"chapter {chapter} vs latest included chapter {latest_chapter}"))
        if calendar is not None and latest_date is not None:
            comparisons.append((calendar <= latest_date, f"{calendar} vs latest session date {latest_date}"))
        uncheckable = ((timing and not match and calendar is None)
                       or (calendar is not None and latest_date is None)
                       or (chapter is not None and latest_chapter is None))
        if not comparisons or uncheckable:
            warnings.append(f"cannot check future planning authority: {reference}: missing or invalid comparable session timing")
        if not comparisons:
            continue
        if len({stale for stale, _ in comparisons}) > 1:
            warnings.append(f"cannot check future planning authority: {reference}: chapter and calendar comparisons disagree")
        elif comparisons[0][0]:
            basis = ", ".join(description for _, description in comparisons)
            warnings.append(f"stale future planning authority: {reference}: may already have played ({basis})")
    return warnings
