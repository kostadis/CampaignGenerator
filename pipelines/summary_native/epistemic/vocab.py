"""Closed vocabulary builder (`vocab.json` + `Schema.lean`) from campaign canon and `secrets.yaml`."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import unicodedata

import yaml

from campaignlib.party_config import PARTY_CONFIG_FILENAME, load_party_config
from campaignlib.planning_config import PLANNING_CONFIG_FILENAME, load_planning_config
from campaignlib.registry import Registry, load_registry
from campaignlib.textproc import norm_subject
from campaignlib.util import atomic_write_text
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_VOCAB_COLLISION,
    EPISTEMIC_VOCAB_UNKNOWN,
    EXIT_USAGE,
    EpistemicError,
)
from pipelines.summary_native.epistemic.locks import safe_campaign_path
from pipelines.summary_native.epistemic.models import (
    SecretSpec,
    VocabEntry,
    VocabManifest,
    find_forbidden_codepoint,
)

SECRETS_REL_PATH = "docs/epistemic/secrets.yaml"
VOCAB_REL_PATH = "docs/epistemic/vocab.json"
SCHEMA_LEAN_REL_PATH = "docs/epistemic/lean/Epistemic/Schema.lean"

PARTY_FACTION_NAME = "The Party"
_SECRET_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")

SECRETS_SCAFFOLD_YAML = """\
# Curated plot secrets for the advisory epistemic continuity ledger.
# Add entries under `secrets` and optional `faction_members`, then run:
#   cg summary_native epistemic init --sync --campaign-dir <campaign-dir>
version: 1
secrets: []
faction_members: {}
"""


class _StrictYamlLoader(yaml.SafeLoader):
    """YAML SafeLoader that refuses duplicate mapping keys."""


def _construct_strict_mapping(loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate YAML key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictYamlLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_strict_mapping,
)


def _require_clean_str(value: str, *, field_label: str, source_label: str) -> None:
    bad = find_forbidden_codepoint(value)
    if bad is not None:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} {field_label} contains forbidden {bad}",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "field": field_label, "reason": bad},
        )


def mangle_lean_ctor(name: str, prefix: str) -> str:
    """Deterministically map a canonical name or secret ID to an ASCII Lean constructor."""
    ascii_text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    ascii_text = re.sub(r"['’`]", "", ascii_text)
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    if not slug:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Cannot derive an ASCII Lean constructor slug from {name!r}",
            exit_code=EXIT_USAGE,
            details={"name": name, "prefix": prefix},
        )
    return f"{prefix}_{slug}"


def _dedup_preserve(items: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        val = raw.strip()
        key = val.casefold()
        if val and key not in seen:
            seen.add(key)
            out.append(val)
    return tuple(out)


def _check_registry_anti_merge_guards(
    registry: Registry,
    canonical: str,
    aliases: list[str],
    *,
    source: str,
) -> None:
    """Verify `[canonical, *aliases]` does not violate `distinct`, `rejected_aliases`, or `not_entities`."""
    forms_norm = {norm_subject(s) for s in [canonical, *aliases] if norm_subject(s)}
    not_entity_norms = {norm_subject(k): k for k in registry.not_entities}
    hit_not_ent = sorted(not_entity_norms[n] for n in (forms_norm & set(not_entity_norms)))
    if hit_not_ent:
        raise EpistemicError(
            EPISTEMIC_VOCAB_COLLISION,
            f"Entry {canonical!r} ({source}) collides with registry `not_entities` ruling: {hit_not_ent}",
            exit_code=EXIT_USAGE,
            details={"entity": canonical, "source": source, "not_entities": hit_not_ent},
        )
    for pair in registry.distinct:
        if len(pair) == 2 and norm_subject(pair[0]) in forms_norm and norm_subject(pair[1]) in forms_norm:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Entry {canonical!r} ({source}) merges distinct entities {pair!r}",
                exit_code=EXIT_USAGE,
                details={"entity": canonical, "source": source, "distinct_pair": list(pair)},
            )
    for group in registry.rejected_aliases:
        matched = [m for m in group if norm_subject(m) in forms_norm]
        if len(matched) >= 2:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Entry {canonical!r} ({source}) merges rejected_aliases group {group!r}",
                exit_code=EXIT_USAGE,
                details={"entity": canonical, "source": source, "rejected_aliases": list(group)},
            )


def _load_actors_and_factions(
    campaign_dir: Path,
) -> tuple[tuple[VocabEntry, ...], tuple[VocabEntry, ...], tuple[str, ...]]:
    registry_path = safe_campaign_path(
        campaign_dir,
        "docs/entity_registry.yaml",
        allow_missing=True,
        error_code=EPISTEMIC_CONFIG_ERROR,
        exit_code=EXIT_USAGE,
    )
    if not registry_path.is_file():
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Missing required entity registry at {registry_path}",
            exit_code=EXIT_USAGE,
            details={"path": "docs/entity_registry.yaml"},
        )
    try:
        registry = load_registry(registry_path)
    except Exception as exc:  # noqa: BLE001
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Invalid entity registry {registry_path}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": "docs/entity_registry.yaml"},
        ) from exc

    safe_campaign_path(
        campaign_dir,
        "config",
        allow_missing=True,
        error_code=EPISTEMIC_CONFIG_ERROR,
        exit_code=EXIT_USAGE,
    )
    party_path = safe_campaign_path(
        campaign_dir,
        f"config/{PARTY_CONFIG_FILENAME}",
        allow_missing=True,
        error_code=EPISTEMIC_CONFIG_ERROR,
        exit_code=EXIT_USAGE,
    )
    try:
        party_cfg = load_party_config(party_path) if party_path.is_file() else None
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Invalid party configuration {party_path}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": f"config/{PARTY_CONFIG_FILENAME}"},
        ) from exc

    planning_path = safe_campaign_path(
        campaign_dir,
        f"config/{PLANNING_CONFIG_FILENAME}",
        allow_missing=True,
        error_code=EPISTEMIC_CONFIG_ERROR,
        exit_code=EXIT_USAGE,
    )
    try:
        planning_cfg = load_planning_config(planning_path) if planning_path.is_file() else None
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Invalid planning configuration {planning_path}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": f"config/{PLANNING_CONFIG_FILENAME}"},
        ) from exc

    # Build Actor table (registry npc + deity first, then party.yaml PCs).
    # Record value: (canonical, primary_source, aliases_list, contributing_sources_set)
    actor_records: dict[str, tuple[str, str, list[str], set[str]]] = {}
    actor_surface_owner: dict[str, str] = {}

    def register_actor(name: str, source: str, aliases: list[str]) -> str:
        _require_clean_str(name, field_label="actor name", source_label=source)
        for alias in aliases:
            _require_clean_str(alias, field_label=f"alias of {name!r}", source_label=source)

        canonical = name.strip()
        ckey = canonical.casefold()
        clean_aliases = [a.strip() for a in aliases if a.strip() and a.strip().casefold() != ckey]
        forms = [canonical, *clean_aliases]
        matched_owners = {
            actor_surface_owner[form.casefold()]
            for form in forms
            if form.casefold() in actor_surface_owner
        }

        if len(matched_owners) > 1:
            owners_sorted = sorted(matched_owners)
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Actor entry {canonical!r} ({source}) bridges distinct registered actors: {owners_sorted}",
                exit_code=EXIT_USAGE,
                details={"actor": canonical, "source": source, "owners": owners_sorted},
            )

        if len(matched_owners) == 1:
            orig_canonical = next(iter(matched_owners))
            orig_key = orig_canonical.casefold()
            _, orig_source, existing_aliases, contrib_sources = actor_records[orig_key]

            # Never merge same-source duplicates (e.g., two duplicate PCs in party.yaml)
            # and only merge an external source onto an authoritative `entity_registry:*` entry.
            if not orig_source.startswith("entity_registry:") or source in contrib_sources:
                raise EpistemicError(
                    EPISTEMIC_VOCAB_COLLISION,
                    f"Duplicate or colliding actor entry {canonical!r} in {source} (already claimed by {orig_canonical!r})",
                    exit_code=EXIT_USAGE,
                    details={"actor": canonical, "source": source, "owner": orig_canonical},
                )

            # Incoming canonical name itself MUST match the registry entity's canonical name
            # or one of that registry entity's declared aliases (preventing silent merge when
            # two distinct people merely share a nickname like `"Al"`).
            registry_surfaces = {orig_key, *(a.casefold() for a in existing_aliases)}
            if ckey not in registry_surfaces:
                raise EpistemicError(
                    EPISTEMIC_VOCAB_COLLISION,
                    f"Actor {canonical!r} ({source}) collides on alias with distinct registry actor {orig_canonical!r}",
                    exit_code=EXIT_USAGE,
                    details={"actor": canonical, "source": source, "owner": orig_canonical},
                )

            combined_aliases = [*existing_aliases, *[f for f in forms if f.casefold() != orig_key]]
            _check_registry_anti_merge_guards(registry, orig_canonical, combined_aliases, source=source)

            for form in forms:
                fkey = form.casefold()
                if fkey and fkey != orig_key:
                    actor_surface_owner[fkey] = orig_canonical
                    if fkey not in registry_surfaces:
                        existing_aliases.append(form)
            contrib_sources.add(source)
            actor_records[orig_key] = (orig_canonical, orig_source, existing_aliases, contrib_sources)
            return orig_canonical

        _check_registry_anti_merge_guards(registry, canonical, clean_aliases, source=source)
        actor_surface_owner[ckey] = canonical
        dedup_aliases: list[str] = []
        for atext in clean_aliases:
            akey = atext.casefold()
            if akey not in actor_surface_owner:
                actor_surface_owner[akey] = canonical
                dedup_aliases.append(atext)
        actor_records[ckey] = (canonical, source, dedup_aliases, {source})
        return canonical

    for ent in registry.entities:
        if ent.type in {"npc", "deity"}:
            register_actor(ent.name, f"entity_registry:{ent.type}", list(ent.aliases))

    party_pc_names: list[str] = []
    if party_cfg is not None:
        for pc in party_cfg.characters:
            pc_aliases = list(pc.aliases)
            if pc.sheet_name and pc.sheet_name.strip().casefold() != pc.name.strip().casefold():
                pc_aliases.append(pc.sheet_name.strip())
            resolved_pc = register_actor(pc.name, "party.yaml", pc_aliases)
            party_pc_names.append(resolved_pc)

    actor_ctors: dict[str, str] = {}
    actor_entries: list[VocabEntry] = []
    for _, (canonical, source, aliases, _) in sorted(actor_records.items(), key=lambda kv: (kv[0], kv[1][0])):
        ctor = mangle_lean_ctor(canonical, "a")
        if ctor in actor_ctors and actor_ctors[ctor] != canonical:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Lean Actor constructor {ctor!r} collides between {actor_ctors[ctor]!r} and {canonical!r}",
                exit_code=EXIT_USAGE,
                details={"lean_ctor": ctor, "entities": [actor_ctors[ctor], canonical]},
            )
        actor_ctors[ctor] = canonical
        actor_entries.append(
            VocabEntry(
                canonical=canonical,
                lean_ctor=ctor,
                kind="actor",
                source=source,
                aliases=_dedup_preserve(aliases),
            )
        )

    # Build Faction table: reserve built-in `"The Party"` exclusively for `builtin:party`,
    # then register `entity_registry:faction` and `planning.yaml` factions.
    faction_records: dict[str, tuple[str, str, list[str], set[str]]] = {}
    faction_surface_owner: dict[str, str] = {}

    party_key = PARTY_FACTION_NAME.casefold()
    faction_records[party_key] = (PARTY_FACTION_NAME, "builtin:party", [], {"builtin:party"})
    faction_surface_owner[party_key] = PARTY_FACTION_NAME

    def register_faction(name: str, source: str, aliases: list[str] | None = None) -> str:
        _require_clean_str(name, field_label="faction name", source_label=source)
        for alias in aliases or []:
            _require_clean_str(alias, field_label=f"alias of {name!r}", source_label=source)

        canonical = name.strip()
        ckey = canonical.casefold()
        clean_aliases = [a.strip() for a in (aliases or []) if a.strip() and a.strip().casefold() != ckey]
        forms = [canonical, *clean_aliases]
        matched_owners = {
            faction_surface_owner[form.casefold()]
            for form in forms
            if form.casefold() in faction_surface_owner
        }

        if PARTY_FACTION_NAME in matched_owners:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Faction {canonical!r} ({source}) collides with reserved built-in faction {PARTY_FACTION_NAME!r}",
                exit_code=EXIT_USAGE,
                details={"faction": canonical, "source": source, "reserved": PARTY_FACTION_NAME},
            )

        if len(matched_owners) > 1:
            owners_sorted = sorted(matched_owners)
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Faction entry {canonical!r} ({source}) bridges distinct registered factions: {owners_sorted}",
                exit_code=EXIT_USAGE,
                details={"faction": canonical, "source": source, "owners": owners_sorted},
            )

        if len(matched_owners) == 1:
            orig_canonical = next(iter(matched_owners))
            orig_key = orig_canonical.casefold()
            _, orig_source, existing_aliases, contrib_sources = faction_records[orig_key]
            if orig_source != "entity_registry:faction" or source in contrib_sources:
                raise EpistemicError(
                    EPISTEMIC_VOCAB_COLLISION,
                    f"Duplicate or colliding faction entry {canonical!r} in {source} (already claimed by {orig_canonical!r})",
                    exit_code=EXIT_USAGE,
                    details={"faction": canonical, "source": source, "owner": orig_canonical},
                )
            registry_surfaces = {orig_key, *(a.casefold() for a in existing_aliases)}
            if ckey not in registry_surfaces:
                raise EpistemicError(
                    EPISTEMIC_VOCAB_COLLISION,
                    f"Faction {canonical!r} ({source}) collides on alias with distinct registry faction {orig_canonical!r}",
                    exit_code=EXIT_USAGE,
                    details={"faction": canonical, "source": source, "owner": orig_canonical},
                )
            combined_aliases = [*existing_aliases, *[f for f in forms if f.casefold() != orig_key]]
            _check_registry_anti_merge_guards(registry, orig_canonical, combined_aliases, source=source)
            for form in forms:
                fkey = form.casefold()
                if fkey and fkey != orig_key:
                    faction_surface_owner[fkey] = orig_canonical
                    if fkey not in registry_surfaces:
                        existing_aliases.append(form)
            contrib_sources.add(source)
            faction_records[orig_key] = (orig_canonical, orig_source, existing_aliases, contrib_sources)
            return orig_canonical

        _check_registry_anti_merge_guards(registry, canonical, clean_aliases, source=source)
        faction_surface_owner[ckey] = canonical
        dedup_aliases: list[str] = []
        for atext in clean_aliases:
            akey = atext.casefold()
            if akey not in faction_surface_owner:
                faction_surface_owner[akey] = canonical
                dedup_aliases.append(atext)
        faction_records[ckey] = (canonical, source, dedup_aliases, {source})
        return canonical

    for ent in registry.entities:
        if ent.type == "faction":
            register_faction(ent.name, "entity_registry:faction", list(ent.aliases))
    if planning_cfg is not None:
        for fac in planning_cfg.factions:
            register_faction(fac.name, "planning.yaml")

    faction_ctors: dict[str, str] = {}
    faction_entries: list[VocabEntry] = []
    for _, (canonical, source, aliases, _) in sorted(faction_records.items(), key=lambda kv: (kv[0], kv[1][0])):
        ctor = mangle_lean_ctor(canonical, "f")
        if ctor in faction_ctors and faction_ctors[ctor] != canonical:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Lean Faction constructor {ctor!r} collides between {faction_ctors[ctor]!r} and {canonical!r}",
                exit_code=EXIT_USAGE,
                details={"lean_ctor": ctor, "entities": [faction_ctors[ctor], canonical]},
            )
        faction_ctors[ctor] = canonical
        faction_entries.append(
            VocabEntry(
                canonical=canonical,
                lean_ctor=ctor,
                kind="faction",
                source=source,
                aliases=_dedup_preserve(aliases),
            )
        )

    return tuple(actor_entries), tuple(faction_entries), _dedup_preserve(party_pc_names)


def parse_and_validate_secrets(
    secrets_text: str,
    *,
    actors: tuple[VocabEntry, ...],
    factions: tuple[VocabEntry, ...],
    party_pcs: tuple[str, ...],
    source_label: str = SECRETS_REL_PATH,
) -> VocabManifest:
    """Parse `secrets.yaml` and resolve all actor/faction references against the closed canon."""
    _require_clean_str(secrets_text, field_label="document", source_label=source_label)
    try:
        raw = yaml.load(secrets_text, Loader=_StrictYamlLoader)
    except yaml.YAMLError as exc:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Malformed YAML in {source_label}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        ) from exc

    if not isinstance(raw, dict):
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} must contain a top-level YAML mapping",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        )

    extra_top = sorted(set(raw.keys()) - {"version", "secrets", "faction_members"})
    if extra_top:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} contains unsupported top-level key(s): {', '.join(extra_top)}",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "unsupported_keys": extra_top},
        )

    version = raw.get("version")
    if isinstance(version, bool) or version != 1:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} must declare `version: 1` (got {version!r})",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "version": version},
        )

    if "secrets" not in raw or not isinstance(raw["secrets"], list):
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} must declare `secrets` as a list",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        )

    base_vocab = VocabManifest(version=1, actors=actors, factions=factions)

    seen_secret_ids: set[str] = set()
    secret_ctors: dict[str, str] = {}
    parsed_secrets: list[SecretSpec] = []
    unknown_knowers: list[dict[str, str]] = []

    for idx, entry in enumerate(raw["secrets"], start=1):
        if not isinstance(entry, dict):
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secrets[{idx}] must be a mapping",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "index": idx},
            )
        extra_keys = sorted(set(entry.keys()) - {"id", "summary", "allow_direct_discovery", "initial_knowers", "tags"})
        if extra_keys:
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secrets[{idx}] has unsupported key(s): {', '.join(extra_keys)}",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "index": idx, "unsupported_keys": extra_keys},
            )
        sec_id = entry.get("id")
        if not isinstance(sec_id, str) or not _SECRET_ID_RE.match(sec_id):
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secrets[{idx}] `id` must be snake_case ASCII matching `^[a-z][a-z0-9_]*$` (got {sec_id!r})",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "index": idx, "id": sec_id},
            )
        if sec_id in seen_secret_ids:
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} has duplicate secret id {sec_id!r}",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "duplicate_id": sec_id},
            )
        seen_secret_ids.add(sec_id)

        summary = entry.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secret {sec_id!r} must have a non-empty string `summary`",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "secret_id": sec_id},
            )
        _require_clean_str(summary, field_label=f"secret {sec_id!r} summary", source_label=source_label)

        allow_direct = entry.get("allow_direct_discovery")
        if not isinstance(allow_direct, bool):
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secret {sec_id!r} must declare boolean `allow_direct_discovery`",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "secret_id": sec_id},
            )

        knowers_raw = entry.get("initial_knowers")
        if not isinstance(knowers_raw, list) or any(not isinstance(k, str) or not k.strip() for k in knowers_raw):
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secret {sec_id!r} must declare `initial_knowers` as a list of actor names",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "secret_id": sec_id},
            )
        resolved_knowers: list[str] = []
        for knower_name in knowers_raw:
            _require_clean_str(knower_name, field_label=f"secret {sec_id!r} initial_knowers", source_label=source_label)
            resolved = base_vocab.resolve_actor(knower_name)
            if resolved is None:
                unknown_knowers.append({"secret": sec_id, "actor": knower_name.strip()})
            else:
                resolved_knowers.append(resolved.canonical)

        tags_raw = entry.get("tags", [])
        if not isinstance(tags_raw, list) or any(not isinstance(t, str) or not t.strip() for t in tags_raw):
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} secret {sec_id!r} `tags` must be a list of non-empty strings",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "secret_id": sec_id},
            )
        for tag in tags_raw:
            _require_clean_str(tag, field_label=f"secret {sec_id!r} tags", source_label=source_label)

        ctor = mangle_lean_ctor(sec_id, "s")
        if ctor in secret_ctors and secret_ctors[ctor] != sec_id:
            raise EpistemicError(
                EPISTEMIC_VOCAB_COLLISION,
                f"Lean Secret constructor {ctor!r} collides between {secret_ctors[ctor]!r} and {sec_id!r}",
                exit_code=EXIT_USAGE,
                details={"lean_ctor": ctor, "secrets": [secret_ctors[ctor], sec_id]},
            )
        secret_ctors[ctor] = sec_id
        parsed_secrets.append(
            SecretSpec(
                id=sec_id,
                lean_ctor=ctor,
                summary=summary.strip(),
                allow_direct_discovery=allow_direct,
                initial_knowers=_dedup_preserve(resolved_knowers),
                tags=_dedup_preserve(tags_raw),
            )
        )

    faction_members_map: dict[str, list[str]] = {entry.canonical: [] for entry in factions}
    party_faction = base_vocab.resolve_faction(PARTY_FACTION_NAME)
    if party_faction is not None:
        faction_members_map[party_faction.canonical].extend(party_pcs)

    unknown_factions: list[str] = []
    unknown_faction_actors: list[dict[str, str]] = []
    if "faction_members" in raw and raw["faction_members"] is not None:
        fm_raw = raw["faction_members"]
        if not isinstance(fm_raw, dict):
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} `faction_members` must be a mapping of faction -> actor list",
                exit_code=EXIT_USAGE,
                details={"path": source_label},
            )
        for fac_name, members_raw in fm_raw.items():
            if not isinstance(fac_name, str) or not fac_name.strip():
                raise EpistemicError(
                    EPISTEMIC_SCHEMA_INVALID,
                    f"{source_label} `faction_members` keys must be non-empty faction names",
                    exit_code=EXIT_USAGE,
                    details={"path": source_label},
                )
            _require_clean_str(fac_name, field_label="faction_members key", source_label=source_label)
            if not isinstance(members_raw, list) or any(not isinstance(m, str) or not m.strip() for m in members_raw):
                raise EpistemicError(
                    EPISTEMIC_SCHEMA_INVALID,
                    f"{source_label} `faction_members[{fac_name!r}]` must be a list of actor names",
                    exit_code=EXIT_USAGE,
                    details={"path": source_label, "faction": fac_name},
                )
            resolved_fac = base_vocab.resolve_faction(fac_name)
            if resolved_fac is None:
                unknown_factions.append(fac_name.strip())
                continue
            for member_name in members_raw:
                _require_clean_str(member_name, field_label=f"faction_members[{fac_name!r}]", source_label=source_label)
                resolved_actor = base_vocab.resolve_actor(member_name)
                if resolved_actor is None:
                    unknown_faction_actors.append(
                        {"faction": resolved_fac.canonical, "actor": member_name.strip()}
                    )
                else:
                    faction_members_map[resolved_fac.canonical].append(resolved_actor.canonical)

    if unknown_knowers or unknown_factions or unknown_faction_actors:
        parts: list[str] = []
        if unknown_knowers:
            formatted = ", ".join(f"{item['actor']!r} (secret {item['secret']!r})" for item in unknown_knowers)
            parts.append(f"unknown initial_knowers: {formatted}")
        if unknown_factions:
            parts.append(f"unknown factions in faction_members: {', '.join(repr(f) for f in unknown_factions)}")
        if unknown_faction_actors:
            formatted = ", ".join(
                f"{item['actor']!r} (faction {item['faction']!r})" for item in unknown_faction_actors
            )
            parts.append(f"unknown actors in faction_members: {formatted}")
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Out-of-vocabulary reference(s) in {source_label}: {'; '.join(parts)}",
            exit_code=EXIT_USAGE,
            details={
                "path": source_label,
                "unknown_initial_knowers": unknown_knowers,
                "unknown_factions": unknown_factions,
                "unknown_faction_members": unknown_faction_actors,
            },
        )

    cleaned_fm = {
        fac: _dedup_preserve(members)
        for fac, members in sorted(faction_members_map.items())
    }
    return VocabManifest(
        version=1,
        actors=actors,
        factions=factions,
        secrets=tuple(parsed_secrets),
        faction_members=cleaned_fm,
    )


def load_campaign_vocab(campaign_dir: Path, *, secrets_text: str | None = None) -> VocabManifest:
    """Load `entity_registry.yaml`, optional `party.yaml`/`planning.yaml`, and `secrets.yaml`."""
    actors, factions, party_pcs = _load_actors_and_factions(campaign_dir)
    if secrets_text is None:
        secrets_file = safe_campaign_path(
            campaign_dir,
            SECRETS_REL_PATH,
            allow_missing=True,
            error_code=EPISTEMIC_CONFIG_ERROR,
            exit_code=EXIT_USAGE,
        )
        if not secrets_file.is_file():
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Missing secrets file at {secrets_file}",
                exit_code=EXIT_USAGE,
                details={"path": SECRETS_REL_PATH},
            )
        try:
            secrets_text = secrets_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"Unreadable secrets file {SECRETS_REL_PATH}: {exc}",
                exit_code=EXIT_USAGE,
                details={"path": SECRETS_REL_PATH},
            ) from exc
    return parse_and_validate_secrets(
        secrets_text,
        actors=actors,
        factions=factions,
        party_pcs=party_pcs,
    )


def _render_inductive(type_name: str, ctors: list[str]) -> str:
    lines = [f"inductive {type_name}"]
    for ctor in ctors:
        lines.append(f"  | {ctor}")
    lines.append("  deriving DecidableEq, Repr")
    return "\n".join(lines)


def render_schema_lean(vocab: VocabManifest) -> str:
    """Render deterministic `Epistemic/Schema.lean` for `vocab`."""
    actor_ctors = [entry.lean_ctor for entry in vocab.actors]
    faction_ctors = [entry.lean_ctor for entry in vocab.factions]
    secret_ctors = [spec.lean_ctor for spec in vocab.secrets]

    actor_ctor_by_name = {entry.canonical: entry.lean_ctor for entry in vocab.actors}

    if vocab.secrets:
        allow_lines = ["def allowDirectDiscovery : Secret → Bool"]
        for spec in vocab.secrets:
            val = "true" if spec.allow_direct_discovery else "false"
            allow_lines.append(f"  | .{spec.lean_ctor} => {val}")
        allow_block = "\n".join(allow_lines)
    else:
        allow_block = "def allowDirectDiscovery : Secret → Bool := fun s => nomatch s"

    knower_pairs: list[str] = []
    for spec in vocab.secrets:
        for actor_name in spec.initial_knowers:
            actor_ctor = actor_ctor_by_name[actor_name]
            knower_pairs.append(f"  (.{actor_ctor}, .{spec.lean_ctor})")
    if knower_pairs:
        knowers_block = "def initialKnowers : List (Actor × Secret) := [\n" + ",\n".join(knower_pairs) + "\n]"
    else:
        knowers_block = "def initialKnowers : List (Actor × Secret) := []"

    if vocab.factions:
        fm_lines = ["def factionMembers : Faction → List Actor"]
        for fac in vocab.factions:
            members = vocab.faction_members.get(fac.canonical, ())
            member_ctors = ", ".join(f".{actor_ctor_by_name[m]}" for m in members)
            fm_lines.append(f"  | .{fac.lean_ctor} => [{member_ctors}]")
        fm_block = "\n".join(fm_lines)
    else:
        fm_block = "def factionMembers : Faction → List Actor := fun f => nomatch f"

    return (
        "namespace Epistemic\n\n"
        f"{_render_inductive('Actor', actor_ctors)}\n\n"
        f"{_render_inductive('Faction', faction_ctors)}\n\n"
        f"{_render_inductive('Secret', secret_ctors)}\n\n"
        f"{allow_block}\n\n"
        f"{knowers_block}\n\n"
        f"{fm_block}\n\n"
        "inductive LifeState\n"
        "  | alive\n"
        "  | dead\n"
        "  deriving DecidableEq, Repr\n\n"
        "inductive Event\n"
        "  | died          (actor : Actor)\n"
        "  | discovered    (actor : Actor) (secret : Secret)\n"
        "  | revealed      (speaker listener : Actor) (secret : Secret)\n"
        "  | deceived      (speaker listener : Actor) (secret : Secret) (claim : String)\n"
        "  | speakWithDead (caster corpse : Actor) (secret : Secret)\n"
        "  deriving DecidableEq, Repr\n\n"
        "structure CitedEvent where\n"
        "  chapter : Nat\n"
        "  scene   : String\n"
        "  event   : Event\n"
        "  deriving DecidableEq, Repr\n\n"
        "end Epistemic\n"
    )


def write_vocab_and_schema(campaign_dir: Path, vocab: VocabManifest) -> tuple[Path, Path]:
    vocab_path = safe_campaign_path(campaign_dir, VOCAB_REL_PATH, allow_missing=True)
    schema_path = safe_campaign_path(campaign_dir, SCHEMA_LEAN_REL_PATH, allow_missing=True)
    atomic_write_text(vocab_path, json.dumps(vocab.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    atomic_write_text(schema_path, render_schema_lean(vocab))
    return vocab_path, schema_path
