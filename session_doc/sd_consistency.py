#!/usr/bin/env python3
"""Pass 1 — consistency check standalone CLI.

Reads a session recap + campaign context docs (+ optional session summary),
runs Pass 1, writes ``consistency_report.md`` (or wherever ``--out`` says).

This is the Phase-4 split of what used to be Pass 1 inside session_doc.py.
See docs/design/SessionDocRefactor.md.
"""

import argparse
import sys
from pathlib import Path

from campaignlib import (
    DEFAULT_MODEL,
    add_backend_args,
    canonical_context_section,
    client_from_args,
    find_registry,
    load_agent_prompt,
    load_files_snapshot,
    load_file,
    run_single_batch,
    stream_api,
)
from campaignlib.api.client import resolve_cli_model
from campaignlib.consistency import (
    LoadedContextSource,
    format_loaded_context_lines,
    make_loaded_context_source,
    parse_consistency_findings,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run a consistency check on a session recap and write "
                    "a report flagging factual errors / contradictions."
    )
    parser.add_argument("recap", metavar="FILE",
                        help="Session recap markdown (typically session-summary.md)")
    parser.add_argument("--context", nargs="+", action="extend", required=True, metavar="FILE",
                        help="Campaign context files (campaign_state.md, world_state.md, party.md)")
    parser.add_argument("--session-summary", metavar="FILE",
                        help="Optional synthesised VTT session summary — included in the "
                             "consistency prompt as an authoritative event log.")
    parser.add_argument("--out", metavar="FILE", default="consistency_report.md",
                        help="Where to write the report (default: consistency_report.md "
                             "in the current directory).")
    parser.add_argument("--model", default=None)
    add_backend_args(parser)
    parser.add_argument("--fast", action="store_true",
                        help="Use Haiku (~4x cheaper, faster).")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    if args.fast:
        args.model = "claude-haiku-4-5-20251001"

    try:
        model_intent = resolve_cli_model(args, legacy_default=DEFAULT_MODEL)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    effective_model = model_intent.effective_model
    args.model = effective_model

    recap_path = Path(args.recap).expanduser()
    if not recap_path.exists():
        print(f"Error: recap not found: {recap_path}", file=sys.stderr)
        sys.exit(1)
    recap = recap_path.read_text(encoding="utf-8")

    context_parts: list[str] = []
    loaded_sources: list[LoadedContextSource] = []
    seen_context_paths: set[Path] = set()
    cwd = Path.cwd()
    registry_path = find_registry(cwd)
    canon = canonical_context_section(cwd)
    canonical_registry_path = registry_path.resolve() if canon and registry_path else None
    if canon and registry_path is not None:
        seen_context_paths.add(canonical_registry_path)
        context_parts.append(canon)
        loaded_sources.append(
            make_loaded_context_source(
                label="entity_registry",
                role="auto_loaded",
                path=registry_path,
                text=canon,
                campaign_root=cwd,
            )
        )

    selected_context: list[Path] = []
    for c in args.context:
        cp = Path(c).expanduser()
        if not cp.exists():
            print(f"Error: --context file not found: {cp}", file=sys.stderr)
            sys.exit(1)
        resolved_cp = cp.resolve()
        if canonical_registry_path is not None and resolved_cp == canonical_registry_path:
            print(
                f"  Note: skipping --context {cp}; already included as "
                "authoritative canon.",
                file=sys.stderr,
            )
            continue
        if resolved_cp in seen_context_paths:
            print(
                f"  Note: skipping duplicate --context {cp}; already loaded.",
                file=sys.stderr,
            )
            continue
        seen_context_paths.add(resolved_cp)
        selected_context.append(cp)
    loaded_texts = load_files_snapshot(selected_context, cwd)
    for cp, text in zip(selected_context, loaded_texts):
        context_parts.append(text)
        loaded_sources.append(
            make_loaded_context_source(
                label=cp.name,
                role="context",
                path=cp,
                text=text,
                campaign_root=cwd,
            )
        )

    parts = [f"## Session Recap\n\n{recap.strip()}"]
    if args.session_summary:
        sp = Path(args.session_summary).expanduser()
        if not sp.exists():
            print(f"Error: --session-summary not found: {sp}", file=sys.stderr)
            sys.exit(1)
        parts.append(
            "## This Session — VTT Summary (authoritative event log)\n\n"
            + sp.read_text(encoding="utf-8").strip()
        )
    parts.append(
        "## Campaign Context\n\n" + "\n\n---\n\n".join(context_parts)
    )

    client = client_from_args(args)
    system = load_agent_prompt("session_doc/consistency")
    user_prompt = "\n\n---\n\n".join(parts)

    print(f"[sd_consistency: Pass 1 | model: {args.model} | "
          f"{len(context_parts)} context file(s)]")
    print("Sources  :")
    for line in format_loaded_context_lines(loaded_sources):
        print(line)
    print("=" * 60)
    if args.batch:
        try:
            report = run_single_batch(client, system=system, user=user_prompt,
                                      model=args.model, max_tokens=8096,
                                      cache_system=False)
        except RuntimeError as e:
            print(f"Error: batch item failed: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        report = stream_api(client, system, user_prompt,
                            args.model, silent=True, verbose=args.verbose)
    print("=" * 60)

    out_path = Path(args.out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    finding_summary = parse_consistency_findings(report)
    if finding_summary.issue_count:
        if finding_summary.count_method == "field_marker":
            print(f"  Found {finding_summary.issue_count} potential issue(s).")
        else:
            print(
                f"  Found {finding_summary.issue_count} potential issue(s) "
                f"(parsed via {finding_summary.count_method})."
            )
        for line in finding_summary.issue_lines:
            print(f"    {line}")
    elif finding_summary.unparsed:
        print(
            "  Warning: report body is non-empty but no structured finding "
            "markers were matched — review the report manually."
        )
    else:
        print("  No issues found.")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
