"""CLI entrypoint for ``who_is_who`` (prepare | run | evaluate | cards | record | status)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from campaignlib.api.client import add_backend_args

from .schema import (
    ARMS,
    DEFAULT_MAX_CROSS_HITS,
    DEFAULT_MAX_TOKENS,
    DEFAULT_WORKERS,
    EXIT_OK,
    EXIT_PARTIAL_FAILURE,
    EXIT_REFUSAL,
    EXIT_VALIDATION,
    SOURCE_MODES,
    WhoIsWhoError,
)


def _positive_int(raw: str) -> int:
    try:
        val = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected integer, got {raw!r}") from exc
    if val < 1:
        raise argparse.ArgumentTypeError(f"expected positive integer, got {val}")
    return val


def _non_negative_int(raw: str) -> int:
    try:
        val = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected integer, got {raw!r}") from exc
    if val < 0:
        raise argparse.ArgumentTypeError(f"expected non-negative integer, got {val}")
    return val


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="who_is_who",
        description="Campaign-agnostic unnamed-character identity proposal, verification, review, and rulings CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. prepare
    p_prep = sub.add_parser(
        "prepare",
        help="Freeze campaign party, canon, source texts, hashes, and cross-chapter hits.",
    )
    p_prep.add_argument("--campaign-dir", type=Path, required=True, help="Campaign workspace directory.")
    p_prep.add_argument("--questions", type=Path, required=True, help="Questions JSON/YAML file.")
    p_prep.add_argument("--run", type=Path, required=True, help="Private/git-ignored run directory.")
    p_prep.add_argument("--source", choices=SOURCE_MODES, default="summaries", help="Single source layer (default: summaries).")
    p_prep.add_argument("--summaries-dir", type=Path, default=None, help="Explicit summaries directory (only valid with --source summaries).")
    p_prep.add_argument("--known-additions", type=Path, default=None, help="Optional known-additions markdown file.")
    p_prep.add_argument("--max-cross-hits", type=_non_negative_int, default=DEFAULT_MAX_CROSS_HITS, help=f"Max cross-chapter hits per question (default {DEFAULT_MAX_CROSS_HITS}; 0 disables).")
    p_prep.add_argument("--palace", default=None, help="Optional MemPalace palace alias/path for summaries retrieval.")
    p_prep.add_argument("--no-index", action="store_true", help="Skip MemPalace index and use deterministic lexical retrieval only.")
    p_prep.add_argument("--force", action="store_true", help="Overwrite an existing run directory.")
    p_prep.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    # 2. run
    p_run = sub.add_parser(
        "run",
        help="Execute selected evaluation arms against a frozen payload.json.",
    )
    p_run.add_argument("--run", type=Path, required=True, help="Prepared private run directory.")
    p_run.add_argument("--arm", action="append", default=None, help=f"Evaluation arm (repeatable: {', '.join(ARMS)}).")
    p_run.add_argument("--chapters", nargs="*", default=None, help="Explicit chapter numbers to execute (empty or unknown refused).")
    p_run.add_argument("--workers", type=_positive_int, default=DEFAULT_WORKERS, help=f"Concurrent worker threads (default {DEFAULT_WORKERS}).")
    p_run.add_argument("--max-tokens", type=_positive_int, default=DEFAULT_MAX_TOKENS, help=f"Max output tokens per call (default {DEFAULT_MAX_TOKENS}).")
    p_run.add_argument("--model", default=None, help="Model override passed to the configured backend.")
    add_backend_args(p_run, default_backend="anthropic")
    p_run.add_argument("--force", action="store_true", help="Re-run already-completed (chapter, arm) pairs.")
    p_run.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    # 3. evaluate
    p_eval = sub.add_parser(
        "evaluate",
        help="Deterministically verify completed arms without calling any model.",
    )
    p_eval.add_argument("--run", type=Path, required=True, help="Run directory containing payload.json and arm outputs.")
    p_eval.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    # 4. cards
    p_cards = sub.add_parser(
        "cards",
        help="Emit review-pages-compatible review_items.json and review_map.json.",
    )
    p_cards.add_argument("--run", type=Path, required=True, help="Evaluated run directory.")
    p_cards.add_argument("--out", type=Path, default=None, help="Output directory (default: <run>/cards).")
    p_cards.add_argument("--arm", choices=("cross_chapter", "context"), default=None, help="Source arm for cards (default: cross_chapter if evaluated, else context).")
    p_cards.add_argument("--review-id", default=None, help="Explicit reviewId for review_items.json.")
    p_cards.add_argument("--include-distinct", action="store_true", help="Also emit cards for verified distinct_referents rows.")
    p_cards.add_argument("--include-ambiguous", action="store_true", help="Also emit cards for ambiguous rows.")
    p_cards.add_argument("--build-bundle", action="store_true", help="Invoke review-pages build_pages.py to build offline HTML bundle.")
    p_cards.add_argument("--review-pages-dir", type=Path, default=None, help="Explicit path to review-pages skill directory for --build-bundle.")
    p_cards.add_argument("--force", action="store_true", help="Overwrite existing review_items.json / review_map.json.")
    p_cards.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    # 5. record
    p_rec = sub.add_parser(
        "record",
        help="Record saved GM review decisions into docs/identity/identity_rulings.yaml.",
    )
    p_rec.add_argument("--campaign-dir", type=Path, required=True, help="Campaign workspace directory.")
    p_rec.add_argument("--decisions", type=Path, required=True, help="Saved decisions JSON (read_results.py output or direct decisions JSON).")
    p_rec.add_argument("--map", dest="map_path", type=Path, required=True, help="review_map.json emitted by who_is_who cards.")
    p_rec.add_argument("--dry-run", action="store_true", help="Preview additions and conflicts without writing.")
    p_rec.add_argument("--force", action="store_true", help="Supersede conflicting existing rulings.")
    p_rec.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    # 6. status
    p_stat = sub.add_parser(
        "status",
        help="Read-only disk inspection of a who_is_who run directory.",
    )
    p_stat.add_argument("--run", type=Path, required=True, help="Run directory to inspect.")
    p_stat.add_argument("--campaign-dir", type=Path, default=None, help="Optional campaign workspace directory for rulings count.")
    p_stat.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    return parser


def _emit(payload: dict[str, Any], *, as_json: bool, text_summary: str) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(text_summary)


def _emit_error(message: str, *, code: int, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"ok": False, "exit_code": code, "error": message}, ensure_ascii=False, indent=2))
    else:
        print(f"ERROR: {message}", file=sys.stderr)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "json", False))

    try:
        if args.command == "prepare":
            from .prepare import run_prepare

            summary = run_prepare(
                campaign_dir=args.campaign_dir,
                questions_path=args.questions,
                run_dir=args.run,
                source_mode=args.source,
                summaries_dir=args.summaries_dir,
                known_additions_path=args.known_additions,
                max_cross_hits=args.max_cross_hits,
                palace=args.palace,
                no_index=args.no_index,
                force=args.force,
            )
            _emit(
                summary,
                as_json=as_json,
                text_summary=(
                    f"Prepared {summary['questions']} question(s) across {summary['chapters']} "
                    f"chapter(s) [{summary['source_mode']}] -> {summary['run_dir']}"
                ),
            )
            return EXIT_OK

        if args.command == "run":
            from .run import run_arms

            summary = run_arms(args)
            _emit(
                summary,
                as_json=as_json,
                text_summary=(
                    f"Run finished: completed={summary['completed']} "
                    f"retained={summary['retained']} failed={summary['failed']}"
                ),
            )
            return EXIT_PARTIAL_FAILURE if summary.get("failed", 0) > 0 else EXIT_OK

        if args.command == "evaluate":
            from .evaluate import run_evaluate

            summary = run_evaluate(run_dir=args.run)
            _emit(
                summary,
                as_json=as_json,
                text_summary=f"Evaluated {len(summary['arms'])} arm(s) -> {summary['report_json']}",
            )
            return EXIT_OK

        if args.command == "cards":
            from .cards import run_cards

            summary = run_cards(
                run_dir=args.run,
                out_dir=args.out,
                arm=args.arm,
                review_id=args.review_id,
                include_distinct=args.include_distinct,
                include_ambiguous=args.include_ambiguous,
                build_bundle=args.build_bundle,
                review_pages_dir=args.review_pages_dir,
                force=args.force,
            )
            _emit(
                summary,
                as_json=as_json,
                text_summary=(
                    f"Emitted {summary['item_count']} review card(s) [{summary['arm']}] "
                    f"-> {summary['items_path']}"
                ),
            )
            return EXIT_OK

        if args.command == "record":
            from .record import run_record

            summary = run_record(
                campaign_dir=args.campaign_dir,
                decisions_path=args.decisions,
                map_path=args.map_path,
                dry_run=args.dry_run,
                force=args.force,
            )
            _emit(
                summary,
                as_json=as_json,
                text_summary=(
                    f"Recorded {summary['recorded']} ruling(s) "
                    f"(superseded={summary['superseded']}, pending_discuss={len(summary['pending_discuss'])}) "
                    f"-> {summary['rulings_path']}"
                ),
            )
            return EXIT_OK

        if args.command == "status":
            from .status import inspect_run_status

            summary = inspect_run_status(run_dir=args.run, campaign_dir=args.campaign_dir)
            _emit(
                summary,
                as_json=as_json,
                text_summary=(
                    f"Run {args.run}: stage={summary['stage']} "
                    f"source={summary['source_mode']} chapters={len(summary['chapters'])}"
                ),
            )
            return EXIT_OK

        return _emit_error(f"Unknown command: {args.command}", code=EXIT_VALIDATION, as_json=as_json)
    except WhoIsWhoError as exc:
        return _emit_error(str(exc), code=exc.exit_code, as_json=as_json)
    except SystemExit as exc:
        # client_from_args raises SystemExit(str) on incompatible --batch/backend/effort
        if isinstance(exc.code, str):
            return _emit_error(exc.code, code=EXIT_REFUSAL, as_json=as_json)
        if isinstance(exc.code, int):
            return exc.code
        return EXIT_REFUSAL
    except ValueError as exc:
        return _emit_error(str(exc), code=EXIT_VALIDATION, as_json=as_json)


if __name__ == "__main__":
    raise SystemExit(main())
