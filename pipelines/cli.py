"""Discover and run CampaignGenerator's installed tools from one command."""

from __future__ import annotations

from importlib import metadata
from pathlib import Path
import sys

_DISTRIBUTION = "campaigngenerator"
_HELP = ("-h", "--help")

# Presentation details only. Installed entry points determine dispatch.
_GROUPS = (
    ("Workspace and setup", ("pipelines.workspace", "server")),
    ("Session prep", ("pipelines.session_prep", "pipelines.npc_agent")),
    ("Story state", ("pipelines.story",)),
    ("Session documents", ("session_doc",)),
    (
        "Grounding",
        ("pipelines.grounding", "pipelines.ensemble", "pipelines.summary_native"),
    ),
    ("Library and retrieval", ("pipelines.library", "pipelines.rlm")),
    (
        "Sources and entities",
        ("pipelines.content_ingest", "entity_registry", "provenance", "pipelines.who_is_who"),
    ),
    ("Integrations", ("pipelines.integrations", "scabard_sdk")),
)
_SERVER_HELP = {
    "kanka_mcp": "Start the Kanka MCP server on standard input and output.",
    "mcp_server": "Start the CampaignGenerator retrieval MCP server on standard input and output.",
    "provenance_mcp": "Start the source provenance MCP server on standard input and output.",
    "registry_mcp": "Start the entity registry MCP server on standard input and output.",
}
_DESCRIPTIONS = {
    "apply_ingest_manifest": "Import the sources listed in a retrieval manifest.",
    "arc_triggers": "Find candidate character arc score triggers in campaign evidence.",
    "assemble": "Assemble the reviewed scenes into a session document.",
    "build_recent_events": "Build a recent-events document from the campaign event spine.",
    "calibrate_embed": "Calibrate the embedding threshold used to merge ensemble facts.",
    "campaign_state": "Build the campaign state document from session summaries.",
    "check_consistency": "Check a session document against campaign context.",
    "configure_mcp": "Generate MCP server configuration for a campaign workspace.",
    "configure_openclaw_mcp": "Add CampaignGenerator MCP servers to OpenClaw configuration.",
    "convert_book": "Convert a source PDF to the 5etools adventure data format.",
    "distill": "Distill session summaries into the world state document.",
    "dnd_sheet": "Convert a D&D Beyond character sheet PDF to Markdown.",
    "dossier_proposer": "Build a dossier proposal from retrieved sources for human review.",
    "enhance_summary": "Enrich a GM recap with detail from the session transcript.",
    "ensemble": "Extract and consolidate campaign evidence.",
    "ensemble_batch": "Run ensemble extraction for multiple selected chapters.",
    "ensemble_extract": "Extract campaign facts with the ensemble's specialized passes.",
    "ensemble_merge": "Merge and deduplicate facts from ensemble extraction passes.",
    "event_spine": "Build the ordered campaign event record.",
    "excerpt_misses": "Classify why summary-native support excerpts miss their cited targets.",
    "extract_facts": "Extract campaign facts from a session summary.",
    "facts_to_state": "Project extracted facts into entity state.",
    "fivetools_catalog": "Build and search a 5etools name index (canonical and campaign-scoped).",
    "fivetools_ingest": "Import a 5etools JSON document into MemPalace.",
    "grounding_sections": "Build grounding documents from projected state.",
    "kanka_push": "Publish a world state document to Kanka.",
    "kanka_sync": "Pull Kanka world state into a CampaignGenerator grounding document.",
    "launch_5etools_mcp": "Start the 5etools MCP server for a campaign workspace.",
    "library": "Search and manage the RPG source library.",
    "make_tracking": "Extract a progress tracking list from an adventure or campaign document.",
    "migrate": "Run one-shot CampaignGenerator workspace and data migrations.",
    "narrate_chapter": "Render a chapter as plain-prose narrative.",
    "narration_wiki": "Manage the narration wiki and its review workflow.",
    "new_workspace": "Create a CampaignGenerator workspace and starter configuration.",
    "normalize_bible_headings": "Normalize ambiguous headings in a campaign's master narrative.",
    "npc_agent": "Find NPC presence candidates and knowledge boundaries.",
    "npc_table": "Build an NPC reference table from campaign documents.",
    "party": "Build the party grounding document.",
    "planning": "Build campaign planning documents and NPC dossiers.",
    "players": "Inspect player records and report roster drift.",
    "polish": "Polish the assembled campaign prose.",
    "prep": "Prepare a session from campaign context and selected beats.",
    "provenance": "Search the campaign corpus with source evidence.",
    "query": "Query campaign summaries.",
    "query_rpg_lib": "Search the RPG source catalog and produce reference entries.",
    "registry": "Inspect, validate, and maintain the entity registry.",
    "renumber_chapters": "Align chapter headings and frontmatter with canonical chapter filenames.",
    "rpg_retriever": "Retrieve RPG source material for a campaign task.",
    "scabard_sync": "Publish campaign documents as structured Scabard pages.",
    "scene_extract": "Extract scene-anchored material from a session transcript.",
    "sd_agent": "Run a session document stage, check its output, and stop for review.",
    "sd_compose": "Combine a narration with its authored record.",
    "sd_consistency": "Run the session document consistency pass.",
    "sd_corrections": "Apply recorded transcript corrections to produce a cleaned VTT.",
    "sd_sense_check": "Review likely transcript mishearings and record approved cue edits.",
    "sd_narrate": "Write prose for reviewed session scenes.",
    "sd_plan": "Build a narrative plan for a session document.",
    "sd_review": "Export a narrated scene for gap review.",
    "sd_verify_quotes": "Check session document quotes against their source transcript.",
    "sheet_frontmatter": "Propose structured frontmatter for a character sheet.",
    "spell_canon": "Normalize proper names in the campaign bible against canon.",
    "split_chapters": "Split a campaign's master narrative into chapter files.",
    "story_decision": "Preview and apply approved GM decisions.",
    "story_migration": "Preview, prepare, and rehearse a story-record migration.",
    "suggest_conversion": "Suggest source conversion commands for retrieved references.",
    "summary_map": "Propose a mapping between chapters and session summaries.",
    "summary_native": "Extract, review, and build state from session summaries.",
    "summary_pronouns": "Check a session summary against declared PC pronouns.",
    "synthesise_facts": "Build profile summaries from merged ensemble facts.",
    "synthesise_polish": "Render merged facts as readable extraction notes.",
    "synthesise_world_state": "Build a world state document from merged ensemble facts.",
    "thread_registry": "Inspect and maintain campaign plot threads.",
    "transform": "Convert a dossier into session prep input.",
    "voice_lint": "Flag recurring narration tics in assembled prose.",
    "vtt_voice_compare": "Compare a player's transcript lines with their voice guide.",
    "who_is_who": "Propose, verify, review, and record identities for unnamed campaign characters.",
}


def _inventory() -> dict[str, metadata.EntryPoint]:
    entries = {}
    seen = set()
    for entry in metadata.distribution(_DISTRIBUTION).entry_points:
        if entry.group != "console_scripts":
            continue
        if entry.name in seen:
            raise ValueError(f"Duplicate CampaignGenerator command: {entry.name}")
        seen.add(entry.name)
        if entry.name != "cg":
            entries[entry.name] = entry
    return entries


def _description(name: str) -> str:
    if name in _SERVER_HELP:
        return _SERVER_HELP[name]
    if name in _DESCRIPTIONS:
        return _DESCRIPTIONS[name]
    if name.startswith("sd_"):
        return "Session documents: " + name[3:].replace("_", " ") + "."
    label = name.replace("_", " ").replace("-", " ")
    return label[:1].upper() + label[1:] + "."


def _group(entry: metadata.EntryPoint) -> str:
    for title, prefixes in _GROUPS:
        if any(
            entry.module == prefix or entry.module.startswith(prefix + ".")
            for prefix in prefixes
        ):
            return title
    return "Other commands"


def _show_index(entries: dict[str, metadata.EntryPoint]) -> None:
    print("Usage: cg <command> [args]")
    print("Use cg <command> --help for command-specific usage.")
    groups: dict[str, list[str]] = {}
    for name in sorted(entries):
        groups.setdefault(_group(entries[name]), []).append(name)
    for title in [*(title for title, _ in _GROUPS), "Other commands"]:
        names = groups.get(title)
        if names:
            print(f"\n{title}")
            width = max(map(len, names))
            for name in names:
                print(f"  {name:<{width}}  {_description(name)}")


def main(argv: list[str] | None = None) -> int | None:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        entries = _inventory()
    except metadata.PackageNotFoundError:
        print("cg: Install CampaignGenerator before running cg.", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"cg: {exc}", file=sys.stderr)
        return 1
    if not args or (len(args) == 1 and args[0] in _HELP):
        _show_index(entries)
        return 0
    name, *rest = args
    if name not in entries:
        print(f"cg: Unknown command {name!r}. See cg --help.", file=sys.stderr)
        return 2
    if name in _SERVER_HELP and len(rest) == 1 and rest[0] in _HELP:
        print(f"Usage: cg {name}\n{_SERVER_HELP[name]}")
        return 0
    original = sys.argv
    try:
        # Match the installed console-script convention for entry points that
        # read argv directly, including parsers created during module import.
        program = (
            Path(original[0]).with_name(name)
            if original and original[0]
            else Path(name)
        )
        sys.argv = [str(program), *rest]
        return entries[name].load()()
    finally:
        sys.argv = original


if __name__ == "__main__":
    raise SystemExit(main())
