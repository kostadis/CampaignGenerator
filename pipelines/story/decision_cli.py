"""Command line for story decision review and application."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import decision_workflow


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="story_decision", description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--campaign-dir", type=Path, required=True)
    common.add_argument(
        "--json", action="store_true", help="Print a machine-readable result."
    )

    initialize = operations.add_parser(
        "init",
        parents=[common],
        help="Initialize a disposable story decision workspace.",
    )
    initialize.add_argument("--snapshot", type=Path, required=True)
    initialize.add_argument("--reviewed-bundle", type=Path)

    preview = operations.add_parser(
        "preview", parents=[common], help="Preview a story proposal."
    )
    preview.add_argument("--proposal", type=Path, required=True)
    preview.add_argument("--output", type=Path, required=True)

    verdict = operations.add_parser(
        "verdict", parents=[common], help="Record the GM response."
    )
    verdict.add_argument("--preview", dest="preview_file", type=Path, required=True)
    verdict.add_argument("--verdict", dest="verdict_file", type=Path)

    apply = operations.add_parser(
        "apply", parents=[common], help="Apply one approved decision."
    )
    apply.add_argument("--preview", dest="preview_file", type=Path, required=True)
    apply.add_argument("--verdict", dest="verdict_file", type=Path, required=True)

    rebuild = operations.add_parser(
        "rebuild", parents=[common], help="Rebuild committed story views."
    )
    rebuild.add_argument("--output", type=Path, required=True)

    status = operations.add_parser(
        "status", parents=[common], help="Check the view revision."
    )
    status.add_argument("--output", type=Path, required=True)

    answered = operations.add_parser(
        "answered", parents=[common], help="Check a move's answer for a prep date."
    )
    answered.add_argument("--move-id", required=True)
    answered.add_argument("--prep-date", required=True)

    options = vars(parser.parse_args(argv))
    operation = options.pop("operation")
    json_output = options.pop("json")
    handlers = {
        "init": decision_workflow.initialize,
        "preview": decision_workflow.preview,
        "verdict": decision_workflow.verdict,
        "apply": decision_workflow.apply,
        "rebuild": decision_workflow.rebuild,
        "status": decision_workflow.status,
        "answered": decision_workflow.answered,
    }
    try:
        result = handlers[operation](**options)
    except (ValueError, OSError) as exc:
        if json_output:
            refused = {"status": "refused", "error": str(exc)}
            if isinstance(exc, decision_workflow.DecisionRefusal):
                refused.update(code=exc.code, **exc.details)
            print(json.dumps(refused, ensure_ascii=False))
        else:
            print(f"Story decision refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=None if json_output else 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
