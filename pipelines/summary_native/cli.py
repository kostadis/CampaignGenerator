"""summary_native CLI: validate | build | extract | audit | synth | annotate | compare | thread-propose | npc-link | npc-draft | npc-compose | npc-verify | npc-publish.

Exit codes (contracts/cli.md): 0 ok, 1 blocking validation problems, 2 refusal,
3 incomplete synthesis, 4 model call failed, 5 npc-verify found a failing draft.
Config is resolved AFTER ``parse_args`` because ``find_default_config`` raises.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

from campaignlib.config import ConfigLocationError, campaign_root_for_config, find_default_config
from campaignlib.party_config import PARTY_CONFIG_FILENAME
from campaignlib.players_config import PLAYERS_CONFIG_FILENAME, load_players_config
from campaignlib.projection_config import PROJECTION_CONFIG_FILENAME, ProjectionConfig, load_projection_config
from campaignlib.registry import load_registry
from campaignlib.util import atomic_write_bytes, atomic_write_text
from campaignlib import DEFAULT_MODEL, add_backend_args
from campaignlib.api.client import resolve_cli_model
from pipelines.summary_native import annotate, audit, freshness
from pipelines.summary_native import compare as compare_mod
from pipelines.summary_native import corpus, duplicates, extract, npc_authored, npc_compose, npc_config, npc_draft, npc_forms, npc_link
from pipelines.summary_native import npc_publish, npc_verify, parse, resolve, runs, schema, synth, thread_propose
from pipelines.summary_native.concurrency import resolve_concurrency
from pipelines.summary_native.freshness import check_fresh
from pipelines.summary_native.scheduler import EndpointState, Scheduler, WorkItem
from pipelines.summary_native.validate import ValidationRefusal, scan

SUBCOMMANDS = ("validate", "build", "extract", "audit", "synth", "annotate", "compare", "thread-propose", "npc-link", "npc-draft", "npc-compose", "npc-verify", "npc-publish", "check-pointers")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="summary_native",
        description="Build grounding-doc drafts directly from reviewed session summaries.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    promote = sub.add_parser("promote", help="preview or publish one reviewed grounding bundle")
    promote.add_argument("--config", default=None, help="config/config.yaml (default: auto-detected from the working directory)")
    promote.add_argument("--since", type=int, required=True)
    promote.add_argument("--until", type=int, required=True)
    promote.add_argument("--out-root", default=None)
    promote.add_argument("--review", required=True)
    promote.add_argument("--check-report", required=True)
    promote.add_argument("--dry-run", action="store_true")
    promote.add_argument("--preview-sha256", default=None)
    promote.add_argument("--request-id", default=None)
    promote.add_argument("--json", action="store_true")
    promotion = sub.add_parser("promotion", help="inspect or recover grounding publication")
    promotion_sub = promotion.add_subparsers(dest="promotion_command", required=True)
    for action in ("status", "receipt", "recover"):
        command = promotion_sub.add_parser(action)
        command.add_argument("--config", default=None, help="config/config.yaml (default: auto-detected from the working directory)")
        command.add_argument("--operation", required=action != "status")
        command.add_argument("--json", action="store_true")
    claims = sub.add_parser("claims", help="select, review and check grounded claims")
    claims.add_argument("claims_args", nargs=argparse.REMAINDER)
    for name in SUBCOMMANDS:
        p = sub.add_parser(name, help=name)
        if name == "check-pointers":
            p.add_argument("document", help="promoted world_state, party or planning file (or its draft)")
            p.add_argument("--config", default=None)
            continue
        if name in ("synth", "compare"):
            p.add_argument("doc", choices=schema.DOCS)
        if name == "annotate":
            p.add_argument("doc", choices=schema.STATE_DOCS)
            p.add_argument("--dry-run", action="store_true", help="print the hits, write nothing")
        p.add_argument("--summaries-dir", default=None, help="directory of structured summaries (*.md)")
        p.add_argument("--since", type=int, default=None, help="first chapter (inclusive)")
        p.add_argument("--until", type=int, default=None, help="last chapter (inclusive)")
        p.add_argument("--out-root", default=None, help=f"output root (default {schema.DEFAULT_OUT_ROOT})")
        p.add_argument("--registry", default=None, help="entity registry file or campaign dir (default: grounding.yaml summary_native.registry, else auto-discover)")
        p.add_argument("--canon", default=None, help="not-a-duplicate rulings (default: grounding.yaml summary_native.canon_file, else <out-root>/canon.yaml)")
        p.add_argument("--dup-threshold", type=float, default=None, help="possible-duplicate similarity ratio")
        p.add_argument("--config", default=None)
        if name == "build":
            p.add_argument("--force", action="store_true", help="rewrite an existing corpus")
        if name == "audit":
            p.add_argument("--track-file", metavar="FILE", action="append", default=None,
                           help="tracking file (repeatable; same spelling as campaign_state --track-file; "
                                "default: config/grounding.yaml campaign_state.track_files)")
            p.add_argument("--candidates", type=_positive_int, default=schema.DEFAULT_AUDIT_CANDIDATES, metavar="N",
                           help=f"max candidate chapters per item (default {schema.DEFAULT_AUDIT_CANDIDATES})")
        if name == "thread-propose":
            p.add_argument("--max-input-chars", type=_positive_int, default=None, metavar="N",
                           help="split the thread notes into chapter-ordered batches of at most N characters "
                                f"(default {schema.DEFAULT_THREAD_PROPOSE_MAX_INPUT_CHARS}); every batch sees only "
                                "the checked notes and the ratified threads, never another batch's output")
            p.add_argument("--max-tokens", type=int, default=schema.DEFAULT_MAX_TOKENS,
                           help=f"max_tokens per call (default {schema.DEFAULT_MAX_TOKENS})")
            p.add_argument("--dump-only", action="store_true", help="write the prompts and the run record; make no model call")
            p.add_argument("--model", default=None,
                           help="model id (default: grounding.yaml summary_native.prose.model, "
                                f"else {schema.DEFAULT_PROSE_MODEL})")
            # no parser default: precedence is flag > grounding.yaml summary_native.prose > schema
            add_backend_args(p, default_backend=None)
        if name == "extract":
            p.add_argument("--carry-from", action="append", metavar="chNNN-NNN",
                           help="reverify checked notes from this range across models (repeatable)")
            p.add_argument("--rechunk", type=_positive_int, metavar="CHAPTER",
                           help="re-extract only the chunk containing this chapter")
            p.add_argument("--chunk-chars", type=int, default=None,
                           help="chunk size limit in characters "
                                f"(default: grounding.yaml summary_native.extract.chunk_chars, else {schema.DEFAULT_CHUNK_CHARS})")
            p.add_argument("--audience", default="gm", metavar="TARGET",
                           help="authority audience: gm, players, characters, or character:<stable-id>")
        if name in ("extract", "audit"):
            p.add_argument("--max-tokens", type=int, default=schema.DEFAULT_MAX_TOKENS,
                           help=f"max_tokens per call (default {schema.DEFAULT_MAX_TOKENS})")
            p.add_argument("--dump-only", action="store_true",
                           help="write prompts and the run record; make no model call")
            p.add_argument("--force", action="store_true",
                           help="re-run every call, ignoring cache keys")
            p.add_argument("--model", default=None,
                           help="model id (default: grounding.yaml summary_native.extract.model, "
                                f"else {schema.DEFAULT_DRAFT_MODEL})")
            # no parser default: precedence is flag > grounding.yaml summary_native.extract.backend > schema
            add_backend_args(p, default_backend=None)
            # Same spelling and meaning as facts_to_state --endpoints and extract_facts --parallel.
            # Endpoints are machine wiring: never read from grounding.yaml.
            p.add_argument("--endpoints", nargs="+", default=None, metavar="URL",
                           help="Multiple OpenAI-compatible endpoints sharing one queue of chunks "
                                "(one worker per endpoint, work-stealing). --backend dgx only; "
                                "all must serve --model, checked before any call.")
            p.add_argument("--parallel", type=_positive_int, default=None, metavar="N",
                           help="Concurrent in-flight calls per endpoint; omission uses the selected DGX model declaration or fallback 6.")
            p.add_argument("--resume", nargs="?", const="", default=None, metavar="RUN_ID",
                           help="resume the only compatible incomplete run, or this explicit run id")
        if name.startswith("npc-") or name == "synth":
            p.add_argument("--npc-root", default=None,
                           help="NPC output root (default: npc_dossiers.yaml npc_root, else "
                                f"{schema.DEFAULT_NPC_ROOT})"
                                + ("; world_state and planning: where draft verifications and the publish log are read, "
                                   "to explain a missing dossier" if name == "synth" else ""))
        if name == "npc-link":
            p.add_argument("--force", action="store_true",
                           help="rewrite existing evidence/ and link_manifest.json for the range")
        if name == "npc-draft":
            p.add_argument("--name", nargs="+", default=None, metavar="NAME", help="narrow to these global NPCs")
            p.add_argument("--all", action="store_true",
                           help="every global NPC with evidence in range (exclusive with the narrowing flags)")
            p.add_argument("--recent-chapters", type=int, default=None,
                           help="narrow: NPCs seen in the last N chapters of the range (031 rules)")
            p.add_argument("--recurring-min", type=int, default=None,
                           help="narrow: NPCs with at least N entries (031 rules)")
            p.add_argument("--dump-only", action="store_true", help="write prompts, selection and record; make no model call")
            p.add_argument("--force", action="store_true", help="re-draft even when the draft key is unchanged")
            p.add_argument("--model", default=None,
                           help=f"model id (default: npc_dossiers.yaml draft.model, else {schema.DEFAULT_DRAFT_MODEL}; "
                                f"{DEFAULT_MODEL} when --backend differs from the default backend)")
            p.add_argument("--max-tokens", type=int, default=schema.DEFAULT_MAX_TOKENS,
                           help=f"max_tokens per call (default {schema.DEFAULT_MAX_TOKENS})")
            p.add_argument("--mode", choices=schema.DRAFT_MODES, default=None,
                           help=f"drafting mode (default: npc_dossiers.yaml draft.mode, else {schema.DEFAULT_DRAFT_MODE})")
            p.add_argument("--chunk-chars", type=int, default=None,
                           help="chunked mode: chunk size limit in characters "
                                f"(default: npc_dossiers.yaml draft.chunk_chars, else {schema.DEFAULT_CHUNK_CHARS})")
            p.add_argument("--endpoints", nargs="+", default=None, metavar="URL")
            p.add_argument("--parallel", type=_positive_int, default=None, metavar="N")
            p.add_argument("--resume", nargs="?", const="", default=None, metavar="RUN_ID")
            # no parser default: precedence is flag > npc_dossiers.yaml draft.backend > schema
            add_backend_args(p, default_backend=None)
        if name == "npc-verify":
            p.add_argument("--name", nargs="+", default=None, metavar="NAME", help="limit to these NPCs")
            p.add_argument("--parallel", type=_positive_int, default=None, metavar="N",
                           help="local deterministic verification workers")
            p.add_argument("--resume", nargs="?", const="", default=None, metavar="RUN_ID")
            p.add_argument("--edits", default=None, metavar="FILE",
                           help="dry-run proposed draft edits: copy the drafts to a scratch dir, apply this JSON list of "
                                "{stem, old, new, count (default 1)} exact replacements there, and verify the copy; "
                                "default selection: the edited NPCs")
            p.add_argument("--apply", action="store_true",
                           help="with --edits, save the edited drafts only if verification passes")
        if name == "npc-publish":
            p.add_argument("--name", nargs="+", action="extend", default=None, metavar="NAME", help="publish these NPCs")
            p.add_argument("--plan", default=None, metavar="ID", help="the NPC delta plan with native review")
            p.add_argument("--preview-sha", default=None, metavar="SHA", help="confirm the saved publication preview")
            p.add_argument("--lineage-plan", default=None, metavar="PLAN_ID",
                           help="publish one signed rename/retire plan to the destination (spec 050)")
            p.add_argument("--json", action="store_true", help="emit machine-readable output on stdout")
            p.add_argument("--all", dest="all_", action="store_true",
                           help="range bootstrap only (with --since/--until): every NPC with a GM dossier in range")
            p.add_argument("--authored-all", action="store_true",
                           help="range bootstrap only (with --since/--until): every hand-built authored/<slug>.md")
            p.add_argument("--source", choices=npc_publish.SOURCES, default=None,
                           help="range bootstrap only: which source to publish when both GM and hand-built exist")
            p.add_argument("--force", action="store_true",
                           help="range bootstrap only: override foreign/hand-edited target (never bypasses verify or sign-off)")
        if name == "npc-compose":
            p.add_argument("--name", nargs="+", default=None, metavar="NAME", help="compose GM dossiers for these NPCs")
            p.add_argument("--init", nargs="+", default=None, metavar="NAME",
                           help="create an empty authored file for each name; composes nothing")
        if name == "synth":
            # Retired options (spec 034). They stay on the parser only so that `synth` can refuse them with the
            # message that names the replacement (schema.RETIRED_SYNTH_FLAGS) instead of argparse's generic one.
            p.add_argument("--world-state", default=None, metavar="FILE", help=argparse.SUPPRESS)
            p.add_argument("--campaign-state", default=None, metavar="FILE", help=argparse.SUPPRESS)
            p.add_argument("--parts", default=None, metavar="N", help=argparse.SUPPRESS)
            p.add_argument("--party-config", default=None, metavar="FILE",
                           help="party roster (party; default <config>/party.yaml)")
            p.add_argument("--planning-config", default=None, metavar="FILE",
                           help="tracked NPCs/factions and arc scores (planning; default <config>/planning.yaml)")
            p.add_argument("--authority-selection", default=None, metavar="SHA",
                           help="reviewed planning authority selection_sha256 (planning only)")
            p.add_argument("--audience", default="gm", metavar="TARGET",
                           help="authority audience: gm, players, characters, or character:<stable-id>")
            p.add_argument("--audit", nargs="+", default=None, metavar="FILE",
                           help="retired for campaign_state (the audit is `summary_native audit`); "
                                "refused for every document")
            p.add_argument("--track-file", metavar="FILE", action="append", default=None,
                           help="campaign_state only: tracking file (repeatable; use the same files as audit; "
                                "default: config/grounding.yaml campaign_state.track_files)")
            p.add_argument("--recent-chapters", type=int, default=None,
                           help=f"chapters counted back from the range end (default {schema.DEFAULT_RECENT_CHAPTERS}; 0 = all); "
                                "planning and world_state's Key NPCs; refused for party and campaign_state")
            p.add_argument("--recurring-min", type=int, default=None,
                           help=f"observations that make an entity recurring (default {schema.DEFAULT_RECURRING_MIN}); "
                                "planning and world_state's Key NPCs; refused for party and campaign_state")
            p.add_argument("--name", nargs="+", default=None, metavar="SUBJECT",
                           help="force-include dossiers by subject (planning; world_state: force-include "
                                "these global NPCs in Key NPCs); refused for party and campaign_state")
            p.add_argument("--fallback-npc-lines", action="store_true",
                           help="world_state and planning: when a selected NPC has no published, verified dossier, write a "
                                f"code-built line {schema.KEY_NPC_FALLBACK_MARK} instead of refusing "
                                "(per run; never read from config)")
            p.add_argument("--dump-only", action="store_true", help="write prompts and the record; make no model call")
            p.add_argument("--force", action="store_true", help="overwrite an existing draft")
            p.add_argument("--model", default=None,
                           help="model id (default: grounding.yaml summary_native.prose.model, "
                                f"else {schema.DEFAULT_PROSE_MODEL})")
            p.add_argument("--max-tokens", type=_positive_int, default=None,
                           help="max_tokens per call (default: grounding.yaml summary_native.max_tokens, "
                                f"else {schema.DEFAULT_SYNTH_MAX_TOKENS})")
            # no parser default: every document resolves flag > grounding.yaml summary_native.prose > schema
            add_backend_args(p, default_backend=None)
        if name == "compare":
            p.add_argument("--live", required=True, metavar="FILE", help="the live grounding document to compare against")
    authority = sub.add_parser("authority", help="campaign-local reviewed authority ledger")
    authority_sub = authority.add_subparsers(dest="authority_command", required=True)
    init = authority_sub.add_parser("init", help="create docs/authority.yaml")
    init.add_argument("--campaign-dir", default=None, metavar="DIR")
    init.add_argument("--config", default=None, metavar="PATH")
    init.add_argument("--json", action="store_true", help="emit stable JSON envelope")
    init.add_argument("--campaign", default=None, help="stable campaign id (default: campaign directory name)")
    validate_authority = authority_sub.add_parser("validate", help="strictly validate ledger and transaction state")
    validate_authority.add_argument("--campaign-dir", default=None, metavar="DIR")
    validate_authority.add_argument("--config", default=None, metavar="PATH")
    validate_authority.add_argument("--json", action="store_true", help="emit stable JSON envelope")
    status_authority = authority_sub.add_parser("status", help="show ledger revision and recovery status")
    status_authority.add_argument("--campaign-dir", default=None, metavar="DIR")
    status_authority.add_argument("--config", default=None, metavar="PATH")
    status_authority.add_argument("--json", action="store_true", help="emit stable JSON envelope")
    for name in ("list", "validate", "status"):
        if name in {"validate", "status"}:
            continue
        command = authority_sub.add_parser(name)
        command.add_argument("--campaign-dir", default=None)
        command.add_argument("--config", default=None, metavar="PATH")
        command.add_argument("--json", action="store_true")
        command.add_argument("--status", default=None)
    for name in ("show", "history", "propose", "apply", "withdraw", "recover"):
        command = authority_sub.add_parser(name)
        command.add_argument("id")
        command.add_argument("--campaign-dir", default=None)
        command.add_argument("--config", default=None, metavar="PATH")
        command.add_argument("--json", action="store_true")
        if name == "propose": command.add_argument("--summaries-dir", default=None)
        if name == "apply": command.add_argument("--proposal-sha256", required=True)
        if name == "withdraw": command.add_argument("--reason", required=True)
    conflicts = authority_sub.add_parser("conflicts", help="list reviewed authority conflicts")
    conflicts.add_argument("--campaign-dir", default=None)
    conflicts.add_argument("--config", default=None, metavar="PATH")
    conflicts.add_argument("--json", action="store_true")
    conflicts.add_argument("--status", default=None)
    conflict = authority_sub.add_parser("conflict", help="inspect or resolve one authority conflict")
    conflict_sub = conflict.add_subparsers(dest="authority_conflict_command", required=True)
    conflict_history = conflict_sub.add_parser("history")
    conflict_history.add_argument("id")
    conflict_history.add_argument("--campaign-dir", default=None)
    conflict_history.add_argument("--config", default=None, metavar="PATH")
    conflict_history.add_argument("--json", action="store_true")
    conflict_resolve = conflict_sub.add_parser("resolve")
    conflict_resolve.add_argument("id")
    conflict_resolve.add_argument("--resolution-record", required=True, metavar="FILE")
    conflict_resolve.add_argument("--expected-ledger-sha256", required=True)
    conflict_resolve.add_argument("--campaign-dir", default=None)
    conflict_resolve.add_argument("--config", default=None, metavar="PATH")
    conflict_resolve.add_argument("--json", action="store_true")
    conflict_dismiss = conflict_sub.add_parser("dismiss")
    conflict_dismiss.add_argument("id")
    conflict_dismiss.add_argument("--reason", required=True)
    conflict_dismiss.add_argument("--expected-ledger-sha256", required=True)
    conflict_dismiss.add_argument("--campaign-dir", default=None)
    conflict_dismiss.add_argument("--config", default=None, metavar="PATH")
    conflict_dismiss.add_argument("--json", action="store_true")
    conflict_identify = conflict_sub.add_parser("identify")
    conflict_identify.add_argument("id")
    conflict_identify.add_argument("--record", action="append", required=True, dest="record_ids")
    conflict_identify.add_argument("--basis", choices=("human_identified", "prose_candidate"), default="human_identified")
    conflict_identify.add_argument("--reason", required=True)
    conflict_identify.add_argument("--expected-ledger-sha256", required=True)
    conflict_identify.add_argument("--campaign-dir", default=None)
    conflict_identify.add_argument("--config", default=None, metavar="PATH")
    conflict_identify.add_argument("--json", action="store_true")
    record = authority_sub.add_parser("record")
    record_sub = record.add_subparsers(dest="record_command", required=True)
    stage = record_sub.add_parser("stage"); stage.add_argument("record_file"); stage.add_argument("--campaign-dir", default=None); stage.add_argument("--config", default=None, metavar="PATH"); stage.add_argument("--json", action="store_true")
    apply_stage = record_sub.add_parser("apply"); apply_stage.add_argument("stage_id"); apply_stage.add_argument("--stage-sha256", required=True); apply_stage.add_argument("--expected-ledger-sha256", required=True); apply_stage.add_argument("--campaign-dir", default=None); apply_stage.add_argument("--config", default=None, metavar="PATH"); apply_stage.add_argument("--json", action="store_true")
    retire = record_sub.add_parser("retire"); retire.add_argument("id"); retire.add_argument("--reason", required=True); retire.add_argument("--expected-revision", type=int, required=True); retire.add_argument("--expected-ledger-sha256", required=True); retire.add_argument("--campaign-dir", default=None); retire.add_argument("--config", default=None, metavar="PATH"); retire.add_argument("--json", action="store_true")
    notes_authority = authority_sub.add_parser("notes", help="preview explicit planning-note authority selection")
    notes_sub = notes_authority.add_subparsers(dest="authority_notes_command", required=True)
    preview = notes_sub.add_parser("preview")
    preview.add_argument("--campaign-dir", default=None)
    preview.add_argument("--config", default=None, metavar="PATH")
    preview.add_argument("--planning-config", default=None, metavar="FILE")
    preview.add_argument("--selector", action="append", default=None, metavar="ID=PATH",
                         help="deprecated explicit selector override for migration tests")
    preview.add_argument("--audience", default="gm")
    preview.add_argument("--json", action="store_true")
    from pipelines.summary_native.review.cli import add_parser as add_review_parser
    add_review_parser(sub)
    from pipelines.summary_native.cli_lineage import add_parser as add_lineage_parser
    add_lineage_parser(sub)
    from pipelines.summary_native.cli_correction import add_parser as add_correction_parser
    add_correction_parser(sub)
    from pipelines.summary_native.delta.cli import add_delta_parser
    add_delta_parser(sub)
    return parser


def _err(msg: str) -> int:
    print(f"Error: {msg}", file=sys.stderr)
    return 2


def _npc_publish_err(args, msg: str, exit_code: int = 1) -> int:
    print(f"Error: {msg}", file=sys.stderr)
    if getattr(args, "json", False):
        print(json.dumps({"error": msg, "exit_code": exit_code}, indent=2, sort_keys=True, ensure_ascii=False))
    return exit_code


def _grounding_group(config_file: Path, group: str) -> dict:
    gp = config_file.parent / "grounding.yaml"
    if not gp.is_file():
        return {}
    data = yaml.safe_load(gp.read_text(encoding="utf-8")) or {}
    section = data.get(group) if isinstance(data, dict) else None
    return section if isinstance(section, dict) else {}


def _grounding_section(config_file: Path) -> dict:
    return _grounding_group(config_file, "summary_native")


def _under(root: Path, value: str | Path) -> Path:
    return schema.resolve_under(root, value)


def _sha_if_file(path: Path | None) -> str | None:
    return corpus.sha256_file(path) if path is not None and path.is_file() else None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "promote":
        from pipelines.summary_native.promotion.cli import run as run_promotion
        return run_promotion(args)
    if args.command == "promotion":
        from pipelines.summary_native.promotion.cli import run_inspection
        return run_inspection(args)
    if args.command == "claims":
        from pipelines.summary_native.claims.cli import run as run_claims
        return run_claims(args.claims_args)
    if args.command == "authority":
        from pipelines.summary_native.authority_cli import run as run_authority
        return run_authority(args)
    if args.command == "review":
        from pipelines.summary_native.review.cli import run as run_review
        return run_review(args)
    if args.command == "npc-correction":
        from pipelines.summary_native.cli_correction import run as run_correction
        return run_correction(args)
    if args.command == "npc-lineage":
        from pipelines.summary_native.cli_lineage import run as run_lineage
        return run_lineage(args)
    if args.command == "delta":
        from pipelines.summary_native.delta.cli import run as run_delta
        return run_delta(args)
    if args.command == "synth" and synth.retired_flag_refusal(args):
        return _err(synth.retired_flag_refusal(args))  # before any config or corpus read: the flag is gone, whatever else is wrong
    if args.command == "synth" and args.track_file and args.doc != "campaign_state":
        return _err("--track-file applies to campaign_state only")
    if args.command == "thread-propose" and (args.since is None or args.until is None):
        return _err("thread-propose needs --since and --until: the thread notes of a chapter range, never all chapters")
    try:
        config_path = Path(args.config) if args.config else Path(find_default_config())
        root = campaign_root_for_config(config_path)
    except ConfigLocationError as e:
        return _err(str(e))
    if args.command == "npc-publish":
        from pipelines.summary_native.delta.cli_npc_publish import direct_publish
        from pipelines.summary_native.delta.publication_remote import DESTINATION_REL

        # Delta plan, lineage plan, or rangeless calls go through the reviewed remote service.
        if getattr(args, "lineage_plan", None) or args.plan or (args.since is None and args.until is None):
            return direct_publish(args, root)
        if args.preview_sha:
            return _npc_publish_err(
                args, "--preview-sha applies to --plan or --lineage-plan, not range publication", 2
            )
        if args.since is None or args.until is None:
            return _npc_publish_err(args, "range publication requires both --since and --until", 2)
        dest = root / DESTINATION_REL
        if dest.is_symlink() or dest.exists():
            return _npc_publish_err(
                args,
                f"this campaign uses a designated remote publication branch ({DESTINATION_REL}); "
                "local range publication is disabled. Use delta review handoff, then "
                "npc-publish --plan ID --name NAME.",
                1,
            )
    if args.command == "check-pointers":
        from pipelines.summary_native.pointers import check_paths
        document = _under(root, args.document)
        problems = check_paths(document, root)
        if problems:
            return _err("\n".join(problems))
        print(f"All reading-contract pointers resolve: {document}")
        return 0
    cfg = _grounding_section(config_path.expanduser().resolve())

    err_fn = (
        (lambda m: _npc_publish_err(args, m, 2))
        if (args.command == "npc-publish" and getattr(args, "json", False))
        else _err
    )
    summaries, why = resolve.resolve_summaries_dir(root, args.summaries_dir, cfg.get("summaries_dir"))
    if summaries is None:
        return err_fn(why.replace("the explicit summaries directory", "--summaries-dir"))
    out_root = _under(root, args.out_root or cfg.get("out_root") or schema.DEFAULT_OUT_ROOT)
    dup_threshold = (
        args.dup_threshold
        if args.dup_threshold is not None
        else float(cfg.get("dup_threshold", schema.DEFAULT_DUP_THRESHOLD))
    )

    registry_path = None
    if args.command != "compare":  # synth hashes the registry for its staleness check
        try:
            registry_path = resolve.resolve_registry_path(root, args.registry, cfg)
        except resolve.PathRefusal as e:
            return err_fn(str(e))
    try:
        canon_path = resolve.resolve_canon_path(root, out_root, args.canon, cfg)
    except resolve.PathRefusal as e:
        return err_fn(str(e))
    reg_obj = None
    if registry_path is not None and args.command in ("validate", "build", "npc-link", "npc-draft", "npc-compose", "npc-verify", "npc-publish"):
        try:
            reg_obj = load_registry(registry_path)
        except Exception as e:  # yaml.YAMLError, KeyError, AttributeError, TypeError, ValueError, OSError
            return err_fn(f"invalid entity registry {registry_path}: {type(e).__name__}: {e}")
    try:
        rulings = duplicates.load_rulings(canon_path)
    except (duplicates.RulingsError, ValueError, OSError) as e:
        return err_fn(str(e))
    grouper = duplicates.make_grouper(reg_obj)

    summaries_dir = _under(root, summaries)
    try:
        report = scan(
            summaries_dir, root, args.since, args.until,
            registry=reg_obj, rulings=rulings, dup_threshold=dup_threshold,
        )
        rng = report.range
        range_dir = out_root / f"ch{rng.since:03d}-{rng.until:03d}"
        corpus.check_not_foreign(range_dir)
        if args.command == "build" and not report.blocking_count:
            corpus.check_build_allowed(range_dir, args.force)  # pure; build_corpus guards once
        if args.command in ("validate", "build") and (args.command == "validate" or report.blocking_count):
            report.existing_corpus = corpus.describe_existing(range_dir, report, root)
    except (ValidationRefusal, corpus.CorpusError) as e:
        return err_fn(str(e))

    return _after_scan(args, root, config_path, cfg, report, range_dir, summaries_dir, registry_path, canon_path, grouper)


def _after_scan(args, root, config_path, cfg, report, range_dir, summaries_dir, registry_path, canon_path, grouper) -> int:
    if args.command == "extract":
        return _extract(args, root, config_path, cfg, report, range_dir, summaries_dir, registry_path)
    if args.command == "audit":
        return _audit(args, root, config_path, cfg, report, range_dir, summaries_dir, registry_path)
    if args.command == "synth":
        return _synth(args, root, config_path, cfg, report, range_dir, registry_path, summaries_dir)
    if args.command == "thread-propose":
        return _thread_propose(args, root, config_path, cfg, report, range_dir, registry_path)
    if args.command == "annotate":
        return annotate.run_annotate(
            args, range_dir=range_dir, summaries_dir=summaries_dir, registry_path=registry_path,
            players_path=_players_path(config_path), party_path=_party_path(config_path),
        )
    if args.command == "compare":
        return _compare(args, root, range_dir)
    if args.command in ("npc-draft", "npc-compose", "npc-verify", "npc-publish"):
        return _npc_stage(args, root, config_path, cfg, report, range_dir, registry_path, canon_path)
    if args.command == "npc-link":
        return _npc_link(args, root, config_path, report, range_dir, summaries_dir, registry_path, canon_path)
    range_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(range_dir / "validation_report.md", report.to_markdown())
    atomic_write_text(range_dir / "validation_report.json", report.to_json())
    print(report.to_markdown(), end="")
    if report.blocking_count:
        return 1
    if args.command == "validate":
        return 0

    try:
        corpus.build_corpus(
            summaries_dir,
            root,
            report,
            range_dir,
            force=args.force,
            grouper=grouper,
            registry_sha256=_sha_if_file(registry_path),
            canon_sha256=_sha_if_file(canon_path),
        )
    except corpus.CorpusError as e:
        return _err(str(e))
    return 0


def _npc_config(config_path: Path):
    """``<config>/npc_dossiers.yaml`` through the one strict model (npc_config.py).

    Raises ``ValueError`` for malformed YAML, an unknown key or an invalid value.
    """
    return npc_config.load_npc_dossiers_config(config_path.expanduser().resolve().parent / npc_config.NPC_DOSSIERS_CONFIG_FILENAME)


def _npc_root(args, root: Path, config_path: Path) -> Path:
    """``--npc-root`` > ``npc_dossiers.yaml npc_root`` > the schema default (the model's default)."""
    return _under(root, args.npc_root or _npc_config(config_path).npc_root)


def _positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return n


def _resolve_draft_args(args, config_path: Path) -> None:
    """Fill backend, model, mode and chunk size: flag > ``npc_dossiers.yaml draft:`` > schema.

    The schema model belongs to the schema backend. A different ``--backend`` with no ``--model``
    falls back to the command-wide default model rather than sending a Spark model id elsewhere.
    """
    draft = _npc_config(config_path).draft
    args.backend = args.backend or draft.backend
    legacy = (draft.effective_model() if args.backend == draft.backend else None) or DEFAULT_MODEL
    args.model = resolve_cli_model(args, legacy_default=legacy).effective_model
    args.mode = args.mode or draft.mode
    args.chunk_chars = args.chunk_chars if args.chunk_chars is not None else draft.chunk_chars
    if args.chunk_chars < 1:
        raise ValueError("--chunk-chars must be a positive integer")
    args.concurrency = resolve_concurrency(explicit=args.parallel, backend=args.backend, model=args.model)
    if args.endpoints and args.backend != "dgx":
        raise ValueError(f"--endpoints applies to --backend dgx only, not {args.backend}")


def _npc_link(args, root: Path, config_path: Path, report, range_dir: Path, summaries_dir: Path,
              registry_path, canon_path) -> int:
    """npc-link: deterministic, no model (contracts/cli.md)."""
    if report.blocking_count:
        print(report.to_markdown(), end="", file=sys.stderr)
        print("validation has blocking problems; fix the summaries, then build --force", file=sys.stderr)
        return 1
    try:
        manifest = corpus.load_manifest(range_dir, require_complete=True)
    except corpus.CorpusError as e:
        return _err(f"{e}; run `summary_native build`")
    stale = check_fresh(report, range_dir, root, manifest, registry_path)
    if stale:
        return _err(stale)

    rng = report.range
    try:
        out_dir = _npc_root(args, root, config_path) / f"ch{rng.since:03d}-{rng.until:03d}"
    except ValueError as e:
        return _err(str(e))
    existing = out_dir / npc_link.LINK_MANIFEST
    if existing.is_file():
        try:
            kind = json.loads(existing.read_text(encoding="utf-8")).get("kind")
        except (OSError, ValueError):
            kind = None
        if kind != "npc_link":
            return _err(f"{out_dir}: {npc_link.LINK_MANIFEST} is not an npc_link manifest; refusing to overwrite it")
        if not args.force:
            return _err(f"{out_dir}: linked output already exists; pass --force to rewrite it")
    elif (out_dir / npc_link.EVIDENCE_DIR).is_dir() and any((out_dir / npc_link.EVIDENCE_DIR).iterdir()) and not args.force:
        return _err(f"{out_dir}: evidence/ already exists without a link manifest; pass --force to rewrite it")

    try:
        reg_obj = load_registry(registry_path) if registry_path is not None else None
        rulings = duplicates.load_rulings(canon_path)
        wordlist, wordlist_sha = npc_forms.load_wordlist()
        players = load_players_config(config_path.expanduser().resolve().parent / PLAYERS_CONFIG_FILENAME)
        index = npc_forms.build_form_index(
            reg_obj, npc_forms.read_corpus_dossiers(range_dir), wordlist, rulings, players
        )
        files = [parse.parse_file(p, root) for p in sorted(report.input_files)]
        result = npc_link.link_with_findings(files, range_dir, index)
    except npc_forms.LinkRefusal as e:
        return _err(str(e))
    except (duplicates.RulingsError, corpus.CorpusError, ValueError, OSError) as e:
        return _err(str(e))

    npc_link.write_link_outputs(
        out_dir,
        result.dossiers,
        result.findings,
        {
            "range": {"since": rng.since, "until": rng.until},
            "corpus_manifest_sha256": corpus.sha256_file(range_dir / "manifest.json"),
            "registry_sha256": _sha_if_file(registry_path),
            "canon_sha256": _sha_if_file(canon_path),
            "wordlist_sha256": wordlist_sha,
            "players_sha256": _sha_if_file(config_path.expanduser().resolve().parent / PLAYERS_CONFIG_FILENAME),
        },
        result.counts,
    )
    c = result.counts
    print(f"NPCs linked: {c['npcs']}")
    print(f"scenes linked: {c['scenes']}")
    print(f"moments linked: {c['moments']}")
    print(f"withheld forms: {c['ambiguous']} ambiguous, {c['generic_unruled']} generic (unruled), "
          f"{c['generic_never']} generic (ruled never)")
    print(f"evidence: {schema.display_path(out_dir / npc_link.EVIDENCE_DIR, root)}")
    if c["ambiguous"] or c["generic_unruled"]:
        print(
            f"warning: {c['ambiguous']} ambiguous, {c['generic_unruled']} generic (unruled) name forms "
            f"withheld from linking — see {schema.display_path(out_dir / npc_link.LINK_REPORT_MD, root)}",
            file=sys.stderr,
        )
    return 0


def _npc_stage(args, root: Path, config_path: Path, cfg: dict, report, range_dir: Path, registry_path, canon_path) -> int:
    """npc-draft and npc-compose (contracts/cli.md)."""
    rng = report.range
    try:
        npc_range_dir = _npc_root(args, root, config_path) / f"ch{rng.since:03d}-{rng.until:03d}"
    except ValueError as e:
        return _err(str(e))
    try:
        reg_obj = load_registry(registry_path) if registry_path is not None else None
    except Exception as e:  # noqa: BLE001 - same breadth as main()
        return _err(f"invalid entity registry {registry_path}: {type(e).__name__}: {e}")
    registry_npcs = tuple(e.name for e in reg_obj.entities if e.type == "npc") if reg_obj else ()
    aliases = {
        a.casefold(): e.name for e in (reg_obj.entities if reg_obj else ()) if e.type == "npc" for a in e.aliases
    }
    if args.command == "npc-compose":
        return _npc_compose(args, root, report, npc_range_dir, registry_npcs)
    if args.command == "npc-publish":
        return _npc_publish(args, root, report, npc_range_dir, aliases, registry_npcs)
    if args.command == "npc-verify":
        return _npc_verify(args, root, report, npc_range_dir, aliases)
    if args.resume is not None and args.force:
        return _err("--resume cannot be combined with --force")
    if args.resume is not None and args.dump_only:
        return _err("--resume cannot be combined with --dump-only")
    try:
        _resolve_draft_args(args, config_path)
    except ValueError as e:
        return _err(str(e))
    return npc_draft.run_draft(
        args,
        root=root,
        range_dir=range_dir,
        npc_range_dir=npc_range_dir,
        report=report,
        registry_path=registry_path,
        canon_path=canon_path,
        players_path=config_path.expanduser().resolve().parent / PLAYERS_CONFIG_FILENAME,
        registry_npcs=registry_npcs,
        registry_aliases=aliases,
        recent_chapters=args.recent_chapters,
        recurring_min=args.recurring_min,
        # flag > npc_dossiers.yaml > schema (grounding.yaml summary_native belongs to 031's synth)
        default_recent=_npc_config(config_path).recent_chapters,
        default_recurring=_npc_config(config_path).recurring_min,
    )


def _verify_inputs(root: Path, report, draft_dir: Path, evidence: dict, stems: list[str]):
    """Read-only verification inputs, including optional hand-authored manuals."""
    manuals = {
        stem: npc_authored.load_manual(
            npc_compose.authored_path_for(root, evidence[stem].subject), evidence[stem].subject)
        for stem in stems
    }
    ctx = npc_verify.load_context(root, report)
    corpus, summaries = ctx
    summaries_hash = hashlib.sha256(summaries.encode("utf-8")).hexdigest()
    corpus_targets = sorted(corpus.targets)
    keys = {
        stem: hashlib.sha256(json.dumps({
            "revision": npc_verify.VERIFIER_REVISION,
            "draft": (draft_dir / f"{stem}.md").read_text(encoding="utf-8"),
            "evidence": evidence[stem].sha256,
            "manual": manuals[stem],
            "corpus_targets": corpus_targets,
            "summaries": summaries_hash,
        }, sort_keys=True).encode("utf-8")).hexdigest()
        for stem in stems
    }
    return manuals, ctx, keys


def _verification_inputs_or_error(root: Path, report, draft_dir: Path, evidence: dict, stems: list[str]):
    try:
        return _verify_inputs(root, report, draft_dir, evidence, stems), None
    except (npc_authored.AuthoredError, ValueError, OSError) as error:
        return None, str(error)


def _scratch_with_edits(edits_path: Path, draft_dir: Path, drafted: list[str], *,
                        apply: bool = False) -> tuple[Path, dict[str, bytes]]:
    """Copy ``draft_dir`` to a fresh scratch dir and apply exact-count edits there.

    Each edit is ``{"stem", "old", "new", "count"=1}``; ``old`` must occur exactly
    ``count`` times in the draft at the moment the edit is applied (edits apply in
    file order).  Every problem is collected and reported together; on any
    problem nothing is verified.  The real draft directory is only read.
    """
    import shutil
    import tempfile

    try:
        edit_bytes = edits_path.read_bytes()
        raw = json.loads(edit_bytes.decode("utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"--edits {edits_path}: {e}") from e
    edits = raw.get("edits") if isinstance(raw, dict) else raw
    if not isinstance(edits, list) or not edits:
        raise ValueError(f"--edits {edits_path}: expected a nonempty JSON list of edits")
    problems = []
    for index, edit in enumerate(edits, 1):
        if (not isinstance(edit, dict) or not isinstance(edit.get("stem"), str) or not isinstance(edit.get("old"), str)
                or not edit["old"] or not isinstance(edit.get("new"), str)
                or not isinstance(edit.get("count", 1), int) or edit.get("count", 1) < 1):
            problems.append(f"edit {index}: needs string stem, nonempty string old, string new, positive int count")
        elif edit["stem"] not in drafted:
            problems.append(f"edit {index}: no draft dossier {edit['stem']!r} in range")
    if problems:
        raise ValueError("invalid --edits:\n  " + "\n  ".join(problems))
    scratch = Path(tempfile.mkdtemp(prefix="npc-verify-edits-")) / draft_dir.name
    shutil.copytree(draft_dir, scratch, ignore=shutil.ignore_patterns("*.verify.md"))
    originals: dict[str, bytes] = {}
    texts: dict[str, str] = {}
    for index, edit in enumerate(edits, 1):
        stem, count = edit["stem"], edit.get("count", 1)
        if stem not in originals:
            originals[stem] = (scratch / f"{stem}.md").read_bytes()
        text = texts[stem] if stem in texts else originals[stem].decode("utf-8")
        found = text.count(edit["old"])
        if found != count:
            problems.append(f"edit {index} ({stem}): old text occurs {found}x, expected {count}x")
            continue
        texts[stem] = text.replace(edit["old"], edit["new"])
    if apply:
        digest = hashlib.sha256(edit_bytes).hexdigest()
        for stem, text in texts.items():
            header, separator, body = text.partition("\n## ")
            original_header = originals[stem].decode("utf-8").partition("\n## ")[0]
            first, newline, rest = header.partition("\n")
            if (header != original_header or not separator
                    or not first.startswith("<!-- summary_native npc draft |") or not first.endswith(" -->")):
                problems.append(f"{stem}: --apply requires an unchanged draft provenance and evidence header")
                continue
            outline_problems = synth.check_outline("## " + body, synth.load_outline("npc_dossier"))
            if outline_problems:
                problems.append(f"{stem}: {'; '.join(outline_problems)}")
                continue
            texts[stem] = (first.removesuffix(" -->") + f" | applied edits sha256: {digest} -->"
                           + newline + rest + separator + body)
    if problems:
        shutil.rmtree(scratch.parent, ignore_errors=True)
        raise ValueError("--edits did not apply; nothing verified:\n  " + "\n  ".join(problems))
    for stem, text in texts.items():
        atomic_write_text(scratch / f"{stem}.md", text)
    return scratch, originals


def _apply_verified_edits(live: Path, scratch: Path, originals: dict[str, bytes]) -> None:
    """Serialize apply operations and restore bytes on a failed replacement."""
    import fcntl
    import os

    directory_fd = os.open(live, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory_fd, fcntl.LOCK_EX)
        targets = []
        for stem, original in sorted(originals.items()):
            draft = live / f"{stem}.md"
            if draft.read_bytes() != original:
                raise ValueError(f"{stem}: draft changed while verifying edits")
            report = live / f"{stem}.verify.md"
            targets.append((draft, original, (scratch / draft.name).read_bytes()))
            targets.append((report, report.read_bytes() if report.exists() else None,
                            (scratch / report.name).read_bytes()))
        written = []
        try:
            for path, before, after in targets:
                if (path.read_bytes() if path.exists() else None) != before:
                    raise ValueError(f"{path.name}: changed while applying edits")
                atomic_write_bytes(path, after)
                written.append((path, before, after))
        except (OSError, ValueError) as exc:
            rollback_errors = []
            for path, before, after in reversed(written):
                try:
                    # Preserve independent changes from any writer that bypassed this lock.
                    if path.read_bytes() == after:
                        if before is None:
                            path.unlink()
                        else:
                            atomic_write_bytes(path, before)
                except OSError as rollback_error:
                    rollback_errors.append(f"{path.name}: {rollback_error}")
            if rollback_errors:
                raise OSError(f"{exc}; could not restore {', '.join(rollback_errors)}") from exc
            raise
    finally:
        os.close(directory_fd)


def _npc_verify(args, root: Path, report, npc_range_dir: Path, aliases: dict[str, str]) -> int:
    """Verify drafts deterministically and optionally apply an exact set of verified edits."""
    if args.apply and args.edits is None:
        return _err("--apply requires --edits FILE")
    if report.blocking_count:
        print(report.to_markdown(), end="", file=sys.stderr)
        print("validation has blocking problems; fix the summaries, then build --force", file=sys.stderr)
        return 1
    draft_dir = live_draft_dir = npc_range_dir / npc_draft.DRAFT_DIR
    originals: dict[str, bytes] = {}
    evidence = {e.stem: e for e in npc_link.read_evidence_files(npc_range_dir)}
    drafted = sorted(
        p.stem for p in draft_dir.glob("*.md")
        if not p.name.endswith((".incomplete.md", ".verify.md")) and p.stem in evidence
    ) if draft_dir.is_dir() else []
    by_subject = {e.subject.casefold(): e.stem for e in evidence.values()}
    stems = drafted
    if args.name:
        stems = []
        for name in args.name:
            key = name.strip().casefold()
            stem = by_subject.get(key) or by_subject.get(aliases.get(key, "").casefold())
            if stem is None:
                return _err(f"--name {name}: no evidence for this NPC in range")
            if stem not in drafted:
                return _err(f"--name {name}: no draft dossier in range; run `summary_native npc-draft`")
            if stem not in stems:
                stems.append(stem)
    if not stems:
        return _err("no draft dossiers in range; run `summary_native npc-draft`")
    verify_root = npc_range_dir / "verify_runs"
    if args.edits is not None:
        if args.resume is not None:
            return _err("--edits cannot be combined with --resume")
        try:
            draft_dir, originals = _scratch_with_edits(Path(args.edits), draft_dir, drafted, apply=args.apply)
            edited = sorted(originals)
        except ValueError as e:
            return _err(str(e))
        verify_root = draft_dir.parent / "verify_runs"
        if not args.name:
            stems = edited
        if args.apply and not set(edited).issubset(stems):
            return _err("--apply requires verification of every edited draft")
        status = "before applying" if args.apply else "real drafts untouched"
        print(f"verifying {len(edited)} edited draft(s) in scratch copy {draft_dir.parent}; {status}")
    input_values, input_error = _verification_inputs_or_error(root, report, draft_dir, evidence, stems)
    if input_error:
        return _err(input_error)
    manuals, ctx, item_keys = input_values
    if args.resume is not None:
        candidates = []
        for path in sorted(verify_root.glob("*/record.json"), reverse=True):
            try:
                candidate = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if candidate.get("operation") == "npc-verify":
                candidates.append((path, candidate))
        if args.resume:
            candidates = [(path, candidate) for path, candidate in candidates if candidate.get("run_id") == args.resume]
        else:
            candidates = [(path, candidate) for path, candidate in candidates if candidate.get("status") != "completed"]
        if len(candidates) != 1:
            return _err("resume requires exactly one compatible NPC verification run; pass --resume RUN_ID")
        run_path, journal = candidates[0]
        if journal.get("items") != [{"id": stem, "key": item_keys[stem]} for stem in sorted(stems)]:
            return _err("resume run selection or verification inputs are stale")
    else:
        run_dir = runs.new_run_dir(verify_root, "verify-" + runs.run_stamp(synth._utcnow()))
        run_id = run_dir.name
        run_path = run_dir / "record.json"
        journal = {
            "schema": 2, "run_id": run_id, "operation": "npc-verify", "status": "running",
            "items": [{"id": stem, "key": item_keys[stem]} for stem in sorted(stems)], "results": {},
        }
        atomic_write_text(run_path, json.dumps(journal, indent=2, sort_keys=True) + "\n")
    # A result entry is reusable only with all three pieces of evidence: the
    # matching item key, the durable result journal, and the verifier artifact.
    # This makes either side of the write crash race unfinished: a report with
    # no journal result and a journal result with no report are both rerun.
    def cached_result(stem: str):
        entry = journal.get("results", {}).get(stem)
        if isinstance(entry, dict) and isinstance(entry.get("result"), dict):
            result, key = entry["result"], entry.get("key")
        elif isinstance(entry, dict):  # schema-2 journals written before item keys
            result, key = entry, item_keys[stem]
        else:
            return None
        if key != item_keys[stem] or not (draft_dir / f"{stem}.verify.md").is_file():
            return None
        try:
            return npc_verify.VerificationResult.from_dict(result)
        except (TypeError, ValueError):
            return None

    cached = {stem: result for stem in sorted(stems) if (result := cached_result(stem)) is not None}

    # Verification deliberately remains model-free.  Materializing stable local
    # items gives it the same explicit selection and canonical commit contract
    # as remote operations without inventing a provider call.
    items = [WorkItem(stem, ordinal, "npc-verify") for ordinal, stem in enumerate(sorted(stems)) if stem not in cached]
    scheduler = Scheduler([EndpointState("local", args.parallel or 1)])

    def verify_item(item: WorkItem):
        ev = evidence[item.item_id]
        return npc_verify.verify_draft(draft_dir, item.item_id, ev.subject, ev, manuals[item.item_id], ctx)

    checked = scheduler.run_local(items, verify_item) if items else None
    if checked and checked.failures:
        return _err("local verification failed: " + "; ".join(
            f"{item.item_id}: {checked.failures[item.item_id].message}"
            for item in items if item.item_id in checked.failures
        ))
    results = dict(cached)
    if checked:
        results.update(checked.values)
    failed = 0
    totals = {k: 0 for k in npc_verify.FAIL_CODES}
    for stem in sorted(stems):
        ev = evidence[stem]
        result = results[stem]
        journal["results"][stem] = {"key": item_keys[stem], "result": result.to_dict()}
        print(f"{ev.subject}: {result.summary_line()}")
        for m in result.manual:
            if not m.cited:
                print(f'warning: {ev.subject}: manual edit {m.n} dropped \u2014 "{m.text}"', file=sys.stderr)
        failed += 0 if result.passed else 1
        for k in totals:
            totals[k] += result.counts.get(k, 0)
    print(f"verified {len(stems)} drafts: {len(stems) - failed} pass, {failed} fail"
          + ("" if not failed else " (" + ", ".join(f"{k} {n}" for k, n in totals.items() if n) + ")"))
    if args.apply and not failed:
        try:
            _apply_verified_edits(live_draft_dir, draft_dir, originals)
        except (OSError, ValueError) as exc:
            return _err(f"could not apply verified edits: {exc}")
        print(f"applied verified edits to {len(originals)} draft(s)")
    journal["status"] = "completed"
    journal["exit_code"] = schema.EXIT_VERIFY_FAILED if failed else 0
    atomic_write_text(run_path, json.dumps(journal, indent=2, sort_keys=True) + "\n")
    return journal["exit_code"]


def _npc_publish(args, root: Path, report, npc_range_dir: Path, aliases: dict[str, str], registry_npcs) -> int:
    """Range-based bootstrap/local npc-publish (before a remote publication branch is designated)."""
    if report.blocking_count:
        print(report.to_markdown(), end="", file=sys.stderr)
        return _npc_publish_err(
            args, "validation has blocking problems; fix the summaries, then build --force", 1
        )
    try:
        results = npc_publish.publish(
            root, npc_range_dir, names=args.name or (), all_=args.all_, authored_all=args.authored_all,
            source=args.source, force=args.force, aliases=aliases, registry_npcs=registry_npcs,
        )
    except npc_publish.PublishRefusal as e:
        return _npc_publish_err(args, str(e), 1)
    exit_code = 0 if all(r.published for r in results) else 2
    published_count = sum(1 for r in results if r.published)
    refused_count = sum(1 for r in results if not r.published)
    if refused_count == 0:
        publication_status = "complete"
    elif published_count > 0:
        publication_status = "partial"
    else:
        publication_status = "none"
    summary = f"published {published_count}, refused {refused_count} ({publication_status})"
    if getattr(args, "json", False):
        payload = {
            "mode": "range",
            "range": npc_range_dir.name,
            "publication_status": publication_status,
            "all_published": exit_code == 0,
            "published": published_count > 0,
            "published_count": published_count,
            "refused_count": refused_count,
            "summary": summary,
            "results": [
                {
                    "name": r.name,
                    "slug": r.slug,
                    "source": r.source,
                    "published": r.published,
                    "outcome": r.outcome,
                    "reason": r.reason,
                    "forced": list(r.forced),
                }
                for r in results
            ],
            "exit_code": exit_code,
        }
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        for r in results:
            print(r.line())
        print(f"Summary: {summary}")
    return exit_code


def _npc_compose(args, root: Path, report, npc_range_dir: Path, registry_npcs) -> int:
    if report.blocking_count:
        print(report.to_markdown(), end="", file=sys.stderr)
        print("validation has blocking problems; fix the summaries, then build --force", file=sys.stderr)
        return 1
    if args.init:
        if args.name:
            return _err("--init composes nothing; do not combine it with --name")
        known = {s.casefold(): s for s in npc_compose.known_npcs(npc_range_dir).values()}
        known.update({n.casefold(): n for n in registry_npcs})
        subjects, failed = [], False
        for name in args.init:
            subject = known.get(name.strip().casefold())
            if subject is None:
                print(f"Error: {name}: not a known NPC (no evidence in this range, not a registry NPC)", file=sys.stderr)
                failed = True
            else:
                subjects.append(subject)
        for subject, error in npc_compose.init(root, subjects):
            if error:
                print(f"Error: {error}", file=sys.stderr)
                failed = True
            else:
                print(f"created {schema.display_path(npc_compose.authored_path_for(root, subject), root)}")
        return 2 if failed else 0
    try:
        results = npc_compose.compose_many(root, npc_range_dir, args.name)
    except npc_compose.ComposeRefusal as e:
        return _err(str(e))
    for r in results:
        if r.hand_edited:
            print(npc_compose.hand_edit_warning(r, root), file=sys.stderr)
        print(f"{r.subject}: composed {schema.display_path(r.out_path, root)}")
    return 0


def _players_path(config_path: Path) -> Path:
    return config_path.expanduser().resolve().parent / PLAYERS_CONFIG_FILENAME


def _party_path(config_path: Path) -> Path | None:
    candidate = config_path.expanduser().resolve().parent / PARTY_CONFIG_FILENAME
    return candidate if candidate.is_file() else None


def _extract(args, root: Path, config_path: Path, cfg: dict, report, range_dir: Path, summaries_dir: Path,
             registry_path) -> int:
    """extract: the map step. flag > grounding.yaml summary_native.extract > schema (contracts/cli.md)."""
    if args.rechunk is not None and args.resume is not None:
        return _err("--resume cannot be combined with --rechunk")
    if args.resume is not None and args.force:
        return _err("--resume cannot be combined with --force")
    if args.resume is not None and args.dump_only:
        return _err("--resume cannot be combined with --dump-only")
    try:
        settings = resolve.resolve_extract(cfg, backend=args.backend, model=args.model, chunk_chars=args.chunk_chars)
        args.backend, args.model = settings.backend, settings.model
        args.model = resolve_cli_model(args, legacy_default=DEFAULT_MODEL).effective_model
        args.concurrency = resolve_concurrency(explicit=args.parallel, backend=args.backend, model=args.model)
    except ValueError as e:  # ConfigRefusal is a ValueError
        return _err(str(e))
    try:
        _prepare_audience_inputs(args, root)
    except ValueError as e:
        return _err(str(e))
    return extract.run_extract(
        args,
        root=root,
        range_dir=range_dir,
        report=report,
        summaries_dir=summaries_dir,
        registry_path=registry_path,
        players_path=_players_path(config_path),
        settings=settings,
    )


def _prepare_audience_inputs(args, root: Path) -> None:
    """Bind non-GM work to one locked, digestable authority snapshot.

    A non-GM target never falls through to the historic corpus.  The evidence
    object is deliberately ephemeral: only its digest is persisted in cache
    and run identities while prompt construction sees its authorized bytes.
    """
    audience = getattr(args, "audience", "gm")
    from pipelines.summary_native.authority import AuthorityError, load_ledger
    from pipelines.summary_native.authority_inputs import audience_snapshot
    if audience not in {"gm", "players", "characters"} and not audience.startswith("character:"):
        raise ValueError("--audience must be gm, players, characters, or character:<stable-id>")
    ledger = load_ledger(root, required=audience != "gm")
    if ledger is None:
        args.authority_manifest = None
        args.authority_evidence = None
        return
    try:
        _, args.authority_evidence, args.authority_manifest = audience_snapshot(
            root, audience=audience, since=getattr(args, "since", None), until=getattr(args, "until", None),
        )
    except AuthorityError:
        # Non-GM errors intentionally do not echo record names, raw source
        # paths, or adjacent text.
        if audience != "gm":
            raise ValueError("authority support is incomplete or unavailable for this audience") from None
        raise
    if audience != "gm" and not args.authority_evidence.sections:
        raise ValueError("no complete authorized support exists for this audience")
    args.authority_filtered_payload_digest = args.authority_evidence.payload_digest if args.authority_evidence else None
    args.authority_policy_version = (args.authority_manifest or {}).get("authority_policy")
    args.authority_records_digest = freshness.authority_manifest_sha256(args.authority_manifest)
    args.authority_source_digest = (args.authority_manifest or {}).get("ledger_sha256")


def _tracking_files(args, config_path: Path) -> list[str]:
    if args.track_file:
        return args.track_file
    configured = _grounding_group(config_path.expanduser().resolve(), "campaign_state")
    return configured.get("track_files") or []


def _audit(args, root: Path, config_path: Path, cfg: dict, report, range_dir: Path, summaries_dir: Path,
           registry_path) -> int:
    """audit: judge each tracking item. Backend family and defaults are extract's (contracts/cli.md);
    track files: --track-file (repeatable) > grounding.yaml campaign_state.track_files."""
    if args.resume is not None and args.force:
        return _err("--resume cannot be combined with --force")
    if args.resume is not None and args.dump_only:
        return _err("--resume cannot be combined with --dump-only")
    try:
        settings = resolve.resolve_extract(cfg, backend=args.backend, model=args.model)
        args.backend, args.model = settings.backend, settings.model
        args.model = resolve_cli_model(args, legacy_default=DEFAULT_MODEL).effective_model
        args.concurrency = resolve_concurrency(explicit=args.parallel, backend=args.backend, model=args.model)
    except ValueError as e:
        return _err(str(e))
    track_files = [_under(root, t) for t in _tracking_files(args, config_path)]
    return audit.run_audit(
        args,
        root=root,
        range_dir=range_dir,
        report=report,
        summaries_dir=summaries_dir,
        registry_path=registry_path,
        players_path=_players_path(config_path),
        settings=settings,
        track_files=track_files,
        candidates_n=args.candidates,
    )


def _synth(args, root: Path, config_path: Path, cfg: dict, report, range_dir: Path, registry_path,
           summaries_dir: Path) -> int:
    try:
        args.max_tokens = resolve.resolve_synth_max_tokens(cfg, explicit=args.max_tokens)
        # every document: flag > grounding.yaml summary_native.prose > schema.
        prose = resolve.resolve_prose(
            cfg, backend=args.backend, model=args.model, effort=getattr(args, "claude_code_effort", None))
        args.backend, args.model, args.claude_code_effort = prose.backend, prose.model, prose.effort
        budgets = {"party": prose.party_budgets, "planning": prose.planning_budgets}.get(args.doc, prose.budgets)
        args.model = resolve_cli_model(args, legacy_default=DEFAULT_MODEL).effective_model
    except ValueError as e:
        return _err(str(e))
    track = _tracking_files(args, config_path) if args.doc == "campaign_state" else []
    npc_root = None
    thread_registry_path = None
    thread_proposals_path = None
    if args.doc in ("world_state", "planning"):
        try:
            npc_root = _npc_root(args, root, config_path)
        except ValueError as e:  # a malformed npc_dossiers.yaml
            return _err(str(e))
    if args.doc in ("planning", "campaign_state"):
        # Thread identity is the GM's registry; where it lives is projections.yaml's `stores` (as thread-propose reads it).
        projection_path = config_path.expanduser().resolve().parent / PROJECTION_CONFIG_FILENAME
        try:
            if getattr(args, "audience", "gm") != "gm":
                # This config names the thread store, so it is itself a
                # restricted deterministic input.  Resolve it before any raw
                # projection loader can inspect campaign bytes.
                from pipelines.summary_native.authority_inputs import support_snapshot
                snap = support_snapshot(root, audience=args.audience, required=[projection_path],
                                        since=getattr(args, "since", None), until=getattr(args, "until", None))
                stores = ProjectionConfig.model_validate(yaml.safe_load(snap.text_for(projection_path)) or {}).stores
            else:
                stores = load_projection_config(projection_path).stores
        except ValueError as e:  # ConfigRefusal, malformed YAML and pydantic's ValidationError are ValueErrors
            return _err(str(e))
        thread_registry_path = _under(root, stores.thread_registry)
        thread_proposals_path = _under(root, stores.thread_proposals)
    return synth.run_synth(
        args,
        root=root,
        registry_path=registry_path,
        range_dir=range_dir,
        report=report,
        audit_default=[str(t) for t in track],
        config_dir=config_path.expanduser().resolve().parent,
        recent_chapters=_pick(args.recent_chapters, cfg, "recent_chapters", schema.DEFAULT_RECENT_CHAPTERS),
        recurring_min=_pick(args.recurring_min, cfg, "recurring_min", schema.DEFAULT_RECURRING_MIN),
        summaries_dir=summaries_dir,
        players_path=_players_path(config_path),
        budgets=budgets,
        npc_root=npc_root,
        thread_registry_path=thread_registry_path,
        thread_proposals_path=thread_proposals_path,
    )


def _thread_propose(args, root: Path, config_path: Path, cfg: dict, report, range_dir: Path, registry_path) -> int:
    """thread-propose: prose backend defaults (flag > grounding.yaml summary_native.prose > schema); the thread
    registry and the proposals file come from ``projections.yaml`` ``stores`` (contracts/cli.md)."""
    try:
        prose = resolve.resolve_prose(
            cfg, backend=args.backend, model=args.model, effort=getattr(args, "claude_code_effort", None))
        args.backend, args.model, args.claude_code_effort = prose.backend, prose.model, prose.effort
        args.model = resolve_cli_model(args, legacy_default=DEFAULT_MODEL).effective_model
        stores = load_projection_config(config_path.expanduser().resolve().parent / PROJECTION_CONFIG_FILENAME).stores
    except ValueError as e:  # ConfigRefusal, malformed YAML and pydantic's ValidationError are ValueErrors
        return _err(str(e))
    return thread_propose.run_thread_propose(
        args,
        root=root,
        range_dir=range_dir,
        report=report,
        entity_registry_path=registry_path,
        players_path=_players_path(config_path),
        thread_registry_path=_under(root, stores.thread_registry),
        proposals_path=_under(root, stores.thread_proposals),
        max_input_chars=args.max_input_chars or schema.DEFAULT_THREAD_PROPOSE_MAX_INPUT_CHARS,
    )


def _pick(flag, cfg: dict, key: str, default: int) -> int:
    return int(flag if flag is not None else cfg.get(key, default))


def _compare(args, root: Path, range_dir: Path) -> int:
    draft = schema.draft_dir(range_dir, args.doc) / f"{args.doc}.draft.md"
    live = _under(root, args.live)
    if not draft.is_file():
        return _err(f"no draft file at {draft}")
    from campaignlib.grounding_bundle import classify_managed_path, open_grounding_snapshot

    member = classify_managed_path(live, root)
    if member is not None:
        with open_grounding_snapshot(root, [member]) as snapshot:
            live_text = snapshot.read(member).decode("utf-8")
    else:
        if not live.is_file():
            return _err(f"no live file at {live}")
        live_text = live.read_text(encoding="utf-8")
    rep = compare_mod.compare(
        draft.read_text(encoding="utf-8"),
        live_text,
        draft_name=draft.name,
        live_name=live.name,
    )
    out = schema.draft_dir(range_dir, args.doc) / f"{args.doc}.vs-live.diff"
    atomic_write_text(out, rep.diff)
    print(rep.to_text(), end="")
    print(f"diff: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
