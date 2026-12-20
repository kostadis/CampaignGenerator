#!/usr/bin/env python3
"""Convert a D&D Beyond character sheet PDF into a structured markdown document.

Extracts text via PyMuPDF (no vision required) and sends it to Claude as a
plain-text prompt. Works with the claude-code (subscription) backend.

With ``--party-config``, the ID in the original D&D Beyond export filename
selects a uniquely mapped roster character before conversion. Roster imports
archive the existing sheet by level and replace its name and player with
campaign values. A custom output path selects standalone conversion.

Usage:
  dnd_sheet account_4271883.pdf --party-config config/party.yaml
  dnd_sheet Soma.pdf --output soma.md
  dnd_sheet *.pdf --output-dir ~/campaigns/Phandalin/characters/
"""

import argparse
import os
import shutil
import stat
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from campaignlib import add_backend_args, call_api, client_from_args, run_single_batch, DEFAULT_MODEL
from campaignlib.api.client import resolve_cli_model
from campaignlib.party_config import (
    PartyCharacter,
    load_party_config,
)
from campaignlib.players_config import (
    PlayersConfig,
    load_players_config_arg,
    player_name_for,
)
from campaignlib.sheet_identity import read_player, sheet_name
from campaignlib.sheet_naming import (
    ArchivePlan,
    ArchiveSlotOccupied,
    ExportDestination,
    DisplacedLevelUnreadable,
    RosterDirectoryMissing,
    RosterFilenameMismatch,
    SheetNamingError,
    apply_roster_name,
    apply_roster_player,
    export_id,
    plan_archive,
    resolve_export,
)

#: FR-017 — an explicit output location wins, and the run has to say that the
#: roster's naming and archival were therefore not applied.
SKIPPED_FOR_EXPLICIT_OUTPUT = (
    "Note: an explicit output location was given, so roster naming and archival "
    "were skipped. Drop --output/--output-dir to let the roster name the file."
)

#: FR-018 — legacy behaviour is still legacy behaviour, but it no longer looks
#: like roster mode silently doing nothing.
NO_ROSTER_NOTICE = (
    "Note: no party roster was requested, so roster naming and archival were not applied "
    "— each sheet is named from its source PDF, as before. Pass --party-config "
    "config/party.yaml to name sheets from the roster."
)

SYSTEM_PROMPT = """\
You are converting a D&D Beyond character sheet PDF into a clean markdown document \
for use as a campaign reference.

Extract ALL information visible on the sheet and structure it as follows.

First, a YAML frontmatter block — a machine-readable summary of the same
Identity fields that follow, so downstream tooling can read the roster
without re-parsing prose (issue #265). Emit EXACTLY these five keys, in
this order, with no others:

---
name: [Character Name]
player: [Player Name]
species: [Species]
class_level: [Class & Level, e.g. "Monk 8" — one string, do not split into
  separate class/level/subclass fields]
subclass: [Subclass, e.g. "Warrior of Shadow" — leave EMPTY (subclass: "")
  if the sheet does not state one; never guess]
---

Then the markdown document itself:

# [Character Name]

## Identity
- **Class & Level:**
- **Subclass:**
- **Species:**
- **Background:**
- **Player:**
- **Alignment:**
- **Age / Gender / Size:**

## Ability Scores
| Ability | Score | Modifier |
|---|---|---|
| Strength | | |
| Dexterity | | |
| Constitution | | |
| Intelligence | | |
| Wisdom | | |
| Charisma | | |

## Combat
- **HP:** (max / current)
- **AC:**
- **Initiative:**
- **Speed:**
- **Hit Dice:**
- **Proficiency Bonus:**

## Saving Throws
List each with modifier and whether proficient.

## Skills
List each skill with modifier and proficiency status.

## Proficiencies & Languages
List armor, weapons, tools, and languages.

## Attacks & Cantrips
| Name | Hit | Damage | Notes |
|---|---|---|---|

## Features & Traits
List all class features, racial traits, and background features with their descriptions.

## Feats
List each feat with its description.

## Equipment
List all items carried.

## Spells
If applicable, list spell slots and known/prepared spells by level.

## Personality
- **Traits:**
- **Ideals:**
- **Bonds:**
- **Flaws:**

## Notes
Any additional information from the sheet.

Rules:
- Include every piece of information visible on the sheet.
- Preserve modifier signs (e.g. +4, -1).
- For features and traits, include the full description text, not just the name.
- If a field is blank on the sheet, omit it from the body. The frontmatter
  block is the one exception: always emit all five of its keys, even when a
  value is empty (e.g. `subclass: ""`) — omitting a frontmatter key breaks
  the downstream parser, which expects all five every time.
- Output only the frontmatter block followed by the markdown document. No
  preamble or commentary.
"""


def extract_text(pdf_path: Path) -> str:
    # PyMuPDF is imported here, not at module scope (#424). It is the module's
    # one heavy optional dependency and its only use is this line, so a
    # top-level import made `--help`, every other code path, and the whole of
    # `tests/test_dnd_sheet.py` unrunnable without it — and those tests stub
    # this function out, so they never needed it. The suite had to be run as
    # `--ignore=tests/test_dnd_sheet.py` to get a result at all, which is the
    # habit #424 is about.
    try:
        import fitz  # pymupdf
    except ImportError as exc:
        raise RuntimeError("PyMuPDF not installed. Run: pip install pymupdf") from exc
    with fitz.open(str(pdf_path)) as doc:
        pages = [page.get_text() for page in doc]
    return "\n\n".join(pages)


def pdf_to_markdown(client, pdf_path: Path, model: str, batch: bool = False) -> str:
    text = extract_text(pdf_path)
    user_prompt = (
        "Please convert this D&D Beyond character sheet into the structured "
        f"markdown format.\n\n{text}"
    )
    # user_prompt is a plain string today (PyMuPDF text extraction — the module
    # docstring's "no vision required"); it is passed through as-is to whichever
    # call path is used so a future multimodal/vision payload (a content-block
    # list) would flow identically without touching this function.
    if batch:
        try:
            return run_single_batch(client, system=SYSTEM_PROMPT, user=user_prompt,
                                    model=model, max_tokens=8096)
        except RuntimeError as e:
            raise RuntimeError(f"Error: batch item failed: {e}") from e
    return call_api(client, SYSTEM_PROMPT, user_prompt, model)


def refusal(pdf_name: str, error: Exception | str) -> str:
    """Format an actionable refusal for one PDF."""
    head = f"REFUSED {pdf_name}: "
    tail = "  Nothing was written or moved."

    if isinstance(error, RosterFilenameMismatch):
        return (
            f"{head}the roster points at a filename this conversion would not write.\n"
            f"  party.yaml says: sheet: {error.declared}\n"
            f"  would write:     {error.replacement}\n"
            f"  Fix the roster entry for {error.character_name} to:\n"
            f"      sheet: {error.replacement}\n"
            f"  If a sheet already exists at the old name, RENAME IT TOO —\n"
            f"      git mv {error.declared} {error.replacement}\n"
            f"  — or the next run will see no sheet to displace, archive nothing,\n"
            f"  and leave the old file orphaned beside the new one.\n"
            f"{tail}"
        )

    if isinstance(error, RosterDirectoryMissing):
        return (
            f"{head}the directory the roster declares for this sheet does not exist.\n"
            f"  party.yaml says: sheet: {error.declared}\n"
            f"  which resolves to: {error.directory}\n"
            f"  Relative roster paths resolve against the current directory, so either\n"
            f"  run this from the campaign root,\n"
            f"  or fix the roster entry for {error.character_name}. This will not\n"
            f"  create the directory: writing a character sheet into a tree nobody\n"
            f"  meant to exist is worse than stopping.\n"
            f"{tail}"
        )

    if isinstance(error, DisplacedLevelUnreadable):
        if error.phrase is None:
            return (
                f"{head}cannot read a level from the sheet being replaced.\n"
                f'  {error.sheet} has no "Class & Level" in its ## Identity block\n'
                f"  and no class_level frontmatter.\n"
                f"{tail}"
            )
        return (
            f"{head}cannot read a level from the sheet being replaced.\n"
            f'  {error.sheet} says: "{error.phrase}"\n'
            f"  The archive is keyed by the character's total level, so every class\n"
            f"  listed needs its own — fix the \"Class & Level\" line, or move the\n"
            f"  sheet by hand.\n"
            f"{tail}"
        )

    if isinstance(error, ArchiveSlotOccupied):
        return (
            f"{head}{error.path} already exists.\n"
            f"  A level-{error.level} sheet is already archived; overwriting it is the\n"
            f"  one thing this archive exists to prevent.\n"
            f"{tail}"
        )

    return f"{head}{error}\n{tail}"


@dataclass(frozen=True)
class SheetInput:
    submitted: str
    source: Path
    destination: ExportDestination | None

    @property
    def basename(self) -> str:
        return Path(self.submitted).name


def load_roster(path: Path) -> list[PartyCharacter]:
    characters = load_party_config(path.expanduser()).characters
    if not characters:
        raise SheetNamingError(f"party roster {path} is missing or empty. Select a populated party.yaml.")
    return characters


def preflight(
    submitted_paths: list[str], base: Path, roster_path: Path | None,
) -> list[SheetInput]:
    roster: list[PartyCharacter] = []
    if roster_path is not None:
        try:
            roster = load_roster(roster_path)
        except (SheetNamingError, OSError, RuntimeError, ValueError) as exc:
            for submitted in submitted_paths:
                print(refusal(Path(submitted).name, f"cannot use {roster_path}: {exc}"), file=sys.stderr)
            return []

    candidates: list[SheetInput] = []
    by_character: dict[str, list[SheetInput]] = defaultdict(list)
    by_destination: dict[Path, list[SheetInput]] = defaultdict(list)
    for submitted in submitted_paths:
        basename = Path(submitted).name
        try:
            source = Path(submitted).expanduser().resolve(strict=True)
            if not source.is_file():
                raise SheetNamingError(f"source is not a regular file: {source}")
            with source.open("rb"):
                pass

            destination = None
            if roster_path is not None:
                destination = resolve_export(export_id(basename), roster, base, roster_path)
        except (SheetNamingError, OSError, RuntimeError, ValueError) as exc:
            print(refusal(basename, exc), file=sys.stderr)
            continue

        entry = SheetInput(submitted, source, destination)
        candidates.append(entry)
        if destination is not None:
            by_character[destination.character_name].append(entry)
            by_destination[destination.resolved_path].append(entry)

    admitted: list[SheetInput] = []
    for entry in candidates:
        destination = entry.destination
        if destination is not None:
            same_character = by_character[destination.character_name]
            same_destination = by_destination[destination.resolved_path]
            if len(same_character) > 1 or len(same_destination) > 1:
                competitors = ", ".join(dict.fromkeys(
                    item.submitted for item in same_character + same_destination
                ))
                print(refusal(
                    entry.basename,
                    f"multiple inputs compete for {destination.character_name} or "
                    f"{destination.path}: {competitors}. Select one export per sheet.",
                ), file=sys.stderr)
                continue
            print(
                f"Matched roster entry: {destination.character_name} "
                f"({entry.basename} -> {destination.path})",
                file=sys.stderr,
            )
        admitted.append(entry)
    return admitted


def verify_destination(selected: ExportDestination, base: Path, roster_path: Path) -> None:
    try:
        current = resolve_export(selected.export_id, load_roster(roster_path), base, roster_path)
    except (SheetNamingError, OSError, RuntimeError, ValueError) as exc:
        raise SheetNamingError(f"roster attribution changed during conversion: {exc}") from exc
    if current != selected:
        raise SheetNamingError(
            f"roster attribution changed during conversion for D&D Beyond ID "
            f"{selected.export_id} in {roster_path}. Check the roster and rerun."
        )


def _copy_archive(plan: ArchivePlan) -> None:
    plan.destination.parent.mkdir(parents=True, exist_ok=True)
    with plan.source.open("rb") as source:
        try:
            fd = os.open(plan.destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as exc:
            raise ArchiveSlotOccupied(plan.destination, plan.level) from exc

        try:
            with os.fdopen(fd, "wb") as archive:
                shutil.copyfileobj(source, archive)
                archive.flush()
                os.fsync(archive.fileno())
            shutil.copystat(plan.source, plan.destination)
        except BaseException:
            plan.destination.unlink()
            raise


def _write_roster_sheet(
    out: Path, text: str, character_name: str, verify: Callable[[], None],
) -> ArchivePlan | None:
    import fcntl

    # The directory inode survives atomic replacements and exists even before
    # the first sheet. Hold its lock while observing and replacing the live file.
    fd = os.open(out.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        verify()
        plan = plan_archive(out, character_name)
        _install_roster_sheet(out, text, plan)
        return plan
    finally:
        os.close(fd)


def _install_roster_sheet(out: Path, text: str, plan: ArchivePlan | None) -> None:
    # Stage on the live filesystem so installation is an atomic rename.
    with TemporaryDirectory(dir=out.parent) as temp_dir:
        staged = Path(temp_dir) / out.name
        with staged.open("x", encoding="utf-8") as pending:
            pending.write(text)
            pending.flush()
            os.fsync(pending.fileno())

        if plan is not None:
            staged.chmod(stat.S_IMODE(plan.source.stat().st_mode))
            _copy_archive(plan)

        try:
            staged.replace(out)
        except BaseException:
            # If replacement completed just before interruption, the archive
            # is the last copy of the old sheet and must stay.
            if plan is not None and staged.exists():
                plan.destination.unlink()
            raise


def _write_converted(
    entry: SheetInput, markdown: str, args: argparse.Namespace,
    base: Path, roster_path: Path | None, players_config: PlayersConfig | None,
) -> Path:
    destination = entry.destination
    if roster_path is not None and destination is not None:
        name = destination.character_name
        downloaded = read_player(markdown)
        roster_player = player_name_for(players_config, name) if players_config else None
        markdown = apply_roster_name(markdown, name)
        markdown = apply_roster_player(markdown, roster_player)
        if roster_player and roster_player.strip():
            print(
                f"Player: {downloaded or '(none)'} -> {roster_player.strip()}"
                "  (from players.yaml)", file=sys.stderr,
            )
        else:
            print(
                "Player: nobody in players.yaml plays this character — "
                "left empty (the downloaded value names the downloader, "
                "not the player)", file=sys.stderr,
            )
        out = destination.path
        plan = _write_roster_sheet(
            out, markdown.strip() + "\n", name,
            lambda: verify_destination(destination, base, roster_path),
        )
        if plan is not None:
            print(
                f"Archived: {plan.source} -> {plan.destination}  (level {plan.level})",
                file=sys.stderr,
            )
        return out

    if args.output:
        out = Path(args.output).expanduser()
    else:
        out_dir = Path(args.output_dir or "doc").expanduser()
        out = out_dir / (entry.source.stem + ".md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown.strip() + "\n", encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a D&D Beyond character sheet PDF to markdown."
    )
    parser.add_argument("pdfs", nargs="+", metavar="PDF",
                        help="PDF file(s) to convert")
    parser.add_argument("--party-config", metavar="PATH",
                        help="Campaign party.yaml. Match each original D&D Beyond export "
                             "filename (<account>_<character ID>.pdf) to a character's "
                             "dndbeyond_id before conversion. Write to the roster's "
                             "sheet path and archive the previous sheet by level. Roster "
                             "paths are relative to the current directory.")
    parser.add_argument("--players-config", metavar="PATH",
                        help="The campaign's players.yaml supplies the player name "
                             "rendered into roster-backed sheets.")
    parser.add_argument("--output", "-o", metavar="FILE",
                        help="Output file (single PDF only). Overrides --output-dir. "
                             "Suppresses roster naming and archival.")
    parser.add_argument("--output-dir", metavar="DIR",
                        help="Output directory (default: doc). One .md per PDF. "
                             "Suppresses roster naming and archival.")
    parser.add_argument("--model", default=None,
                        help="Claude model to use")
    add_backend_args(parser)
    args = parser.parse_args()

    args.output = (args.output or "").strip()
    args.output_dir = (args.output_dir or "").strip()
    party_config = (args.party_config or "").strip()
    if args.output and len(args.pdfs) != 1:
        parser.error("--output requires exactly one PDF. Use --output-dir for multiple PDFs.")

    roster_path = None
    if args.party_config is not None:
        if args.output or args.output_dir:
            print(SKIPPED_FOR_EXPLICIT_OUTPUT, file=sys.stderr)
        elif not party_config:
            parser.error("--party-config requires a path to the campaign roster.")
        else:
            roster_path = Path(party_config)
    elif not (args.output or args.output_dir):
        print(NO_ROSTER_NOTICE, file=sys.stderr)

    base = Path.cwd()
    entries = preflight(args.pdfs, base, roster_path)
    if not entries:
        sys.exit(1)
    failed = len(entries) != len(args.pdfs)
    players_config = load_players_config_arg(args.players_config) if roster_path else None

    args.model = resolve_cli_model(args, legacy_default=DEFAULT_MODEL).effective_model
    client = client_from_args(args)
    for entry in entries:
        print(f"Converting {entry.basename}...", file=sys.stderr)
        try:
            # Strip before modifying the document so its frontmatter is anchored.
            markdown = pdf_to_markdown(client, entry.source, args.model, batch=args.batch).strip()
            if not markdown:
                raise ValueError("converter returned an empty sheet")
            if entry.destination is not None and not sheet_name(markdown):
                raise ValueError("converter returned a sheet without a Markdown title")
        except Exception as exc:
            print(f"FAILED {entry.basename}: conversion failed: {exc}", file=sys.stderr)
            failed = True
            continue

        try:
            out = _write_converted(entry, markdown, args, base, roster_path, players_config)
        except SheetNamingError as exc:
            print(refusal(entry.basename, exc), file=sys.stderr)
            failed = True
            continue
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"FAILED {entry.basename}: could not write sheet: {exc}", file=sys.stderr)
            failed = True
            continue
        print(f"Saved to: {out}", file=sys.stderr)

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
