"""CLI subparser registration and handlers for `summary_native epistemic`."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

from campaignlib import DEFAULT_MODEL, add_backend_args
from campaignlib.api.client import (
    resolve_cli_agy_effort,
    resolve_cli_claude_effort,
    resolve_cli_claude_thinking,
    resolve_cli_model,
    resolve_cli_reasoning,
)
from campaignlib.config import ConfigLocationError, campaign_root_for_config, find_default_config
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_OK,
    EPISTEMIC_VIOLATION,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.extract import (
    DEFAULT_EXTRACT_MAX_TOKENS,
    extract_chapter_epistemic,
)
from pipelines.summary_native.epistemic.query import (
    query_epistemic_ledger,
    validate_query_mode_selection,
)
from pipelines.summary_native.epistemic.service import (
    approve_chapter,
    check_epistemic_ledger,
    init_epistemic_ledger,
    sync_epistemic_vocab,
)


def _add_scope_args(parser: Any) -> None:
    parser.add_argument("--campaign-dir", default=None, metavar="DIR", help="explicit campaign root directory")
    parser.add_argument(
        "--config",
        default=None,
        metavar="PATH",
        help="path to config/config.yaml (auto-detected from working directory when omitted)",
    )
    parser.add_argument("--json", action="store_true", help="emit stable JSON envelope on stdout")


def add_parser(subparsers: Any) -> None:
    """Register `epistemic` (`init`, `extract`, `approve`, `check`, `query`) under `summary_native`."""
    epistemic = subparsers.add_parser(
        "epistemic",
        help="advisory closed-schema epistemic continuity ledger (Lean 4 verified)",
    )
    commands = epistemic.add_subparsers(dest="epistemic_command", required=True)

    init_cmd = commands.add_parser(
        "init",
        help="initialize closed epistemic vocabulary, baseline Lean 4 proofs, and integrity locks",
    )
    init_cmd.add_argument(
        "--sync",
        action="store_true",
        help="refresh closed vocabulary from entity_registry.yaml + secrets.yaml while re-verifying locked chapters",
    )
    _add_scope_args(init_cmd)

    extract_cmd = commands.add_parser(
        "extract",
        help="extract candidate single-chapter epistemic events and print a compact GM review sheet",
    )
    extract_cmd.add_argument(
        "--chapter",
        type=int,
        required=True,
        metavar="N",
        help="positive chapter number to extract",
    )
    extract_cmd.add_argument(
        "--summary",
        default=None,
        metavar="PATH",
        help="explicit path to the reviewed chapter summary .md file",
    )
    extract_cmd.add_argument(
        "--summaries-dir",
        default=None,
        metavar="DIR",
        help="directory of reviewed chapter summaries (default: <campaign-dir>/docs/summaries)",
    )
    extract_cmd.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing unlocked docs/epistemic/chapters/chNNN.json",
    )
    extract_cmd.add_argument(
        "--dump-only",
        action="store_true",
        help="write prompts and run metadata under docs/epistemic/runs/ without calling any model",
    )
    extract_cmd.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_EXTRACT_MAX_TOKENS,
        metavar="TOKENS",
        help=f"maximum output tokens for the extraction call (default: {DEFAULT_EXTRACT_MAX_TOKENS})",
    )
    extract_cmd.add_argument(
        "--model",
        default=None,
        metavar="MODEL",
        help="model identifier (resolved via campaignlib unified backend seam)",
    )
    add_backend_args(extract_cmd, default_backend=None)
    _add_scope_args(extract_cmd)

    approve_cmd = commands.add_parser(
        "approve",
        help="validate a chapter epistemic event record against locked history and pin its SHA-256 lock",
    )
    approve_cmd.add_argument(
        "--chapter",
        type=int,
        required=True,
        metavar="N",
        help="positive chapter number to validate and lock",
    )
    approve_cmd.add_argument(
        "--file",
        default=None,
        metavar="PATH",
        help="optional path to candidate chapter JSON (normalized into docs/epistemic/chapters/chNNN.json)",
    )
    _add_scope_args(approve_cmd)

    check_cmd = commands.add_parser(
        "check",
        help="verify all SHA-256 integrity locks and re-verify Lean 4 proofs across all approved chapters",
    )
    _add_scope_args(check_cmd)

    query_cmd = commands.add_parser(
        "query",
        help="run verified 'Who Knows What?' and faction-asymmetry session-prep queries",
    )
    query_cmd.add_argument(
        "--secret",
        default=None,
        metavar="SECRET_ID",
        help="query knowers, active/superseded deceptions, and faction breakdown for SECRET_ID",
    )
    query_cmd.add_argument(
        "--actor",
        default=None,
        metavar="NAME",
        help="query known secrets, active/superseded false beliefs, and unknown secrets for actor NAME or alias",
    )
    query_cmd.add_argument(
        "--faction",
        default=None,
        metavar="NAME",
        help="query member roster, internal faction asymmetries, and uniform/unknown secrets for faction NAME",
    )
    query_cmd.add_argument(
        "--matrix",
        action="store_true",
        help="render compact Markdown Secret x Faction and Secret x Knowers/Deceptions prep tables",
    )
    query_cmd.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="evaluate all on-disk chapters in a read-only ephemeral preview (stamped verified: false)",
    )
    _add_scope_args(query_cmd)


def _validate_explicit_config(config_arg: str) -> Path:
    cfg_candidate = Path(config_arg).expanduser()
    if cfg_candidate.is_symlink():
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Symlink refused for --config: {config_arg}",
            exit_code=EXIT_USAGE,
            details={"config": str(config_arg)},
        )
    resolved_cfg = cfg_candidate.resolve()
    if not resolved_cfg.is_file():
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Config file does not exist: {config_arg}",
            exit_code=EXIT_USAGE,
            details={"config": str(config_arg)},
        )
    return resolved_cfg


def resolve_campaign_dir(args: Any) -> Path:
    """Resolve `<campaign-dir>` from `--campaign-dir` and/or `--config` (`find_default_config()`)."""
    campaign_arg = getattr(args, "campaign_dir", None)
    config_arg = getattr(args, "config", None)
    if campaign_arg:
        raw_campaign = Path(campaign_arg).expanduser()
        if raw_campaign.is_symlink():
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Symlink refused for --campaign-dir: {campaign_arg}",
                exit_code=EXIT_USAGE,
                details={"campaign_dir": str(campaign_arg)},
            )
        campaign_dir = raw_campaign.resolve()
        if not campaign_dir.is_dir():
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Campaign directory does not exist: {campaign_dir}",
                exit_code=EXIT_USAGE,
                details={"campaign_dir": str(campaign_dir)},
            )
        if config_arg:
            resolved_cfg = _validate_explicit_config(config_arg)
            try:
                config_root = campaign_root_for_config(resolved_cfg)
            except ConfigLocationError as exc:
                raise EpistemicError(EPISTEMIC_CONFIG_ERROR, str(exc), exit_code=EXIT_USAGE) from exc
            if config_root.resolve() != campaign_dir:
                raise EpistemicError(
                    EPISTEMIC_CONFIG_ERROR,
                    "--config and --campaign-dir name different campaigns",
                    exit_code=EXIT_USAGE,
                    details={"campaign_dir": str(campaign_dir), "config_root": str(config_root)},
                )
        return campaign_dir

    try:
        resolved_cfg = (
            _validate_explicit_config(config_arg)
            if config_arg
            else Path(find_default_config()).resolve()
        )
        return campaign_root_for_config(resolved_cfg)
    except ConfigLocationError as exc:
        raise EpistemicError(EPISTEMIC_CONFIG_ERROR, str(exc), exit_code=EXIT_USAGE) from exc


def _emit(
    args: Any,
    *,
    ok: bool,
    code: str,
    message: str,
    exit_code: int,
    data: dict[str, Any] | None = None,
) -> int:
    payload_data = dict(data) if data else ({} if ok else {"refused": message})
    if getattr(args, "json", False):
        envelope = {
            "ok": ok,
            "code": code,
            "message": message,
            "data": payload_data,
        }
        print(json.dumps(envelope, sort_keys=True))
    elif ok:
        print(message)
    else:
        print(f"Error [{code}]: {message}", file=sys.stderr)
        if code == EPISTEMIC_VIOLATION and isinstance(data, dict):
            for item in data.get("violations", ()):
                if isinstance(item, dict) and item.get("message"):
                    print(f"  - {item['message']}", file=sys.stderr)
    return exit_code


def run(args: Any) -> int:
    """Dispatch `summary_native epistemic <subcommand>`."""
    try:
        subcmd = getattr(args, "epistemic_command", None)
        if subcmd == "query":
            validate_query_mode_selection(
                secret=getattr(args, "secret", None),
                actor=getattr(args, "actor", None),
                faction=getattr(args, "faction", None),
                matrix=bool(getattr(args, "matrix", False)),
            )
        campaign_dir = resolve_campaign_dir(args)
        if subcmd == "init":
            if getattr(args, "sync", False):
                result = sync_epistemic_vocab(campaign_dir)
                msg = (
                    f"Synced epistemic vocabulary at {campaign_dir} "
                    f"({result['actors_count']} actors, {result['factions_count']} factions, "
                    f"{result['secrets_count']} secrets; {len(result['approved_chapters'])} approved chapter(s) re-verified)."
                )
            else:
                result = init_epistemic_ledger(campaign_dir)
                msg = (
                    f"Initialized epistemic ledger at {campaign_dir} "
                    f"({result['actors_count']} actors, {result['factions_count']} factions, "
                    f"{result['secrets_count']} secrets; {len(result['locked_files'])} files locked)."
                )
            return _emit(args, ok=True, code=EPISTEMIC_OK, message=msg, exit_code=EXIT_OK, data=result)

        if subcmd == "extract":
            try:
                model_intent = resolve_cli_model(args, legacy_default=DEFAULT_MODEL)
                resolve_cli_reasoning(args)
                resolve_cli_claude_effort(args)
                resolve_cli_claude_thinking(args)
                resolve_cli_agy_effort(args)
            except ValueError as exc:
                raise EpistemicError(EPISTEMIC_CONFIG_ERROR, str(exc), exit_code=EXIT_USAGE) from exc

            if getattr(args, "batch", False) and model_intent.backend != "anthropic":
                raise EpistemicError(
                    EPISTEMIC_CONFIG_ERROR,
                    f"--batch requires the Claude API backend (--backend anthropic); "
                    f"backend {model_intent.backend!r} has no batch support",
                    exit_code=EXIT_USAGE,
                )

            result, review_sheet = extract_chapter_epistemic(
                campaign_dir,
                args.chapter,
                args=args,
                model_intent=model_intent,
                summary_path=getattr(args, "summary", None),
                summaries_dir=getattr(args, "summaries_dir", None),
                force=getattr(args, "force", False),
                dump_only=getattr(args, "dump_only", False),
                max_tokens=getattr(args, "max_tokens", DEFAULT_EXTRACT_MAX_TOKENS),
            )
            payload = {**result.to_dict(), "review_sheet": review_sheet}
            if result.violations:
                viol_msg = (
                    f"Chapter {result.chapter} candidate has {len(result.violations)} continuity violation(s); "
                    f"unlocked candidate saved to {result.chapter_json} for review."
                )
                if getattr(args, "json", False):
                    return _emit(
                        args,
                        ok=False,
                        code=EPISTEMIC_VIOLATION,
                        message=viol_msg,
                        exit_code=EXIT_VIOLATION,
                        data=payload,
                    )
                print(review_sheet)
                print(f"Error [{EPISTEMIC_VIOLATION}]: {viol_msg}", file=sys.stderr)
                for item in result.violations:
                    print(f"  - {item.message}", file=sys.stderr)
                return EXIT_VIOLATION

            if getattr(args, "json", False):
                ok_msg = (
                    f"Dumped epistemic extraction prompts for chapter {result.chapter} to {result.run_dir}."
                    if result.dump_only
                    else f"Extracted chapter {result.chapter} epistemic candidate "
                    f"({len(result.events)} event(s), 0 violations) to {result.chapter_json}."
                )
                return _emit(
                    args,
                    ok=True,
                    code=EPISTEMIC_OK,
                    message=ok_msg,
                    exit_code=EXIT_OK,
                    data=payload,
                )
            print(review_sheet)
            return EXIT_OK

        if subcmd == "approve":
            result = approve_chapter(
                campaign_dir,
                args.chapter,
                file_path=getattr(args, "file", None),
            )
            msg = (
                f"Approved and locked chapter {result['chapter']} "
                f"({result['events_count']} event(s); approved chapters: {result['approved_chapters']})."
            )
            return _emit(args, ok=True, code=EPISTEMIC_OK, message=msg, exit_code=EXIT_OK, data=result)

        if subcmd == "check":
            result = check_epistemic_ledger(campaign_dir)
            msg = (
                f"Epistemic ledger verified ({result['actors_count']} actors, "
                f"{result['factions_count']} factions, {result['secrets_count']} secrets, "
                f"{result['approved_chapters_count']} approved chapter(s), "
                f"{result['verified_events_count']} event(s), "
                f"{result['locked_files_count']} locked files intact)."
            )
            return _emit(args, ok=True, code=EPISTEMIC_OK, message=msg, exit_code=EXIT_OK, data=result)

        if subcmd == "query":
            qres = query_epistemic_ledger(
                campaign_dir,
                secret=getattr(args, "secret", None),
                actor=getattr(args, "actor", None),
                faction=getattr(args, "faction", None),
                matrix=bool(getattr(args, "matrix", False)),
                allow_unapproved=bool(getattr(args, "allow_unapproved", False)),
            )
            rendered = str(qres.payload.get("rendered", ""))
            if getattr(args, "json", False):
                target_note = f" {qres.target!r}" if qres.target is not None else ""
                status_note = "verified" if qres.verified else "unapproved preview"
                msg = f"Queried epistemic ledger ({qres.mode}{target_note}; {status_note})."
                return _emit(
                    args,
                    ok=True,
                    code=EPISTEMIC_OK,
                    message=msg,
                    exit_code=EXIT_OK,
                    data=qres.to_dict(),
                )
            print(rendered)
            return EXIT_OK

        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Unsupported epistemic command: {subcmd!r}",
            exit_code=EXIT_USAGE,
        )
    except EpistemicError as exc:
        return _emit(
            args,
            ok=False,
            code=exc.code,
            message=exc.message,
            exit_code=exc.exit_code,
            data=exc.details,
        )
