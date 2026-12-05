"""Local preflight and deterministic checked-note replay for a managed grounding delta."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re

from campaignlib.party_config import load_party_config
from campaignlib.projection_config import load_projection_config
from campaignlib.thread_registry import check_registry, load_registry
from pipelines.summary_native import corpus, freshness, notes, party_notes, resolve, schema, state_sections, thread_attach
from pipelines.summary_native.promotion.errors import PromotionError
from pipelines.summary_native.promotion.settings import load_settings

from . import baseline as bl, custody_store, grounding_check
from .errors import DeltaRefusal, EXIT_REFUSAL, EXIT_STALE, EXIT_USAGE
from .lineage import CustodyRef, ManagedCoverage, ManagedSource


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Preflight:
    report: dict
    outputs: dict[str, bytes]
    coverage: ManagedCoverage | None
    timeline_pointer: str | None = None


def require_target_commit(root: Path, coverage: ManagedCoverage) -> None:
    if custody_store.git_ref_commit(root, coverage.target_ref) != coverage.target_commit:
        raise DeltaRefusal("managed grounding target ref moved after the check; rerun preflight and check",
                           EXIT_STALE)


def _rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _checked_chunks(root, ranges, sources, registry, players):
    """Choose whole checked chunks against the intended source identities."""
    covered = set()
    inputs = {}
    chunks = []
    problems = []
    system_digest = None
    for rel in ranges:
        directory = root / rel
        try:
            manifest = corpus.load_manifest(directory)
            problem = freshness.check_notes_fresh(directory, registry, players)
            if problem:
                raise ValueError(problem)
            nm, found = notes.load_checked(directory)
            if not nm.get("system_sha256"):
                raise ValueError("checked notes have no extraction grammar identity")
            if system_digest is not None and system_digest != nm["system_sha256"]:
                raise ValueError("checked notes use a different extraction grammar")
            matches = {item["chapter"] for item in manifest["files"]
                       if sources.get(item["chapter"]) == (item["path"], item["sha256"])}
            seen = set()
            pending = []
            for row, chunk in zip(nm["chunks"], found, strict=True):
                numbers = set(row["numbers"])
                if not numbers or chunk.chunk != row["chapters"] or row.get("status") != "checked" or chunk.missing:
                    raise ValueError(f"invalid checked chunk {row['chapters']}")
                if not numbers <= matches:
                    continue  # a corrected source must bring its own whole checked chunk
                if numbers & (covered | seen):
                    raise ValueError(f"duplicate checked coverage for {sorted(numbers & (covered | seen))}")
                for note in chunk.notes:
                    cites = notes.cites(note.text)
                    if not cites or any(chapter not in numbers for _, chapter, _ in cites):
                        raise ValueError(f"checked chunk {row['chapters']} cites sources outside its scope")
                path = freshness.notes_dir(directory) / f"{notes.chunk_stem(row['index'], row['chapters'])}.checked.json"
                pending.append((min(numbers), chunk, path))
                seen.update(numbers)
            if not pending:
                raise ValueError("no checked chunks match the required source bytes")
            ledger = [directory / "manifest.json", freshness.notes_dir(directory) / freshness.NOTES_MANIFEST,
                      *(path for _, _, path in pending)]
            inputs.update({_rel(root, path): _sha(path.read_bytes()) for path in ledger})
            chunks.extend((chapter, chunk) for chapter, chunk, _ in pending)
            covered.update(seen)
            system_digest = nm["system_sha256"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{rel}: {exc}")
    return [chunk for _, chunk in sorted(chunks, key=lambda item: item[0])], covered, inputs, problems


def _render(root: Path, chunks, registry, players, until: int, settings):
    projection_path = settings.config_path.parent / "projections.yaml"
    party_path = settings.config_path.parent / "party.yaml"
    thread_path = root / load_projection_config(projection_path).stores.thread_registry
    _rel(root, thread_path)
    thread_registry = load_registry(thread_path)
    if findings := check_registry(thread_registry):
        raise ValueError("thread registry: " + "; ".join(findings))
    forms, pcs, ambiguous = state_sections.load_identity(registry, party_path)
    party_identity = (forms, pcs | party_notes.active_player_pcs(players, forms), ambiguous)
    names = [pc.name for pc in load_party_config(party_path).characters]
    references = state_sections.reference_files(chunks, forms)
    references["party"] = party_notes.reference_md(chunks, party_notes.attribute(chunks, party_identity, names), names)
    attachment = thread_attach.attach(chunks, thread_registry, until)
    references[state_sections.UNRATIFIED_KIND] = state_sections.unratified_reference_md(attachment)
    timeline = state_sections.timeline_file_md(chunks)
    inputs = {_rel(root, path): _sha(path.read_bytes())
              for path in (registry, players, party_path, projection_path, thread_path)
              if path is not None and path.is_file()}
    return {schema.TIMELINE_FILE: timeline.encode(),
            **{f"reference/{name}.md": body.encode() for name, body in references.items()}}, inputs


def evaluate(root: Path, plan, baseline) -> Preflight:
    request = plan.managed_coverage
    if request is None:
        raise DeltaRefusal("this plan does not declare --managed-through", EXIT_USAGE)
    manifest = bl._read_manifest(root, baseline.generation_id)
    pins = bl._custody_rows(root, manifest)
    problems = []
    try:
        settings = load_settings(str(root / "config/config.yaml"))
        settings_map = settings.summary_native or {}
        registry = resolve.resolve_registry_path(root, None, settings_map)
        if registry is not None:
            _rel(root, registry)
        players = settings.config_path.parent / "players.yaml"
        summaries, why = resolve.resolve_summaries_dir(root, None, settings_map.get("summaries_dir"))
        if not summaries:
            problems.append(why)
        numbered = {int(m[1]) for p in (root / (summaries or "docs/summaries")).glob("*.md")
                    if p.is_file() and (m := schema.PREFIX_RE.match(p.name))}
    except (OSError, ValueError, PromotionError) as exc:
        raise DeltaRefusal(f"cannot resolve managed grounding inputs: {exc}", EXIT_REFUSAL) from exc

    recorded_start = bl.managed_coverage_start(root, manifest)
    historical_starts = [*pins, *([recorded_start] if recorded_start is not None else [])]
    since = min(historical_starts, default=min(s.chapter for s in plan.sources))
    selected = {s.chapter: (_rel(root, Path(s.path)), s.sha256) for s in plan.sources}
    required = set(range(since, request.through + 1))
    sources = {chapter: pair for chapter, pair in (pins | selected).items() if chapter in required}
    if not historical_starts:
        problems.append("the active generation has no recorded coverage or source custody")
    if request.through < max(pins, default=since):
        problems.append("requested coverage would drop chapters already held in custody")
    if len(selected) != len(plan.sources) or selected.keys() - required:
        problems.append("selected sources must have unique chapters inside the requested coverage")
    if any(chapter in pins and pins[chapter] != pair for chapter, pair in selected.items()) and plan.kind != "rebase":
        problems.append("changed pinned summaries require an explicit source-custody rebase")
    if not baseline.usable:
        problems.append("active grounding has unresolved live drift; resolve it explicitly before drafting")
    prefix = custody_store.git_root_prefix(root)
    commit_id = custody_store.git_ref_commit(root, request.target_ref)
    if prefix is None or commit_id is None:
        problems.append(f"target ref {request.target_ref} does not resolve to a local Git commit")
    branch_missing, branch_mismatches, local_problems = [], [], []
    numbered.update(chapter for chapter, (path, _) in sources.items() if (root / path).is_file())
    source_rows = []
    for chapter, (path, digest) in sorted(sources.items()):
        local = root / path
        try:
            data = local.read_bytes() if _rel(root, local) == path else b""
            if _sha(data) != digest:
                raise ValueError("digest mismatch")
            targets = sorted(notes.chapter_targets_of(data.decode("utf-8"), chapter))
            source_rows.append(ManagedSource(chapter=chapter, path=path, sha256=digest, targets=targets))
        except (OSError, ValueError):
            local_problems.append(chapter)
        if commit_id and prefix is not None:
            blob = custody_store.git_commit_blob(root, commit_id, f"{prefix}{path}")
            if blob is None:
                branch_missing.append(chapter)
            elif _sha(blob) != digest:
                branch_mismatches.append(chapter)
    missing_numbered = sorted(required - numbered)
    missing_custody = sorted((required & numbered) - sources.keys())
    chunks, checked, inputs, note_problems = _checked_chunks(
        root, request.checked_ranges, sources, registry, players)
    missing_notes = sorted(required - checked)
    problems += note_problems
    targets = {(s.chapter, target) for s in source_rows for target in s.targets}
    for chunk in chunks:
        if any((chapter, target) not in targets for note in chunk.notes for _, chapter, target in notes.cites(note.text)):
            problems.append(f"checked chunk {chunk.chunk} cites an unresolved source target")

    blockers = {"missing_numbered_sources": missing_numbered, "missing_source_custody": missing_custody,
                "target_blobs_missing": branch_missing, "target_blob_mismatches": branch_mismatches,
                "local_source_mismatches": local_problems, "missing_checked_chapters": missing_notes}
    outputs = {}
    coverage = None
    if not problems and not any(blockers.values()):
        try:
            outputs, render_inputs = _render(root, chunks, registry, players, request.through, settings)
            inputs.update(render_inputs)
            coverage = ManagedCoverage(since=since, through=request.through, target_ref=request.target_ref,
                                       target_commit=commit_id, sources=source_rows,
                                       inputs=[CustodyRef(path=path, sha256=digest) for path, digest in sorted(inputs.items())])
        except (OSError, ValueError, TypeError) as exc:
            problems.append(f"cannot rebuild grounding references: {exc}")

    current = bl.managed_member_coverage(root, manifest)
    source_gaps = set().union(missing_numbered, missing_custody, branch_missing, branch_mismatches, local_problems)
    members = {}
    for name in (*bl.DOCUMENT_NAMES, "timeline", "reference_tree", "reading_contract_records"):
        generated = name in ("timeline", "reference_tree")
        members[name] = {"current_through": current[name], "requested_through": request.through,
                         "gaps": sorted(source_gaps | (set(missing_notes) if generated else set())),
                         "action": ("rebuild" if coverage else "carry-forward") if generated
                         else ("write" if coverage else "blocked")}
    for name in bl.DOCUMENT_NAMES:
        citations = grounding_check.citations((root / "docs" / f"{name}.md").read_bytes())
        members[name]["live_cited_through"] = max((chapter for chapter, _ in citations), default=None)
    model_inputs = {stage: {**getattr(plan.models, choice).model_dump(),
                            "scope": scope, "selected_sources": [path for path, _ in selected.values()]}
                    for stage, choice, scope in (
                        ("propose", "generation", "GM-only baseline prose and selected reviewed summaries"),
                        ("consistency", "consistency", "GM-only changed prose and selected reviewed summaries"))}
    report = {"plan_id": plan.plan_id, "generation_id": baseline.generation_id, "since": since,
              "requested_through": request.through, "target_ref": request.target_ref, "target_commit": commit_id,
              "ready": coverage is not None, "members": members, "issues": problems, **blockers,
              "sources": [s.model_dump() for s in source_rows], "external_stages": model_inputs,
              "historical_reuse": {"chapters": sorted(checked - selected.keys()),
                                   "checked_ranges": list(request.checked_ranges), "sent_to_model": False},
              "call_counts": {"model": 0}}
    pointer = state_sections.timeline_pointer(chunks, since, request.through) if coverage else None
    return Preflight(report, outputs, coverage, pointer)


_CONTRACT_RANGE = re.compile(r"(?m)^(> \*\*How to read this document\.\*\* It is the long-range memory of the campaign )"
                             r"\(ch \d{3}-\d{3}\)")
_TIMELINE_POINTER = re.compile(r"(?m)^The full timeline \(\d+ events, ch \d{3}-\d{3}, every one cited\).*"
                               r"`canon_events_timeline\.md`\. It is built by code from the checked notes, "
                               r"in chapter order, and is not loaded with this document\.$")
_REFERENCE_POINTER = re.compile(r"(?m)^_Full notes: reference/([a-z_]+)\.md "
                                r"\(\d+ subjects, \d+ checked notes\)\._$")


def refresh_prose_pointers(candidate: dict[str, bytes], preflight: Preflight) -> dict[str, bytes]:
    coverage = preflight.coverage
    rangelabel = f"(ch {coverage.since:03d}-{coverage.through:03d})"

    def reference(match: re.Match) -> str:
        kind = match[1]
        data = preflight.outputs.get(f"reference/{kind}.md")
        return state_sections.reference_pointer(kind, data.decode()) if data else match[0]

    refreshed = {}
    for doc, data in candidate.items():
        text = _CONTRACT_RANGE.sub(lambda match: match[1] + rangelabel, data.decode(), count=1)
        if doc == "world_state":
            text = _TIMELINE_POINTER.sub(preflight.timeline_pointer, text, count=1)
        refreshed[doc] = _REFERENCE_POINTER.sub(reference, text).encode()
    return refreshed


def save_preflight(root: Path, plan_id: str, report: dict) -> None:
    from pipelines.summary_native.scheduler import atomic_write_record

    from .grounding_edits import edits_dir

    atomic_write_record(edits_dir(root, plan_id) / "preflight.json", report)


def describe(report: dict) -> str:
    lines = [f"managed grounding through chapter {report['requested_through']} on {report['target_ref']}"
             f" ({'ready' if report['ready'] else 'BLOCKED'})"]
    lines += [f"  {name}: {info['current_through']} -> {info['requested_through']} ({info['action']})"
              for name, info in report["members"].items()]
    lines += [f"  {name.replace('_', ' ')}: {report[name]}" for name in (
        "missing_numbered_sources", "missing_source_custody", "local_source_mismatches", "target_blobs_missing",
        "target_blob_mismatches", "missing_checked_chapters") if report[name]]
    lines += [f"  {name}: local citations reach chapter {info['live_cited_through']}"
              for name, info in report["members"].items() if info.get("live_cited_through") is not None
              and info["live_cited_through"] != info["current_through"]]
    lines += report["issues"]
    lines += [f"  {name}: {model['backend']} / {model['model']} / effort={model['effort']} / {model['scope']}"
              for name, model in report["external_stages"].items()]
    lines += [f"  historical checked chapters reused locally: {report['historical_reuse']['chapters']}"]
    return "\n".join(lines)


def require_ready(preflight: Preflight) -> None:
    if preflight.coverage is None:
        raise DeltaRefusal("managed grounding preflight is blocked; run `delta grounding preflight` for coverage, custody and source details",
                           EXIT_REFUSAL)
