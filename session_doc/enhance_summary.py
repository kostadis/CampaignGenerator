#!/usr/bin/env python3
"""Stage 1 — enhance a gm-assist recap with VTT detail.

Single LLM call. The full VTT transcript goes into a cached system prefix;
the gm-assist body goes into the user message with the enrichment prompt.
The model returns one enriched markdown document that preserves the
gm-assist's section structure (Summary, Memorable Moments, Scenes, NPCs,
Locations, Items, Spells, etc.) but fills in details and verbatim moments
the recap missed.

Output is human-reviewable. It is the input to Stage 2 (scene_extract).

Usage:
  enhance_summary session.vtt \\
      --gmassist gm-assist.md \\
      --output session-summary.md

Batch mode (50% off list price, no live streaming, results in minutes
typically — 24h SLA worst case):

  enhance_summary ... --batch                 # block + poll until done
  enhance_summary ... --batch --submit-only   # detach: write sidecar, exit
  enhance_summary ... --batch --collect       # retrieve from sidecar
"""

import argparse
import re
import sys
from pathlib import Path

from campaignlib import (
    DEFAULT_MODEL,
    add_backend_args,
    build_batch_request,
    client_from_args,
    collect_batch,
    format_batch_progress,
    load_agent_prompt,
    load_file,
    load_players_config_arg,
    poll_batch,
    read_batch_sidecar,
    run_batch,
    save_log,
    stream_api,
    submit_batch,
    utc_now_iso,
    write_batch_sidecar,
)
from campaignlib.api.client import resolve_cli_model
from session_doc.summary_pronouns import load_declarations, pronoun_constraint, review_pronouns
from campaignlib.party_config import load_party_config_arg, require_from_config
from campaignlib.players_config import speaker_map_from_configs
from .io import parse_vtt


ENHANCE_SYSTEM_PREFIX = load_agent_prompt("enhance_summary")


ENHANCE_USER_TEMPLATE = load_agent_prompt("enhance_summary_user")


SIDECAR_KIND = "enhance_summary"
CUSTOM_ID = "enhance"


def _sidecar_path(output_path: Path) -> Path:
    return output_path.with_name(output_path.name + ".batch.json")


def _build_prompts(vtt_path: Path, gm_path: Path,
                   party_path: Path | None = None,
                   party_config_path: Path | None = None,
                   players_config_path: Path | None = None,
                   allow_speaker_mismatch: bool = False) -> tuple[str, str, str, str]:
    """Read inputs, build (system, user, dialogue, gmassist_body).

    When `party_path` is provided, runs a wrong-VTT pre-flight: collects the
    expected speaker display names and aborts if the VTT contains zero lines
    starting with any of them. The check can be bypassed with
    `allow_speaker_mismatch=True`.

    `party_config_path` (party.yaml) supplies the characters;
    `players_config_path` (players.yaml) supplies every display name a
    recording has used for each of them, the game master's included (feature
    009). `party_path` still gates whether the map is built at all, but is not
    read for it.

    Note what this pre-flight can and cannot see: it fires only when **zero**
    expected names match, so a session where three of four players are labelled
    correctly and the fourth is not passes it. Reporting the individual absentee
    is `players check --vtt`'s job.
    """
    raw = vtt_path.read_text(encoding="utf-8")
    print(f"\n[Parsing VTT | {len(raw):,} raw chars | {vtt_path.name}]")
    dialogue = parse_vtt(raw)
    if not dialogue.strip():
        print(f"Error: no dialogue found in VTT file: {vtt_path.name}", file=sys.stderr)
        sys.exit(1)
    print(f"  → {len(dialogue):,} chars of dialogue")

    expected: set[str] = set()
    if party_path is not None:
        # Display name → label comes from the player entity (feature 009). The
        # game master's labels arrive through the same door as everyone else's,
        # so there is no separate --gm-player to keep in step.
        party_config_arg = str(party_config_path) if party_config_path else None
        players_config_arg = str(players_config_path) if players_config_path else None
        resolved_party_config = load_party_config_arg(party_config_arg)
        players_config = load_players_config_arg(players_config_arg)
        player_map = require_from_config(
            speaker_map_from_configs(players_config, resolved_party_config)
            if resolved_party_config else None,
            what="speaker map",
            party_config_arg=party_config_arg,
        )
        if player_map:
            mapping_str = ", ".join(f"{p}→{c}" for p, c in sorted(player_map.items()))
            print(f"  Speaker map ({len(player_map)}): {mapping_str}")
            expected.update(player_map.keys())
        else:
            # Legitimate: every player is recorded but none carries a display
            # name — Hillsfar's state. Distinct from an unusable config, which
            # require_from_config already exited on.
            print("  Warning: no player has a recorded display name, so no "
                  "speaker attribution is possible.", file=sys.stderr)
    if expected:
        matches = sum(
            1 for line in dialogue.splitlines()
            if any(line.startswith(f"{name}:") for name in expected)
        )
        print(f"  Speaker pre-flight: {matches} line(s) match expected display names "
              f"({', '.join(sorted(expected))})")
        if matches == 0 and not allow_speaker_mismatch:
            print(
                f"\nError: speaker-mismatch pre-flight failed.\n"
                f"  VTT:           {vtt_path}\n"
                f"  Expected one or more of these display names to appear as a "
                f"speaker:\n    {', '.join(sorted(expected))}\n"
                f"  Found:         0 matching lines.\n"
                f"\n"
                f"This almost always means the wrong VTT is in this directory "
                f"(a non-D&D recording, a different session, or a stale file). "
                f"Aborting before submitting — enhance_summary is one big cached "
                f"request and would burn the full VTT through the model.\n"
                f"\n"
                f"Fix: replace the VTT with the correct recording and re-run. "
                f"To bypass this check (rare — only if the VTT genuinely uses "
                f"different display names), pass --allow-speaker-mismatch.",
                file=sys.stderr,
            )
            sys.exit(2)

    gmassist_body = gm_path.read_text(encoding="utf-8")
    print(f"\n[gm-assist | {gm_path.name} | {len(gmassist_body):,} chars]")

    system = ENHANCE_SYSTEM_PREFIX + "\n---\n\nFULL VTT TRANSCRIPT:\n\n" + dialogue
    user = ENHANCE_USER_TEMPLATE.format(gmassist_body=gmassist_body)
    return system, user, dialogue, gmassist_body


_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_SCENE_PREFIX_RE = re.compile(
    r"^(?:scene\s+\d+\s*[:.\-\u2013\u2014]\s*|\d+(?:\.\d+)+\s*[:.\-\u2013\u2014]?\s*|\d+[.)]\s*)",
    re.IGNORECASE,
)
_QUOTE_DASH_TABLE = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
})


def _normalize_heading(text: str, *, strip_scene_prefix: bool = False) -> str:
    s = text.strip().translate(_QUOTE_DASH_TABLE)
    s = re.sub(r"[*_`]+", "", s).strip()
    if strip_scene_prefix:
        s = _SCENE_PREFIX_RE.sub("", s).strip()
    s = s.rstrip(":;.").strip()
    return re.sub(r"\s+", " ", s).lower()


def extract_expected_headings(markdown: str) -> dict[str, list[str]]:
    """Extract top-level ``##`` sections and ``###`` scene headings under ``## Scenes``."""
    sections: list[str] = []
    scenes: list[str] = []
    in_fence = False
    in_scenes = False
    for line in markdown.splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _HEADING_RE.match(line)
        if not m:
            continue
        hashes, title = m.group(1), m.group(2).strip()
        if hashes == "##":
            sections.append(title)
            in_scenes = _normalize_heading(title) == "scenes"
        elif hashes == "###" and in_scenes:
            scenes.append(title)
    return {"sections": sections, "scenes": scenes}


def check_completeness(
    gmassist_or_expected: str | dict[str, list[str]],
    enriched: str,
    out_path: Path | None = None,
) -> list[str]:
    """Deterministically verify that every ``##`` section and ``###`` scene from
    ``gm-assist.md`` survived into ``enriched`` in order. Prints warnings to stderr.
    """
    expected = (
        extract_expected_headings(gmassist_or_expected)
        if isinstance(gmassist_or_expected, str)
        else gmassist_or_expected
    )
    actual = extract_expected_headings(enriched)
    label = str(out_path) if out_path is not None else "session-summary.md"
    findings: list[str] = []

    actual_sections = {_normalize_heading(s) for s in actual["sections"]}
    for sec in expected.get("sections", []):
        if _normalize_heading(sec) not in actual_sections:
            findings.append(f"{label}: missing section from gm-assist: ## {sec}")

    actual_scene_positions: dict[str, int] = {}
    for idx, sc in enumerate(actual["scenes"]):
        key = _normalize_heading(sc, strip_scene_prefix=True)
        actual_scene_positions.setdefault(key, idx)

    surviving: list[tuple[str, int]] = []
    for sc in expected.get("scenes", []):
        key = _normalize_heading(sc, strip_scene_prefix=True)
        if key not in actual_scene_positions:
            findings.append(f"{label}: missing scene from gm-assist: ### {sc}")
        else:
            surviving.append((sc, actual_scene_positions[key]))

    for (prev_name, prev_pos), (cur_name, cur_pos) in zip(surviving, surviving[1:]):
        if cur_pos < prev_pos:
            findings.append(
                f"{label}: scenes reordered relative to gm-assist: "
                f"### {cur_name} appears before ### {prev_name}"
            )

    for finding in findings:
        print(f"Warning: {finding}", file=sys.stderr)
    return findings


def _write_output(
    out_path: Path,
    enriched: str,
    declarations: dict[str, str],
    expected_headings: dict[str, list[str]] | None = None,
) -> None:
    review_pronouns(enriched, declarations, out_path)
    if expected_headings is not None:
        check_completeness(expected_headings, enriched, out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(enriched.rstrip() + "\n", encoding="utf-8")
    print(f"\nWrote enriched summary to {out_path} ({len(enriched):,} chars)")


def _save_log(out_path: Path, vtt_path: Path, dialogue_len: int,
              gmassist_body: str, enriched: str, batch_id: str | None) -> None:
    log_dir = out_path.parent / "logs"
    sections = [
        ("VTT", f"{vtt_path.name} — {dialogue_len:,} chars dialogue"),
        ("gm-assist", gmassist_body),
        ("Enriched summary", enriched),
    ]
    if batch_id:
        sections.insert(0, ("Batch", f"id: {batch_id}"))
    log_file = save_log(str(log_dir), sections, stem="enhance_summary")
    print(f"Log saved to: {log_file}")


def _run_streaming(args, system: str, user: str, vtt_path: Path,
                   dialogue_len: int, gmassist_body: str, out_path: Path) -> None:
    client = client_from_args(args)
    print(f"\n[Enhancing summary | model: {args.model} | "
          f"system: {len(system):,} chars | user: {len(user):,} chars]")
    print("=" * 60)
    enriched = stream_api(
        client,
        system=system,
        user=user,
        model=args.model,
        max_tokens=args.max_tokens,
        cache_system=not args.no_cache,
        verbose=args.verbose,
    )
    print("=" * 60)
    _write_output(
        out_path,
        enriched,
        args.pronoun_declarations,
        expected_headings=extract_expected_headings(gmassist_body),
    )
    if not args.no_log:
        _save_log(out_path, vtt_path, dialogue_len, gmassist_body, enriched, None)


def _submit(
    args,
    system: str,
    user: str,
    out_path: Path,
    expected_headings: dict[str, list[str]] | None = None,
) -> str:
    client = client_from_args(args)
    request = build_batch_request(
        custom_id=CUSTOM_ID,
        system=system,
        user=user,
        model=args.model,
        max_tokens=args.max_tokens,
        cache_system=not args.no_cache,
    )
    print(f"\n[Submitting batch | model: {args.model} | 1 request | "
          f"system: {len(system):,} chars | user: {len(user):,} chars]")
    batch_id = submit_batch(client, [request])
    sidecar = _sidecar_path(out_path)
    sidecar_payload = {
        "kind": SIDECAR_KIND,
        "batch_id": batch_id,
        "model": args.model,
        "custom_ids": [CUSTOM_ID],
        "output": str(out_path),
        "pronoun_declarations": args.pronoun_declarations,
        "submitted_at": utc_now_iso(),
    }
    if expected_headings is not None:
        sidecar_payload["expected_headings"] = expected_headings
    write_batch_sidecar(sidecar, sidecar_payload)
    print(f"  Batch ID: {batch_id}")
    print(f"  Sidecar:  {sidecar}")
    return batch_id


def _collect_and_write(args, batch_id: str, out_path: Path,
                       vtt_path: Path | None = None,
                       dialogue_len: int | None = None,
                       gmassist_body: str | None = None,
                       sidecar: Path | None = None,
                       expected_headings: dict[str, list[str]] | None = None) -> None:
    client = client_from_args(args)
    print(f"\n[Collecting batch {batch_id}...]")
    results = collect_batch(client, batch_id)
    record = results.get(CUSTOM_ID)
    if record is None:
        print(f"Error: batch {batch_id} returned no result for custom_id={CUSTOM_ID!r}",
              file=sys.stderr)
        sys.exit(1)
    if record["status"] != "succeeded":
        print(f"Error: batch request {CUSTOM_ID!r} did not succeed: "
              f"{record['status']} — {record.get('error')}", file=sys.stderr)
        sys.exit(1)
    enriched = record["text"] or ""
    if expected_headings is None and gmassist_body is not None:
        expected_headings = extract_expected_headings(gmassist_body)
    _write_output(
        out_path,
        enriched,
        args.pronoun_declarations,
        expected_headings=expected_headings,
    )
    if record.get("usage"):
        print(f"  Usage: {record['usage']}")
    if sidecar and sidecar.exists():
        sidecar.unlink()
        print(f"  Removed sidecar: {sidecar}")
    if not args.no_log and vtt_path is not None and gmassist_body is not None:
        _save_log(out_path, vtt_path, dialogue_len or 0, gmassist_body, enriched, batch_id)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stage 1 — enrich a gm-assist recap with VTT detail (single cached call)."
    )
    parser.add_argument("input", metavar="FILE", nargs="?",
                        help="Zoom .vtt transcript file (optional with --batch --collect)")
    parser.add_argument("--gmassist", "-g", metavar="FILE",
                        help="gm-assist recap (the structural spec). "
                             "Optional with --batch --collect.")
    parser.add_argument("--output", "-o", required=True, metavar="FILE",
                        help="Where to write the enriched session-summary.md "
                             "(typically alongside the gm-assist)")
    parser.add_argument("--party", metavar="FILE", default=None,
                        help="party.md path. When set, a wrong-VTT pre-flight "
                             "runs (aborts before submission if no VTT line "
                             "starts with an expected speaker name). The names "
                             "come from --party-config (#265), not from this "
                             "file, so the two must be passed together; --party "
                             "alone is an error. Omitting both skips the "
                             "pre-flight.")
    parser.add_argument("--party-config", metavar="FILE", default=None,
                        help="party.yaml for declared character pronouns. Defaults "
                             "to the campaign roster above the recap. Pass explicitly "
                             "with --party to enable the speaker pre-flight.")
    parser.add_argument("--players-config", metavar="FILE", default=None,
                        help="players.yaml (conventionally "
                             "<campaign>/config/players.yaml). REQUIRED with "
                             "--party: every display name a recording has used "
                             "for a player is recorded there, the game master's "
                             "included. Replaces the old --gm-player.")
    parser.add_argument("--allow-speaker-mismatch", action="store_true",
                        help="Skip the pre-flight check that aborts when --party "
                             "is provided but no VTT lines match any recorded "
                             "display name.")
    parser.add_argument("--model", default=None)
    add_backend_args(parser)
    parser.add_argument("--fast", action="store_true",
                        help="Use Haiku instead of Sonnet (~4x cheaper, faster)")
    parser.add_argument("--max-tokens", type=int, default=16384,
                        help="Max output tokens (default: 16384 — enriched recaps "
                             "can be large)")
    parser.add_argument("--no-cache", action="store_true",
                        help="Disable prompt caching of the VTT prefix")
    parser.add_argument("--no-log", action="store_true")
    parser.add_argument("--verbose", action="store_true",
                        help="Print system + user prompts before the API call")
    # --batch itself now comes from add_backend_args (spec 004); default mode
    # submits, polls, retrieves, exits.
    parser.add_argument("--submit-only", action="store_true",
                        help="With --batch: submit the batch, write a sidecar, exit. "
                             "Use --collect later to retrieve.")
    parser.add_argument("--collect", action="store_true",
                        help="With --batch: read the sidecar next to --output and "
                             "retrieve results.")
    parser.add_argument("--poll-interval", type=int, default=10,
                        help="Seconds between batch poll requests (default: 10)")
    args = parser.parse_args()

    if args.fast:
        args.model = "claude-haiku-4-5-20251001"
        print("  [fast mode: claude-haiku-4-5-20251001]")

    try:
        model_intent = resolve_cli_model(args, legacy_default=DEFAULT_MODEL)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    effective_model = model_intent.effective_model
    args.model = effective_model

    if (args.submit_only or args.collect) and not args.batch:
        parser.error("--submit-only and --collect require --batch")
    if args.submit_only and args.collect:
        parser.error("--submit-only and --collect are mutually exclusive")

    out_path = Path(args.output).expanduser()

    # ── --batch --collect: no inputs needed, just read the sidecar ──
    if args.batch and args.collect:
        sidecar = _sidecar_path(out_path)
        payload = read_batch_sidecar(sidecar)
        if payload.get("kind") != SIDECAR_KIND:
            print(f"Error: sidecar at {sidecar} is for kind={payload.get('kind')!r}, "
                  f"expected {SIDECAR_KIND!r}", file=sys.stderr)
            sys.exit(1)
        client = client_from_args(args)
        batch_id = payload["batch_id"]
        print(f"[Polling batch {batch_id} (submitted {payload.get('submitted_at')})...]")
        poll_batch(client, batch_id, interval=args.poll_interval,
                   on_tick=lambda b: print("  " + format_batch_progress(b), flush=True))
        try:
            if "pronoun_declarations" in payload:
                args.pronoun_declarations = payload["pronoun_declarations"]
            else:
                roster_path = Path(args.party_config).expanduser() if args.party_config else None
                args.pronoun_declarations = load_declarations(roster_path, out_path)
        except ValueError as exc:
            parser.error(str(exc))
        _collect_and_write(
            args,
            batch_id,
            out_path,
            sidecar=sidecar,
            expected_headings=payload.get("expected_headings"),
        )
        return

    # ── Everything else: need VTT + gm-assist ──
    if not args.input:
        parser.error("input VTT file is required (omit only with --batch --collect)")
    if not args.gmassist:
        parser.error("--gmassist is required (omit only with --batch --collect)")

    vtt_path = Path(args.input).expanduser()
    if not vtt_path.exists():
        print(f"Error: VTT file not found: {vtt_path}", file=sys.stderr)
        sys.exit(1)
    gm_path = Path(args.gmassist).expanduser()
    if not gm_path.exists():
        print(f"Error: gm-assist file not found: {gm_path}", file=sys.stderr)
        sys.exit(1)

    party_path: Path | None = None
    if args.party:
        party_path = Path(args.party).expanduser()
        if not party_path.exists():
            print(f"Error: party file not found: {party_path}", file=sys.stderr)
            sys.exit(1)
        load_file(str(party_path), Path.cwd())
    party_config_path = Path(args.party_config).expanduser() if args.party_config else None
    players_config_path = (
        Path(args.players_config).expanduser() if args.players_config else None
    )

    system, user, dialogue, gmassist_body = _build_prompts(
        vtt_path, gm_path,
        party_path=party_path,
        party_config_path=party_config_path,
        players_config_path=players_config_path,
        allow_speaker_mismatch=args.allow_speaker_mismatch,
    )

    try:
        args.pronoun_declarations = load_declarations(party_config_path, gm_path)
    except ValueError as exc:
        parser.error(str(exc))
    constraint = pronoun_constraint(args.pronoun_declarations)
    if constraint:
        review_pronouns(gmassist_body, args.pronoun_declarations, gm_path)
        user = f"{constraint}\n\n{user}"

    if not args.batch:
        _run_streaming(args, system, user, vtt_path, len(dialogue), gmassist_body, out_path)
        return

    # ── --batch --submit-only: detached, sidecar-based (unchanged; FR-012) ──
    expected_headings = extract_expected_headings(gmassist_body)
    if args.submit_only:
        _submit(args, system, user, out_path, expected_headings=expected_headings)
        print("\nSubmit-only: exiting. Run with --batch --collect to retrieve later.")
        return

    # ── Plain --batch: submit + poll + collect in one run_batch call, no
    # sidecar ever written (mirrors scene_extract.py's blocking path) ──
    request = build_batch_request(
        custom_id=CUSTOM_ID, system=system, user=user, model=args.model,
        max_tokens=args.max_tokens, cache_system=not args.no_cache,
    )
    client = client_from_args(args)
    print(f"\n[Batch | model: {args.model} | 1 request | "
          f"system: {len(system):,} chars | user: {len(user):,} chars]")
    results = run_batch(client, [request], label="enhance", poll_interval=args.poll_interval)
    record = results[CUSTOM_ID]
    if record["status"] != "succeeded":
        print(f"FAILED {CUSTOM_ID}: {record['status']} {record.get('error')}",
              file=sys.stderr)
        sys.exit(1)
    enriched = record["text"] or ""
    _write_output(
        out_path,
        enriched,
        args.pronoun_declarations,
        expected_headings=expected_headings,
    )
    if record.get("usage"):
        print(f"  Usage: {record['usage']}")
    if not args.no_log:
        _save_log(out_path, vtt_path, len(dialogue), gmassist_body, enriched, None)


if __name__ == "__main__":
    main()
