"""CLI for reviewed corrections to already published NPC dossiers."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pipelines.summary_native.authority import AuthorityError
from pipelines.summary_native.delta import publication_correction as correction
from pipelines.summary_native.delta.errors import EXIT_REFUSAL, DeltaRefusal


def add_parser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser("npc-correction", help="publish an already signed NPC dossier correction")
    commands = parser.add_subparsers(dest="correction_command", required=True)
    for name, help_text in (
        ("custody-prepare", "prepare missing custody proof for legacy sign-offs"),
        ("preflight", "check the selected correction without saving a preview"),
        ("preview", "save the exact correction preview"),
        ("show", "open a saved correction preview"),
        ("confirm", "publish the exact reviewed preview"),
    ):
        leaf = commands.add_parser(name, help=help_text)
        leaf.add_argument("--campaign-dir", type=Path, default=Path.cwd())
        leaf.add_argument("--json", action="store_true")
        if name in {"custody-prepare", "preflight", "preview"}:
            leaf.add_argument("--member", action="append", default=[], metavar="SLUG=DRAFT_PATH")
        if name in {"preflight", "preview"}:
            leaf.add_argument("--cause-kind", required=True, choices=("summary", "gm-ruling"))
            leaf.add_argument("--cause-ref", required=True)
        if name in {"show", "confirm"}:
            leaf.add_argument("--preview-sha", required=True)


def run(args: argparse.Namespace) -> int:
    root = args.campaign_dir.resolve()
    command = args.correction_command
    try:
        if command == "custody-prepare":
            result = correction.prepare_custody(root, args.member)
        elif command in {"preflight", "preview"}:
            result = correction.preview(root, args.member, args.cause_kind, args.cause_ref, persist=command == "preview")
        elif command == "show":
            result = correction.show(root, args.preview_sha)
        else:
            result = correction.confirm(root, args.preview_sha)
    except (DeltaRefusal, AuthorityError, OSError, ValueError) as exc:
        result = {"error": str(exc), "exit_code": getattr(exc, "exit_code", EXIT_REFUSAL)}
        if isinstance(exc, correction.PreflightError):
            result["issues"] = exc.issues
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif "error" in result:
        print(f"Error: {result['error']}", file=sys.stderr)
    elif command in {"preflight", "preview", "show"}:
        print(f"Correction {command} for {result['destination']['branch_ref']}")
        print(f"Cause — {result['cause']['kind']} {result['cause']['reference']}")
        for member in result["members"]:
            print(f"{member['slug']} — {member['draft']}")
            print(member["diff"])
        if command != "preflight":
            print(f"Preview digest — {result['preview_sha256']}")
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return result.get("exit_code", 0)
