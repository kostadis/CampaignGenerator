"""Declared PC pronouns for recap prompts and deterministic review checks."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

from campaignlib.constants import config_path
from campaignlib.party_config import PARTY_CONFIG_FILENAME

_PRONOUN_FAMILIES = (
    frozenset("he him his himself".split()),
    frozenset("she her hers herself".split()),
    frozenset("they them their theirs themself themselves".split()),
    frozenset("it its itself".split()),
)
_COMMON_PRONOUNS = frozenset().union(*_PRONOUN_FAMILIES)
_REVIEW_WINDOW_WORDS = 12


def load_declarations(path: Path | None, document: Path) -> dict[str, str]:
    """Read the explicit roster, or find the campaign roster above the document."""
    if path is None:
        for parent in document.expanduser().resolve().parents:
            candidate = config_path(parent, PARTY_CONFIG_FILENAME)
            if candidate.is_file():
                path = candidate
                break
        else:
            return {}
    path = path.expanduser()
    if not path.is_file():
        raise ValueError(f"party config not found: {path}")
    try:
        roster = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc
    # This check does not use sheets or speaker mappings; legacy rosters can
    # still supply explicit pronouns without migrating unrelated fields.
    rows = roster.get("characters", []) if isinstance(roster, dict) else []
    if not isinstance(rows, list):
        return {}
    declarations = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("pronouns") is None:
            continue
        name, pronouns = row.get("name"), row["pronouns"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{path}: pronoun declaration requires a character name")
        if not isinstance(pronouns, str) or not re.search(r"\w", pronouns):
            raise ValueError(f"{path}: {name!r} needs pronouns as text, for example he/him")
        declarations[name] = pronouns.strip()
    return declarations


def pronoun_constraint(declarations: dict[str, str]) -> str:
    if not declarations:
        return ""
    roster = "\n".join(f"- {name}: {pronouns}" for name, pronouns in declarations.items())
    return (
        "Use these declared pronouns whenever referring to the listed player characters. "
        "Treat the declarations as authoritative even when the source recap disagrees. "
        "Keep verbatim quotations faithful to their source.\n" + roster
    )


def review_pronouns(text: str, declarations: dict[str, str], document: Path) -> list[str]:
    """Report nearby mismatches as candidates for human coreference review."""
    if not declarations:
        return []
    by_name = {name.casefold(): (name, value) for name, value in declarations.items()}
    accepted = {}
    for name, (_, value) in by_name.items():
        forms = set(re.findall(r"\w+", value.casefold()))
        declared_forms = forms.copy()
        for family in _PRONOUN_FAMILIES:
            if family & declared_forms:
                forms.update(family)
        accepted[name] = forms

    tracked_forms = _COMMON_PRONOUNS.union(*accepted.values())
    names = "|".join(re.escape(name) for name in sorted(by_name, key=len, reverse=True))
    tokens = re.compile(rf"(?<!\w)(?:{names})(?!\w)|\b\w+\b|[.!?]", re.IGNORECASE)
    findings = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        character = None
        distance = 0
        for match in tokens.finditer(line):
            value = match.group().casefold()
            if value in by_name:
                character, distance = value, 0
            elif value in ".!?":
                character = None
            elif character is not None:
                distance += 1
                if distance > _REVIEW_WINDOW_WORDS:
                    character = None
                elif value in tracked_forms and value not in accepted[character]:
                    name, declared = by_name[character]
                    findings.append(
                        f"{document}:{line_number}: possible pronoun mismatch for {name} "
                        f"({declared}): {match.group()!r}. Review the referent.\n"
                        f"  {line.strip()}"
                    )
    for finding in findings:
        print(f"Warning: {finding}", file=sys.stderr)
    return findings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path, help="Recap, draft, or expected output path")
    parser.add_argument("--party-config", type=Path, help="Explicit path to party.yaml")
    parser.add_argument("--prompt", action="store_true", help="Print constraints for a draft prompt")
    args = parser.parse_args()
    try:
        declarations = load_declarations(args.party_config, args.document)
        if args.prompt:
            constraint = pronoun_constraint(declarations)
            if constraint:
                print(constraint)
        else:
            text = args.document.expanduser().read_text(encoding="utf-8")
            if review_pronouns(text, declarations, args.document):
                raise SystemExit(1)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
