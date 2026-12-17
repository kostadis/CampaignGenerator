"""resolve_refs.py — resolve a campaign's refs.yaml into concrete JSON paths.

A campaign's navigation-index scope lives in two files at the campaign root:

* ``refs.yaml`` — git-tracked, portable across machines. Names content as
  abstract references (canonical source codes, rpg-lib relative paths,
  homebrew-private relative paths).
* ``refs.local.yaml`` — git-ignored, per-machine. Names the *root* directories
  those abstract references resolve against on this machine.

This module reads both, applies the resolution rules, and returns a
deterministic list of absolute JSON paths plus the canonical source-code set.
The launcher (``launch_5etools_mcp.py``) consumes this output to build a
per-campaign symlink farm and start the 5etools MCP server with the right
``DATA_DIRS`` env var.

No HTTP dependencies — purely filesystem. The optional ``query_rpg_lib.py``
authoring helper talks to rpg-lib's HTTP API (``library_server``) to find
books at refs-authoring time, but the resolver itself never talks to rpg-lib
at all.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from campaignlib import wiring_path
from campaignlib.constants import config_path


REFS_FILENAME = "refs.yaml"
LOCAL_FILENAME = "refs.local.yaml"

# Default roots used when neither refs.local.yaml nor env vars set the path.
# These are EXTERNAL config (mneme-owned): the repo never hardcodes the
# 5etools/homebrew on-disk location, it reads them from the rendered wiring.
# ``wiring_path`` returns None when wiring.yaml is absent or lacks the key —
# callers must treat None as "unconfigured" and fail with a clear message.
# rpg_library has no default — the PDF corpus location genuinely varies.
_DEFAULT_ROOTS = {
    "fivetools_data": wiring_path("fivetools_data_root"),  # EXTERNAL — mneme-owned
    "homebrew_private": wiring_path("homebrew_private"),  # EXTERNAL — mneme-owned
}
_ROOT_ENV_VARS = {
    "fivetools_data": "FIVETOOLS_DATA_ROOT",
    "rpg_library": "RPG_LIBRARY_ROOT",
    "homebrew_private": "HOMEBREW_PRIVATE_ROOT",
}


def default_fivetools_data_root() -> Path | None:
    """The canonical 5etools data root to assume outside a campaign context.

    Precedence: ``FIVETOOLS_DATA_ROOT`` env var → mneme wiring
    (``fivetools_data_root`` in external wiring at
    ``~/.config/campaigngenerator/wiring.yaml``) → ``None``. Standalone
    tools that walk the canonical tree without a campaign's refs.local.yaml
    (``fivetools_ingest``, ``fivetools_catalog``) share this so "where is
    5etools installed" has one resolution path instead of a hardcoded copy
    per tool. Inside a campaign, ``resolve_roots`` is the real authority and
    adds refs.local.yaml on top of this same precedence.

    The 5etools root is EXTERNAL config (mneme-owned); this repo never
    hardcodes its on-disk location. Returns ``None`` when neither the env var
    nor rendered wiring provides it — callers that require the root must fail
    with a clear message (import-time callers keep the None so merely importing
    the module never raises).
    """
    env = os.environ.get(_ROOT_ENV_VARS["fivetools_data"])
    if env:
        return Path(env).expanduser().resolve()
    wired = _DEFAULT_ROOTS["fivetools_data"]
    return wired.resolve() if wired is not None else None


# ── Data classes ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ResolvedRoot:
    """One root directory + the source that determined its value."""

    name: str
    path: Path
    source: str  # "refs.local.yaml" | "env" | "default"


@dataclass(frozen=True)
class ResolvedRef:
    """One resolved entry from the refs: list."""

    kind: str  # "rpglib" | "homebrew_private" | "path"
    abstract: str  # what was in refs.yaml (relative path or abs path)
    json_path: Path  # absolute path to the resolved JSON file
    note: str | None = None
    book_id: int | None = None  # only for rpglib refs


@dataclass(frozen=True)
class ResolvedScope:
    """The full resolved scope for a campaign's MCP launch."""

    canonical_mode: str  # "all" | "whitelist"
    canonical_sources: list[str]  # source codes IN scope (post-exclude)
    canonical_excluded: list[str]  # source codes dropped (only when mode=all)
    refs: list[ResolvedRef]
    roots: dict[str, ResolvedRoot]
    refs_path: Path
    local_path: Path | None  # None if refs.local.yaml didn't exist
    # Module playbooks in scope: folder name -> <homebrew_private>/playbooks/<name>.
    playbooks: dict[str, Path] = field(default_factory=dict)
    campaign_dir: Path | None = None


# ── Loading ──────────────────────────────────────────────────────────────


def _load_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SystemExit(f"resolve_refs: {path}: {exc}")


def load_refs(campaign_dir: Path) -> tuple[dict, Path]:
    """Load and validate refs.yaml. Returns (raw_dict, resolved_path)."""
    # <campaign>/config/refs.yaml — the one declared location (Track 0 of
    # docs/config/grounding-isolation.md). Previously the campaign root;
    # ./migrate_config.sh moves it.
    refs_path = config_path(campaign_dir, REFS_FILENAME).resolve()
    if not refs_path.is_file():
        raise SystemExit(f"resolve_refs: {refs_path} not found")
    raw = _load_yaml(refs_path)
    if raw is None:
        raise SystemExit(f"resolve_refs: {refs_path} is empty")
    if not isinstance(raw, dict):
        raise SystemExit(
            f"resolve_refs: {refs_path}: top level must be a mapping"
        )
    return raw, refs_path


def load_local(campaign_dir: Path) -> tuple[dict, Path | None]:
    """Load refs.local.yaml if present. Returns (raw_dict, path_or_None)."""
    local_path = config_path(campaign_dir, LOCAL_FILENAME).resolve()
    if not local_path.is_file():
        return {}, None
    raw = _load_yaml(local_path)
    if raw is None:
        return {}, local_path
    if not isinstance(raw, dict):
        raise SystemExit(
            f"resolve_refs: {local_path}: top level must be a mapping"
        )
    return raw, local_path


# ── Root resolution ──────────────────────────────────────────────────────


def resolve_roots(local: dict, required: set[str]) -> dict[str, ResolvedRoot]:
    """Resolve named roots with precedence: refs.local.yaml > env > default.

    ``required`` is the set of root names actually needed by the refs being
    resolved. Roots not in ``required`` are skipped so a campaign that uses
    only canonical content doesn't need ``rpg_library`` set.
    """
    local_roots = local.get("roots") or {}
    if not isinstance(local_roots, dict):
        raise SystemExit("resolve_refs: refs.local.yaml 'roots:' must be a mapping")

    resolved: dict[str, ResolvedRoot] = {}
    missing: list[str] = []

    for name in required:
        # 1. refs.local.yaml
        if name in local_roots and local_roots[name]:
            p = Path(str(local_roots[name])).expanduser().resolve()
            resolved[name] = ResolvedRoot(name, p, "refs.local.yaml")
            continue
        # 2. env var
        env_var = _ROOT_ENV_VARS.get(name)
        if env_var and os.environ.get(env_var):
            p = Path(os.environ[env_var]).expanduser().resolve()
            resolved[name] = ResolvedRoot(name, p, f"env:{env_var}")
            continue
        # 3. default (mneme wiring — None when wiring.yaml is absent/unset)
        if _DEFAULT_ROOTS.get(name) is not None:
            resolved[name] = ResolvedRoot(name, _DEFAULT_ROOTS[name].resolve(), "default")
            continue
        missing.append(name)

    if missing:
        def _hint(n: str) -> str:
            env = _ROOT_ENV_VARS.get(n)
            base = f"set 'roots.{n}:' in refs.local.yaml"
            if env:
                base += f" or {env}"
            if n in _DEFAULT_ROOTS:
                base += " or render ~/.config/campaigngenerator/wiring.yaml (mneme-owned)"
            return base

        hint = ", ".join(_hint(n) for n in missing)
        raise SystemExit(
            f"resolve_refs: required root(s) not configured: {missing}. {hint}"
        )

    return resolved


# ── Canonical resolution ─────────────────────────────────────────────────


def _read_5etools_index(data_root: Path, rel: str) -> dict:
    """Read a 5etools index file (adventures.json, bestiary/index.json, …).

    Raises SystemExit if the file is missing or malformed, with a hint that
    the fivetools_data root may be misconfigured.
    """
    p = data_root / rel
    if not p.is_file():
        raise SystemExit(
            f"resolve_refs: expected 5etools index {p} not found. "
            f"Is roots.fivetools_data ({data_root}) pointing at a valid 5etools data tree?"
        )
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"resolve_refs: malformed JSON in {p}: {exc}")


def list_canonical_sources(data_root: Path) -> list[str]:
    """Enumerate every WotC source code present in the canonical tree.

    Pulls from adventures.json + books.json + bestiary/index.json +
    spells/index.json. Returns a sorted deduplicated list.
    """
    sources: set[str] = set()
    adv = _read_5etools_index(data_root, "adventures.json")
    for entry in adv.get("adventure", []):
        if "id" in entry:
            sources.add(entry["id"])
    bks = _read_5etools_index(data_root, "books.json")
    for entry in bks.get("book", []):
        if "id" in entry:
            sources.add(entry["id"])
    bestiary_index = _read_5etools_index(data_root, "bestiary/index.json")
    sources.update(bestiary_index.keys())
    spells_index = _read_5etools_index(data_root, "spells/index.json")
    sources.update(spells_index.keys())
    return sorted(sources)


def resolve_canonical(
    refs_doc: dict,
    data_root: Path | None,
) -> tuple[str, list[str], list[str]]:
    """Return (mode, sources_in_scope, sources_excluded).

    ``mode`` is "all" or "whitelist". ``sources_in_scope`` lists source codes
    that should contribute files to the MCP scope. ``sources_excluded`` is
    populated only in "all" mode and records which sources got dropped.
    """
    canonical = refs_doc.get("canonical", "all")
    excludes_raw = refs_doc.get("canonical_exclude") or []
    if not isinstance(excludes_raw, list):
        raise SystemExit(
            "resolve_refs: 'canonical_exclude:' must be a list of source codes"
        )
    excludes = {str(s) for s in excludes_raw}

    if canonical == "all" or canonical is None:
        if data_root is None:
            raise SystemExit(
                "resolve_refs: fivetools_data root is required when 'canonical: all'"
            )
        all_sources = list_canonical_sources(data_root)
        in_scope = [s for s in all_sources if s not in excludes]
        # Excluded items the user named but that don't exist in canonical — warn,
        # but don't fail. Catches typos like "DOG" when they meant "DoD".
        excluded_present = [s for s in all_sources if s in excludes]
        # The "missing excludes" case is informational only — caller decides
        # whether to surface it; we just return what we computed.
        return "all", in_scope, excluded_present

    if isinstance(canonical, list):
        if excludes:
            raise SystemExit(
                "resolve_refs: 'canonical_exclude:' only applies when 'canonical: all'. "
                "Remove the exclude list or switch canonical back to 'all'."
            )
        whitelist = [str(s) for s in canonical]
        if not whitelist:
            return "whitelist", [], []
        if data_root is None:
            raise SystemExit(
                "resolve_refs: fivetools_data root is required for canonical whitelist"
            )
        all_sources = set(list_canonical_sources(data_root))
        unknown = [s for s in whitelist if s not in all_sources]
        if unknown:
            raise SystemExit(
                f"resolve_refs: canonical whitelist contains unknown source code(s): {unknown}. "
                f"Run with --status to see the canonical source list."
            )
        return "whitelist", whitelist, []

    raise SystemExit(
        f"resolve_refs: 'canonical:' must be 'all' or a list of source codes, got {canonical!r}"
    )


def in_scope_source_codes(scope: ResolvedScope) -> set[str] | None:
    """Source codes the campaign's refs.yaml scope allows. None = unrestricted.

    Shared scope predicate: both the MCP launcher (symlink-farm filtering)
    and the retrieval catalog derive "what canonical content is in scope"
    from this one definition instead of re-deriving it. ``None`` means every
    canonical source is fair game — "all" mode with nothing excluded — so a
    caller's fast path can be "don't filter" instead of an always-true
    membership check.
    """
    if scope.canonical_mode == "all" and not scope.canonical_excluded:
        return None
    return set(scope.canonical_sources)


def in_scope_ref_paths(scope: ResolvedScope) -> tuple[Path, ...]:
    """Sorted, deduplicated absolute JSON paths for non-canonical ``refs:`` in scope."""
    return tuple(sorted({ref.json_path.resolve() for ref in scope.refs}))


def _stat_sig(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def scope_file_signature(
    campaign_dir: Path,
) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Return ``(refs_sig, local_sig)`` stat pairs for live-reload change detection."""
    campaign_dir = Path(campaign_dir).expanduser().resolve()
    refs_path = config_path(campaign_dir, REFS_FILENAME)
    local_path = config_path(campaign_dir, LOCAL_FILENAME)
    return (_stat_sig(refs_path), _stat_sig(local_path))


def resolve_campaign_scope(
    campaign_dir: Path,
    *,
    required: bool = False,
) -> ResolvedScope | None:
    """Resolve ``<campaign_dir>/config/refs.yaml`` with fail-loudly semantics.

    * When ``config/refs.yaml`` is absent: returns ``None`` if ``required=False``,
      or raises ``SystemExit`` if ``required=True``.
    * When ``config/refs.yaml`` is present: always resolves via :func:`resolve`;
      any syntax, schema, unknown-source, missing-root, or missing-ref error
      raises ``SystemExit`` rather than silently degrading to unrestricted scope.
    """
    campaign_dir = Path(campaign_dir).expanduser().resolve()
    refs_path = config_path(campaign_dir, REFS_FILENAME)
    if not refs_path.is_file():
        if required:
            raise SystemExit(f"resolve_refs: {refs_path.resolve()} not found")
        return None
    return resolve(campaign_dir)


# ── Ref resolution ───────────────────────────────────────────────────────


def _pdf_to_json_sidecar(pdf_path: Path) -> Path:
    """Mirror rpg-lib's algorithm at ``library_api/sidecar.py:26-40``.

    PDF ``foo.pdf`` → sidecar ``foo.json`` in the same directory.
    """
    return pdf_path.parent / f"{pdf_path.stem}.json"


def _rpglib_root_name(entry: dict) -> str:
    """Return the root name for an rpglib entry.

    If the entry has a ``library:`` key, the root name is
    ``rpg_library_<library>`` (e.g. ``rpg_library_drivethrurpg``).
    Without it, falls back to the plain ``rpg_library`` root.
    """
    library = entry.get("library")
    return f"rpg_library_{library}" if library else "rpg_library"


def _resolve_rpglib_entry(entry: dict, roots: dict[str, ResolvedRoot]) -> ResolvedRef:
    rel = str(entry["rpglib"])
    root_name = _rpglib_root_name(entry)
    rpg_root = roots[root_name].path
    pdf_path = (rpg_root / rel).resolve()
    json_path = _pdf_to_json_sidecar(pdf_path)
    if not json_path.is_file():
        raise SystemExit(
            f"resolve_refs: no JSON sidecar for {pdf_path}. "
            f"Expected {json_path}. "
            f"Has this PDF been converted via convert_book.py?"
        )
    return ResolvedRef(
        kind="rpglib",
        abstract=rel,
        json_path=json_path,
        note=entry.get("note"),
        book_id=entry.get("book_id"),
    )


def _resolve_homebrew_entry(
    entry: dict, roots: dict[str, ResolvedRoot]
) -> list[ResolvedRef]:
    rel = str(entry["homebrew_private"])
    root = roots["homebrew_private"].path
    target = (root / rel).resolve()
    if not target.exists():
        raise SystemExit(
            f"resolve_refs: homebrew_private path {target} does not exist "
            f"(from refs.yaml entry: homebrew_private: {rel!r})"
        )
    if target.is_file():
        return [
            ResolvedRef(
                kind="homebrew_private",
                abstract=rel,
                json_path=target,
                note=entry.get("note"),
            )
        ]
    # Directory: recursively include every *.json under it, skipping dotdirs.
    out: list[ResolvedRef] = []
    for jp in sorted(target.rglob("*.json")):
        if any(part.startswith(".") for part in jp.relative_to(target).parts):
            continue
        out.append(
            ResolvedRef(
                kind="homebrew_private",
                abstract=f"{rel}::{jp.relative_to(target)}",
                json_path=jp,
                note=entry.get("note"),
            )
        )
    if not out:
        raise SystemExit(
            f"resolve_refs: homebrew_private dir {target} contains no .json files"
        )
    return out


def _resolve_path_entry(entry: dict, campaign_dir: Path) -> ResolvedRef:
    raw = str(entry["path"])
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = (campaign_dir / p).resolve()
    if not p.is_file():
        raise SystemExit(
            f"resolve_refs: path entry {p} is not a file "
            f"(from refs.yaml entry: path: {raw!r})"
        )
    return ResolvedRef(
        kind="path",
        abstract=raw,
        json_path=p,
        note=entry.get("note"),
    )


def _required_roots(refs_list: list[dict], canonical: Any) -> set[str]:
    required: set[str] = set()
    # Explicit empty whitelist (`canonical: []`) needs no canonical 5etools tree.
    if not (isinstance(canonical, list) and len(canonical) == 0):
        required.add("fivetools_data")
    for entry in refs_list:
        if "rpglib" in entry:
            required.add(_rpglib_root_name(entry))
        elif "homebrew_private" in entry:
            required.add("homebrew_private")
    return required


PLAYBOOKS_SUBDIR = "playbooks"


def _validate_playbooks(raw: Any) -> list[str]:
    """``playbooks:`` is a list of module folder names under homebrew-private/playbooks/.

    Every campaign uses ``canonical: all``, so the source scope can't say which modules
    a campaign runs; the playbooks it may read are declared by name instead.
    """
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(n, str) and n.strip() for n in raw):
        raise SystemExit("resolve_refs: 'playbooks:' must be a list of module folder names")
    names = [n.strip() for n in raw]
    for n in names:
        if "/" in n or n.startswith("."):
            raise SystemExit(f"resolve_refs: playbooks entry {n!r} must be a plain folder name")
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise SystemExit(f"resolve_refs: playbooks listed twice: {dupes}")
    return names


def _resolve_playbooks(names: list[str], roots: dict[str, ResolvedRoot]) -> dict[str, Path]:
    if not names:
        return {}
    base = roots["homebrew_private"].path / PLAYBOOKS_SUBDIR
    out: dict[str, Path] = {}
    missing = []
    for n in names:
        d = base / n
        if d.is_dir():
            out[n] = d
        else:
            missing.append(n)
    if missing:
        raise SystemExit(
            f"resolve_refs: playbooks folder(s) not found under {base}: {missing}"
        )
    return out


def _validate_refs_list(refs_list: Any) -> list[dict]:
    if refs_list is None:
        return []
    if not isinstance(refs_list, list):
        raise SystemExit("resolve_refs: 'refs:' must be a list")
    for i, entry in enumerate(refs_list, start=1):
        if not isinstance(entry, dict):
            raise SystemExit(f"resolve_refs: refs[{i}] must be a mapping")
        keys = {"rpglib", "homebrew_private", "path"} & entry.keys()
        if len(keys) != 1:
            raise SystemExit(
                f"resolve_refs: refs[{i}] must have exactly one of "
                f"'rpglib:', 'homebrew_private:', or 'path:' "
                f"(found {sorted(keys) or 'none'})"
            )
        if "library" in entry and "rpglib" not in entry:
            raise SystemExit(
                f"resolve_refs: refs[{i}]: 'library:' is only valid on 'rpglib:' entries"
            )
        lib = entry.get("library")
        if lib is not None and (not isinstance(lib, str) or not lib.strip()):
            raise SystemExit(
                f"resolve_refs: refs[{i}]: 'library:' must be a non-empty string "
                f"(e.g. 'drivethrurpg' or 'kickstarter')"
            )
    return refs_list


# ── Collision detection ──────────────────────────────────────────────────


def _source_id_from_filename(json_path: Path) -> str | None:
    """Best-effort source-code extraction from a 5etools-style filename.

    ``bestiary-mm.json`` → ``MM`` (uppercased). ``adventure-oota.json`` →
    ``OotA``-ish. Returns None if the filename doesn't follow a known prefix.

    Used only for collision detection; the actual MCP loader reads sources
    from inside each JSON file.
    """
    stem = json_path.stem
    for prefix in ("bestiary-", "spells-", "adventure-", "book-", "fluff-bestiary-", "fluff-"):
        if stem.startswith(prefix):
            return stem[len(prefix):].upper()
    return None


def _detect_collisions(
    canonical_sources: list[str],
    refs: list[ResolvedRef],
) -> None:
    """Raise SystemExit if any ref overlaps a canonical source code or another ref."""
    canonical_set = {s.upper() for s in canonical_sources}
    seen: dict[str, ResolvedRef] = {}
    for r in refs:
        sid = _source_id_from_filename(r.json_path)
        if not sid:
            continue
        if sid in canonical_set:
            raise SystemExit(
                f"resolve_refs: ref {r.abstract!r} resolves to source code {sid!r} "
                f"which is already in the canonical scope. Either rename the homebrew "
                f"or exclude {sid!r} from canonical."
            )
        if sid in seen:
            raise SystemExit(
                f"resolve_refs: two refs both resolve to source code {sid!r}: "
                f"{seen[sid].abstract!r} and {r.abstract!r}. Rename one."
            )
        seen[sid] = r


# ── Top-level entry point ────────────────────────────────────────────────


def resolve(campaign_dir: Path) -> ResolvedScope:
    """Read refs.yaml + refs.local.yaml from ``campaign_dir`` and return a
    fully-resolved scope.

    Errors are raised as ``SystemExit`` with a single-line message naming
    the offending file/ref, so the launcher's surface is uniform.
    """
    campaign_dir = campaign_dir.resolve()
    refs_doc, refs_path = load_refs(campaign_dir)
    local_doc, local_path = load_local(campaign_dir)

    refs_list = _validate_refs_list(refs_doc.get("refs"))
    playbook_names = _validate_playbooks(refs_doc.get("playbooks"))

    # Determine which roots we actually need before resolving them.
    required = _required_roots(refs_list, refs_doc.get("canonical", "all"))
    if playbook_names:
        required.add("homebrew_private")
    roots = resolve_roots(local_doc, required)

    # Canonical first, then refs.
    fivetools_root = roots["fivetools_data"].path if "fivetools_data" in roots else None
    canonical_mode, canonical_sources, canonical_excluded = resolve_canonical(
        refs_doc, fivetools_root
    )

    resolved_refs: list[ResolvedRef] = []
    for entry in refs_list:
        if "rpglib" in entry:
            resolved_refs.append(_resolve_rpglib_entry(entry, roots))
        elif "homebrew_private" in entry:
            resolved_refs.extend(_resolve_homebrew_entry(entry, roots))
        elif "path" in entry:
            resolved_refs.append(_resolve_path_entry(entry, campaign_dir))

    _detect_collisions(canonical_sources, resolved_refs)
    playbooks = _resolve_playbooks(playbook_names, roots)

    return ResolvedScope(
        canonical_mode=canonical_mode,
        canonical_sources=canonical_sources,
        canonical_excluded=canonical_excluded,
        refs=resolved_refs,
        roots=roots,
        refs_path=refs_path,
        local_path=local_path,
        playbooks=playbooks,
        campaign_dir=campaign_dir,
    )
