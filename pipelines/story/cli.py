"""Command line for the story migration preview and rehearsal."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import migration


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="story_migration", description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="Print a machine-readable result.")

    preview = operations.add_parser("preview", parents=[common], help="Preview selected legacy records.")
    preview.add_argument("--campaign-dir", type=Path, required=True)
    preview.add_argument("--selection", type=Path, required=True)
    preview.add_argument("--output", type=Path, required=True)

    prepare = operations.add_parser("prepare", parents=[common], help="Prepare a verified candidate.")
    prepare.add_argument("--campaign-dir", type=Path, required=True)
    prepare.add_argument("--preview", dest="preview_file", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    prepare.add_argument("--dispositions", type=Path, help="File of explicit, recorded GM decisions.")

    rebuild = operations.add_parser("rebuild", parents=[common], help="Rebuild views from a candidate.")
    rebuild.add_argument("--snapshot", type=Path, required=True)
    rebuild.add_argument("--output", type=Path, required=True)

    rehearse = operations.add_parser("rehearse", parents=[common], help="Rehearse recovery on disposable data.")
    rehearse.add_argument("--sandbox-dir", type=Path, required=True)
    rehearse.add_argument("--snapshot", type=Path, required=True)

    options = vars(parser.parse_args(argv))
    operation = options.pop("operation")
    json_output = options.pop("json")
    handlers = {
        "preview": migration.preview,
        "prepare": migration.prepare,
        "rebuild": migration.rebuild,
        "rehearse": migration.rehearse,
    }
    try:
        result = handlers[operation](**options)
    except (ValueError, OSError) as exc:
        if json_output:
            print(json.dumps({"status": "refused", "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"Story migration refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=None if json_output else 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
