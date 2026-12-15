#!/usr/bin/env python3
"""Run a consistency check on any session document against campaign context.

Loads campaign_state and world_state from config automatically; pass additional
files (e.g. party.md) via --context.

Usage:
    check_consistency session-doc.md
    check_consistency enhanced_sections.md --context docs/party.md
    check_consistency session-doc.md --output consistency_report.md
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from campaignlib import (
    AgyCliError,
    CodexCliError,
    DEFAULT_MODEL,
    add_backend_args,
    assemble_docs,
    canonical_context_section,
    ConfigLocationError,
    campaign_root_for_config,
    client_from_args,
    find_registry,
    find_default_config,
    load_agent_prompt,
    load_config,
    load_files_snapshot,
    run_single_batch,
    stream_api,
    utc_now_iso,
)
from campaignlib.api.client import resolve_cli_model
from campaignlib.constants import config_path
from campaignlib.party_config import PARTY_CONFIG_FILENAME
from session_doc.summary_pronouns import load_declarations, review_pronouns
from campaignlib.util import atomic_write_text
from campaignlib.consistency import (
    ConsistencyDocument,
    GroupedConsistencyProtocolError,
    LoadedContextSource,
    build_provenance_manifest,
    build_run_summary_json,
    default_manifest_path,
    format_loaded_context_lines,
    make_loaded_context_source,
    normalize_grouped_response,
    parse_consistency_findings,
    render_grouped_prompt_blocks,
    write_provenance_manifest,
)

_DEFAULT_CONFIG_DOCS = ["campaign_state", "world_state"]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Consistency-check a session document against campaign context."
    )
    parser.add_argument(
        "documents",
        nargs="+",
        metavar="DOCUMENT",
        help=(
            "Path(s) to the document(s) to check. Multiple explicit paths are "
            "audited together in one model call."
        ),
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to <campaign>/config/config.yaml (default: <cwd>/config/config.yaml)",
    )
    parser.add_argument(
        "--context",
        nargs="+",
        action="extend",
        metavar="FILE",
        help="Additional context files (e.g. docs/party.md docs/mechanics.md). "
             "Repeatable: flags accumulate rather than overwrite.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model to use (existing backends default to the CampaignGenerator "
             "Claude model; codex-cli uses CG_CODEX_MODEL or the Codex subscription default; "
             "agy uses CG_AGY_MODEL or the Antigravity default)",
    )
    add_backend_args(parser)
    parser.add_argument(
        "--output",
        metavar="FILE",
        help="Save report to this file (prints to stdout regardless)",
    )
    parser.add_argument(
        "--write-manifest",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help=(
            "Write a paired .sources.yaml provenance manifest atomically after a "
            "successful audit (optional explicit FILE; defaults to "
            "<report-stem>.sources.yaml when --output is given)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help=(
            "Emit a machine-readable JSON summary to stdout and route human "
            "progress/banner output to stderr."
        ),
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    human_out = sys.stderr if args.json else sys.stdout
    run_warnings: list[str] = []
    try:
        if args.config is None:
            args.config = find_default_config()
        campaign_root = campaign_root_for_config(args.config)
    except ConfigLocationError as e:
        parser.error(str(e))

    try:
        model_intent = resolve_cli_model(args, legacy_default=DEFAULT_MODEL)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    effective_model = model_intent.effective_model
    args.model = effective_model

    doc_paths = [Path(value).expanduser() for value in args.documents]
    resolved_paths: set[Path] = set()
    for doc_path in doc_paths:
        resolved = doc_path.resolve()
        if resolved in resolved_paths:
            print(f"Error: duplicate document: {doc_path}", file=sys.stderr)
            sys.exit(1)
        resolved_paths.add(resolved)
        if not doc_path.exists():
            print(f"Error: document not found: {doc_path}", file=sys.stderr)
            sys.exit(1)
        if not doc_path.is_file():
            print(f"Error: document is not a file: {doc_path}", file=sys.stderr)
            sys.exit(1)

    declarations = {}
    roster_path = config_path(campaign_root, PARTY_CONFIG_FILENAME)
    if roster_path.is_file():
        try:
            declarations = load_declarations(roster_path, doc_paths[0])
        except ValueError as exc:
            msg = f"skipping PC pronoun review: {exc}"
            run_warnings.append(msg)
            print(f"Warning: {msg}", file=sys.stderr)

    documents = []
    for index, doc_path in enumerate(doc_paths, start=1):
        text = doc_path.read_text(encoding="utf-8")
        review_pronouns(text, declarations, doc_path)
        documents.append(ConsistencyDocument(
            identifier=f"D{index:02d}", path=doc_path, text=text.strip(),
        ))
    grouped = len(documents) > 1

    config, base_dir = load_config(args.config)

    # Every input the check is meant to read must exist before the model call:
    # a skipped grounding doc or context file produces a report that looks
    # complete and is not. Collect every problem, then fail once.
    configured = {d["label"]: d.get("path") for d in config.get("documents", [])}
    problems: list[str] = []
    for label in _DEFAULT_CONFIG_DOCS:
        if label not in configured:
            problems.append(f"'{label}' is not in {args.config}")
        elif not configured[label]:
            problems.append(f"'{label}' has no path in {args.config}")
    for ctx in args.context or []:
        if not Path(ctx).expanduser().exists():
            problems.append(f"context file not found: {ctx}")
    if problems:
        for problem in problems:
            print(f"Error: {problem}", file=sys.stderr)
        sys.exit(1)

    context_parts: list[str] = []
    loaded_sources: list[LoadedContextSource] = []
    seen_context_paths: set[Path] = set()

    # The registry is campaign data under the campaign root, not beside the
    # config file. A check without canon looks
    # complete and is not, so a missing registry is an error, not a note.
    registry_path = find_registry(campaign_root)
    canon = canonical_context_section(campaign_root)
    if not canon or registry_path is None:
        print(f"Error: no entity registry at {campaign_root}/docs/entity_registry.yaml; "
              f"refusing to check without canon.", file=sys.stderr)
        sys.exit(1)
    canonical_registry_path = registry_path.resolve()
    seen_context_paths.add(canonical_registry_path)
    context_parts.append(canon)
    loaded_sources.append(
        make_loaded_context_source(
            label="entity_registry",
            role="auto_loaded",
            path=registry_path,
            text=canon,
            campaign_root=campaign_root,
        )
    )

    configured = {entry["label"]: entry.get("path") for entry in config.get("documents", [])}
    selections: list[tuple[str, str, Path]] = []
    for label in _DEFAULT_CONFIG_DOCS:
        raw = configured.get(label)
        if raw:
            path = Path(raw).expanduser()
            resolved = (path if path.is_absolute() else base_dir / path).resolve()
            seen_context_paths.add(resolved)
            selections.append((label, "auto_loaded", path if path.is_absolute() else base_dir / path))
    for ctx in args.context or []:
        p = Path(ctx).expanduser()
        resolved_ctx = p.resolve()
        if resolved_ctx == canonical_registry_path:
            print(
                f"  Note: skipping --context {p}; already included as authoritative canon.",
                file=sys.stderr,
            )
            continue
        if resolved_ctx in seen_context_paths:
            msg = f"skipping duplicate --context {p}; already loaded."
            run_warnings.append(msg)
            print(f"  Note: {msg}", file=sys.stderr)
            continue
        seen_context_paths.add(resolved_ctx)
        selections.append((p.name, "context", p))
    texts = load_files_snapshot([path for _label, _role, path in selections], campaign_root)
    for (label, role, path), text in zip(selections, texts):
        context_parts.append(f"## {label}\n\n{text.strip()}")
        loaded_sources.append(
            make_loaded_context_source(
                label=label,
                role=role,
                path=path,
                text=text,
                campaign_root=campaign_root,
            )
        )

    system = load_agent_prompt(
        "session_doc/consistency_grouped" if grouped else "session_doc/consistency"
    )
    context_text = "## Campaign Context\n\n" + "\n\n---\n\n".join(context_parts)
    common_context_chars = len(system) + len(context_text)

    if grouped:
        target_chars = sum(len(document.text) for document in documents)
        avoided_chars = (len(documents) - 1) * common_context_chars
        print(f"Documents : {len(documents)} ({target_chars:,} target chars)", file=human_out)
        print(
            f"Context   : {len(context_parts)} document(s), {common_context_chars:,} shared chars",
            file=human_out,
        )
        print("Sources   :", file=human_out)
        for line in format_loaded_context_lines(loaded_sources):
            print(line, file=human_out)
        print("Model calls: 1 (grouped, fail-closed)", file=human_out)
        print(f"Avoided   : {avoided_chars:,} repeated common-context chars", file=human_out)
        print(
            "Telemetry : "
            f"model_calls=1 shared_context_chars={common_context_chars} "
            f"target_chars={target_chars} "
            f"repeated_context_chars_avoided={avoided_chars}",
            file=human_out,
        )
    else:
        document = documents[0]
        print(f"Document : {document.path.name} ({len(document.text):,} chars)", file=human_out)
        print(
            f"Context  : {len(context_parts)} document(s), "
            f"{common_context_chars:,} shared chars",
            file=human_out,
        )
        print("Sources  :", file=human_out)
        for line in format_loaded_context_lines(loaded_sources):
            print(line, file=human_out)
        print(
            "Telemetry : "
            f"model_calls=1 shared_context_chars={common_context_chars} "
            f"target_chars={len(document.text)} "
            "repeated_context_chars_avoided=0",
            file=human_out,
        )
    if args.model is not None:
        model_display = args.model
    elif model_intent.backend == "agy":
        model_display = os.environ.get("CG_AGY_MODEL") or "Antigravity subscription default"
    else:
        model_display = os.environ.get("CG_CODEX_MODEL") or "Codex subscription default"
    print(f"Model    : {model_display}", file=human_out)
    print("=" * 60, file=human_out)

    if grouped:
        prompt = render_grouped_prompt_blocks(documents, context_parts)
    else:
        prompt = [
            {
                "type": "text",
                "text": context_text + "\n\n---\n\n",
                "cache_control": {"type": "ephemeral"},
            },
            {
                "type": "text",
                "text": f"## Document to Check\n\n{documents[0].text}",
            },
        ]

    try:
        client = client_from_args(args)
    except (CodexCliError, AgyCliError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    max_tokens = int(os.environ.get("CG_CONSISTENCY_MAX_TOKENS", "32000"))
    if args.batch:
        try:
            report = run_single_batch(client, system=system, user=prompt,
                                      model=args.model, max_tokens=max_tokens,
                                      cache_system=False)
        except RuntimeError as e:
            print(f"Error: batch item failed: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        try:
            report = stream_api(
                client, system, prompt, args.model,
                max_tokens=max_tokens,
                silent=True, verbose=args.verbose,
            )
        except (CodexCliError, AgyCliError) as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)

    if grouped:
        try:
            grouped_result = normalize_grouped_response(report, documents)
        except GroupedConsistencyProtocolError as e:
            print(f"Error: invalid grouped consistency response: {e}", file=sys.stderr)
            try:
                if args.output:
                    out = Path(args.output).expanduser()
                    rejected = out.with_name(out.name + ".rejected")
                    atomic_write_text(rejected, report)
                else:
                    with tempfile.NamedTemporaryFile(
                        mode="w", encoding="utf-8", prefix="consistency-",
                        suffix=".rejected", delete=False,
                    ) as handle:
                        handle.write(report)
                        rejected = Path(handle.name)
            except OSError as exc:
                print(f"Error: could not save rejected response: {exc}", file=sys.stderr)
            else:
                print(f"Raw response saved to {rejected}", file=sys.stderr)
            sys.exit(1)
        report = grouped_result.report
        issue_count = grouped_result.issue_count
        count_method = "field_marker" if issue_count else "clean"
        issue_lines = grouped_result.issue_lines
        unparsed = False
    else:
        finding_summary = parse_consistency_findings(report)
        issue_count = finding_summary.issue_count
        count_method = finding_summary.count_method
        issue_lines = finding_summary.issue_lines
        unparsed = finding_summary.unparsed
    if issue_count:
        if count_method == "field_marker":
            print(f"Found {issue_count} potential issue(s):", file=human_out)
        else:
            print(
                f"Found {issue_count} potential issue(s) (parsed via {count_method}):",
                file=human_out,
            )
        for line in issue_lines:
            print(f"  {line}", file=human_out)
    elif unparsed:
        unparsed_msg = (
            "report body is non-empty but no structured finding markers "
            "were matched — review the report manually."
        )
        run_warnings.append(unparsed_msg)
        print(f"Warning: {unparsed_msg}", file=human_out)
    else:
        print("No issues found.", file=human_out)
    print("=" * 60, file=human_out)
    print(report, file=human_out)

    saved_report_path: Path | None = None
    if args.output:
        out = Path(args.output).expanduser()
        # Validate first, then replace atomically. A grouped protocol failure
        # must never overwrite a prior report with partial findings.
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=out.parent,
                prefix=f".{out.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_file.write(report)
                temp_path = Path(temp_file.name)
            temp_path.replace(out)
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink()
        saved_report_path = out
        print(f"\nReport saved: {out}", file=human_out)

    run_timestamp = utc_now_iso()
    saved_manifest_path: Path | None = None
    if args.write_manifest is not None:
        target_manifest = (
            Path(args.write_manifest).expanduser()
            if args.write_manifest
            else default_manifest_path(saved_report_path, doc_paths)
        )
        manifest_payload = build_provenance_manifest(
            timestamp=run_timestamp,
            campaign_root=campaign_root,
            documents=documents,
            grouped=grouped,
            report_path=saved_report_path,
            config_path=Path(args.config),
            backend=model_intent.backend,
            model=model_display,
            issues_found=issue_count,
            count_method=count_method,
            unparsed=unparsed,
            sources=loaded_sources,
        )
        archived_prior = write_provenance_manifest(target_manifest, manifest_payload)
        saved_manifest_path = target_manifest
        if archived_prior is not None:
            archive_msg = (
                f"existing manifest contained human adjudication rulings; "
                f"archived verbatim to {archived_prior}"
            )
            run_warnings.append(archive_msg)
            print(f"Warning: {archive_msg}", file=sys.stderr)
        print(f"Manifest saved: {target_manifest}", file=human_out)

    if args.json:
        summary_payload = build_run_summary_json(
            timestamp=run_timestamp,
            campaign_root=campaign_root,
            documents=documents,
            grouped=grouped,
            report_path=saved_report_path,
            manifest_path=saved_manifest_path,
            config_path=Path(args.config),
            backend=model_intent.backend,
            model=model_display,
            issues_found=issue_count,
            count_method=count_method,
            unparsed=unparsed,
            issue_lines=issue_lines,
            sources=loaded_sources,
            warnings=run_warnings,
        )
        print(json.dumps(summary_payload, indent=2))


if __name__ == "__main__":
    main()
