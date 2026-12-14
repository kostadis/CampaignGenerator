"""Unified lazy dispatcher for CampaignGenerator's one-shot migration CLIs (`cg migrate`)."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Sequence

_HELP_FLAGS = ("-h", "--help")

MIGRATIONS: dict[str, tuple[str, str]] = {
    "grounding_bundle": (
        "server.migrate_grounding_bundle",
        "Adopt legacy grounding files into verified generations.",
    ),
    "narrate_genre": (
        "server.migrate_narrate_genre",
        "Extract inline session_doc narrate.genre text into voice/_genre.md.",
    ),
    "npc_dossiers": (
        "server.migrate_npc_dossiers",
        "Move loose docs/npcs/* files into distilled/ or authored/ directories.",
    ),
    "players_config": (
        "server.migrate_players_config",
        "Create config/players.yaml and move player voice/examples to party.yaml.",
    ),
    "wiring": (
        "server.migrate_wiring",
        "Move legacy mneme wiring out of a CampaignGenerator checkout.",
    ),
}


def _show_index() -> None:
    print("Usage: cg migrate <name> [args]")
    print("Use cg migrate <name> --help for migration-specific usage.")
    print("")
    print("Available migrations:")
    width = max(len(name) for name in MIGRATIONS)
    for name in sorted(MIGRATIONS):
        _, desc = MIGRATIONS[name]
        print(f"  {name.ljust(width)}  {desc}")


def main(argv: Sequence[str] | None = None) -> int:
    tokens = list(sys.argv[1:] if argv is None else argv)
    if not tokens or tokens[0] in _HELP_FLAGS:
        _show_index()
        return 0

    name = tokens[0]
    if name not in MIGRATIONS:
        known = ", ".join(sorted(MIGRATIONS))
        print(
            f"Unknown migration: {name!r}. Available: {known}. Run `cg migrate --help`.",
            file=sys.stderr,
        )
        return 2

    module_path, _ = MIGRATIONS[name]
    mod = importlib.import_module(module_path)
    original_argv = sys.argv
    sys.argv = [f"cg migrate {name}", *tokens[1:]]
    try:
        result = mod.main()
    finally:
        sys.argv = original_argv
    return 0 if result is None else int(result)


if __name__ == "__main__":
    raise SystemExit(main())
