"""
fivetools_catalog.py — name index over the canonical 5etools data tree.

Step 2 of the three-pile RLM plan. The retriever uses this to surface
"cheap" candidates: entities sitting on disk in 5etools JSON form, ready
for ``fivetools_ingest.py`` to consume. The catalog is purely an
awareness layer — it knows where things are, not what they say.

Shape::

    >>> cat = build_catalog(Path("~/src/5e-tools-kostadis/data").expanduser())
    >>> hits = search(cat, "drow priestess")
    >>> hits[0]
    Candidate(entity_type='monster', name='Drow Priestess of Lolth',
              source='MM', file_path='.../bestiary-mm.json',
              wrapper_key='monster', score=80, chapter_ordinal=None, page=129)

The catalog itself is small (a few MB of records for the full ~106 MB
data tree) but builds in ~10 s on a fresh read. ``load_or_build`` caches
to ``<data_root>/.fivetools_catalog.pkl`` and validates against the
deepest mtime under the data root, so subsequent loads are sub-100 ms.

This module does not call MemPalace, the Anthropic API, or rpg-library.
It walks the filesystem and emits dataclass records. The retriever
(``rpg_retriever.py``, Step 3) is what merges these candidates with
rpg-library candidates and constructs the ingest one-liner.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import pickle
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Sequence

# fivetools_ingest lives in the separate pipelines/content_ingest/ cluster —
# a cross-cluster absolute import, not an intra-package one.
from pipelines.content_ingest import fivetools_ingest
from . import resolve_refs

logger = logging.getLogger(__name__)


_CACHE_FILENAME = ".fivetools_catalog.pkl"
_CACHE_FILENAME_STEM, _CACHE_FILENAME_SUFFIX = _CACHE_FILENAME.rsplit(".", 1)
_CACHE_VERSION = 1
# 5etools root is EXTERNAL config (mneme-owned). Precedence:
# FIVETOOLS_DATA_ROOT → mneme wiring → None. See
# resolve_refs.default_fivetools_data_root. None here (no env, no wiring) keeps
# import safe; load_or_build raises a clear error if the root is still unset.
_DEFAULT_DATA_ROOT = resolve_refs.default_fivetools_data_root()


# ── Records ────────────────────────────────────────────────────────────────


@dataclass
class Candidate:
    """One cheap-candidate record. Carries enough data for the retriever
    (Step 3) to construct a ``fivetools_ingest.py --filter ...`` one-liner.

    Fields:
        entity_type   — the wrapper key (``monster``, ``spell``, ...) or
                        ``"chapter"`` / ``"section"`` for adventure prose.
        name          — entity name as it appears in JSON.
        source        — 5etools source code (``MM``, ``OotA``, ...).
        file_path     — absolute path to the JSON file containing the entity.
        wrapper_key   — the catalog wrapper key, or ``"data"`` for adventure.
        score         — search-time only; 0 in stored catalog records.
        chapter_ordinal — for adventure chapters/sections: zero-based
                          index of the chapter under ``data[]``. ``None``
                          for catalog entities.
        page          — page number when present in the source JSON.
    """
    entity_type: str
    name: str
    source: str
    file_path: str
    wrapper_key: str
    score: int = 0
    chapter_ordinal: int | None = None
    page: int | None = None


@dataclass
class CatalogIndex:
    """In-memory index. Pickled to disk via ``load_or_build``."""
    entities: list[Candidate] = field(default_factory=list)
    data_root: str = ""
    deepest_mtime: float = 0.0
    built_at: float = 0.0
    version: int = _CACHE_VERSION
    # Records the scope this cache was built under — None means unrestricted
    # (every entity on disk). Not load-bearing for correctness once the cache
    # path itself is scope-keyed (see cache_path); kept for debugging/status
    # output. Must stay last-with-a-default so old pickled payloads (built
    # before this field existed) unpickle fine, defaulting to None.
    in_scope: frozenset[str] | None = None
    # Resolved absolute paths of declared non-canonical refs: JSONs included in
    # this index. Last-with-default so older pickles unpickle cleanly.
    extra_files: tuple[str, ...] = ()


# ── Build ──────────────────────────────────────────────────────────────────


def _normalize_extra_files(extra_files: Sequence[Path] | None) -> tuple[Path, ...]:
    if not extra_files:
        return ()
    return tuple(sorted({Path(p).expanduser().resolve() for p in extra_files}))


def _fallback_source_name(json_path: Path, raw: dict) -> str:
    return (
        _adventure_source_code(raw)
        or resolve_refs._source_id_from_filename(json_path)
        or json_path.stem
    )


def _with_fallback_source(
    candidates: Iterator[Candidate], fallback: str
) -> Iterator[Candidate]:
    for c in candidates:
        if c.source:
            yield c
        else:
            yield Candidate(
                entity_type=c.entity_type,
                name=c.name,
                source=fallback,
                file_path=c.file_path,
                wrapper_key=c.wrapper_key,
                score=c.score,
                chapter_ordinal=c.chapter_ordinal,
                page=c.page,
            )


def build_catalog(
    data_root: Path | None,
    *,
    on_warning=None,
    in_scope: set[str] | None = None,
    extra_files: Sequence[Path] | None = None,
) -> CatalogIndex:
    """Walk ``data_root`` (and any declared ``extra_files``) and emit a CatalogIndex.

    Catalog files (``bestiary-*.json``, ``spells-*.json``, ``items*.json``,
    ``class/*.json``, ``races.json``, ``backgrounds.json``, ``feats.json``,
    ``actions.json``, ``variantrules.json``, …) are walked via
    :func:`fivetools_ingest.iter_catalog_entities`.

    Adventure / book files (``adventure/*.json``, ``book/*.json``) are
    walked top-down: each top-level ``section`` becomes a ``chapter``
    record with ``chapter_ordinal`` set; each named child one level deep
    becomes a ``section`` record (so place names like ``Velkynvelve``
    inside ``Prisoners of the Drow`` are findable).

    ``in_scope`` — when not ``None``, only canonical entities whose ``.source``
    case-insensitively matches one of the given source codes are kept
    (same convention as ``rpg_retriever._filter_candidates_by_source``).
    An empty set ``set()`` skips canonical entities completely. ``None`` means
    unrestricted (every entity on disk) — the historical, still-default
    behavior.

    ``extra_files`` — optional declared non-canonical 5etools JSON files
    (e.g. ``resolve_refs.in_scope_ref_paths(scope)``). Indexed unconditionally
    alongside in-scope canonical sources without filtering by ``in_scope``.
    """
    on_warn = on_warning or (lambda m: logger.warning("catalog: %s", m))
    extra = _normalize_extra_files(extra_files)
    resolved_root: Path | None = None
    if data_root is not None:
        resolved_root = Path(data_root).expanduser().resolve()
        if not resolved_root.is_dir():
            raise FileNotFoundError(f"data root {resolved_root} does not exist")
    elif not extra:
        raise FileNotFoundError("data root is None and no extra_files provided")

    scope_lower = {s.lower() for s in in_scope} if in_scope is not None else None
    walk_canonical = scope_lower is None or len(scope_lower) > 0

    entities: list[Candidate] = []
    deepest_mtime = 0.0
    started = time.time()
    file_count = 0

    if resolved_root is not None and walk_canonical:
        for json_path in _iter_json_files(resolved_root):
            try:
                mtime = json_path.stat().st_mtime
                if mtime > deepest_mtime:
                    deepest_mtime = mtime
                raw = json.loads(json_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                on_warn(f"skip {json_path}: {exc}")
                continue
            file_count += 1
            kind = fivetools_ingest.detect_doc_kind(raw)
            if kind == "catalog":
                entities.extend(_filter_in_scope(_index_catalog_file(json_path, raw), scope_lower))
            elif kind == "adventure":
                entities.extend(_filter_in_scope(_index_adventure_file(json_path, raw), scope_lower))
            # 'unknown' is silently skipped — gendata-*, index files, etc.

    for json_path in extra:
        try:
            mtime = json_path.stat().st_mtime
            if mtime > deepest_mtime:
                deepest_mtime = mtime
            raw = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            on_warn(f"skip extra ref {json_path}: {exc}")
            continue
        file_count += 1
        fallback_src = _fallback_source_name(json_path, raw)
        kind = fivetools_ingest.detect_doc_kind(raw)
        if kind == "catalog":
            entities.extend(_with_fallback_source(_index_catalog_file(json_path, raw), fallback_src))
        elif kind == "adventure":
            entities.extend(_with_fallback_source(_index_adventure_file(json_path, raw), fallback_src))

    elapsed = time.time() - started
    logger.info(
        "catalog: %d entities from %d files in %s (%.2fs)",
        len(entities), file_count, resolved_root or "(extra_files)", elapsed,
    )
    return CatalogIndex(
        entities=entities,
        data_root=str(resolved_root) if resolved_root is not None else "",
        deepest_mtime=deepest_mtime,
        built_at=time.time(),
        in_scope=frozenset(in_scope) if in_scope is not None else None,
        extra_files=tuple(str(p) for p in extra),
    )


def _filter_in_scope(
    candidates: Iterator[Candidate], scope_lower: set[str] | None
) -> Iterator[Candidate]:
    """Yield only candidates whose lowercased ``.source`` is in ``scope_lower``.

    ``scope_lower is None`` means unrestricted — every candidate passes
    through untouched. When restricted, a candidate with an empty-string
    ``.source`` (unset/unparseable — see ``_index_catalog_file`` and
    ``_adventure_source_code``) is by definition not in any whitelist and
    is dropped. That's intentional, not an oversight: an entity we can't
    attribute to a source can't be proven in-scope.
    """
    if scope_lower is None:
        yield from candidates
        return
    for c in candidates:
        if c.source.lower() in scope_lower:
            yield c


def _iter_json_files(root: Path) -> Iterator[Path]:
    for p in root.rglob("*.json"):
        # Skip hidden + tooling artefacts.
        if p.name.startswith("."):
            continue
        # ``index.json`` is a per-shard-dir manifest, not entity data.
        if p.name == "index.json":
            continue
        # Shard meta / loader manifests.
        if p.name.startswith("foundry-"):
            continue
        if "node_modules" in p.parts:
            continue
        yield p


def _index_catalog_file(json_path: Path, raw: dict) -> Iterator[Candidate]:
    for prop, entity in fivetools_ingest.iter_catalog_entities(raw):
        name = entity.get("name")
        if not isinstance(name, str) or not name:
            continue
        source = entity.get("source")
        if not isinstance(source, str):
            source = ""
        page = entity.get("page") if isinstance(entity.get("page"), int) else None
        yield Candidate(
            entity_type=prop,
            name=name,
            source=source,
            file_path=str(json_path),
            wrapper_key=prop,
            page=page,
        )


def _index_adventure_file(json_path: Path, raw: dict) -> Iterator[Candidate]:
    src = _adventure_source_code(raw)
    chapter_ordinal = 0
    # Re-use the existing top-level walker (covers homebrew + official shapes).
    for top in fivetools_ingest._iter_top_level_entries(raw):
        if not isinstance(top, dict):
            continue
        name = top.get("name")
        if not isinstance(name, str) or not name:
            chapter_ordinal += 1
            continue
        # Top-level: a chapter (or named section).
        is_chapter = top.get("type") == "section"
        yield Candidate(
            entity_type="chapter" if is_chapter else "section",
            name=name,
            source=src,
            file_path=str(json_path),
            wrapper_key="data",
            chapter_ordinal=chapter_ordinal,
        )
        # One level deep — named sub-rooms (e.g. "Velkynvelve").
        for child in (top.get("entries") or []):
            if not isinstance(child, dict):
                continue
            cname = child.get("name")
            if isinstance(cname, str) and cname:
                yield Candidate(
                    entity_type="section",
                    name=cname,
                    source=src,
                    file_path=str(json_path),
                    wrapper_key="data",
                    chapter_ordinal=chapter_ordinal,
                )
        chapter_ordinal += 1


def _adventure_source_code(raw: dict) -> str:
    return fivetools_ingest.adventure_source_code(raw)


# ── Search ─────────────────────────────────────────────────────────────────


_TOKEN_RE = re.compile(r"\w+")

# Type-quality offsets applied as a tie-breaker on top of the name score.
# Primary catalog entities (the things a GM usually means when searching)
# outrank their *Fluff companions and ambient adventure prose at the same
# match strength.
_TYPE_QUALITY_BONUS = 2
_TYPE_QUALITY_PENALTY = -2


def search(catalog: CatalogIndex, query: str, *, limit: int = 20) -> list[Candidate]:
    """Rank-ordered case-insensitive search over the catalog.

    Scoring (highest wins):
      100 — exact name match
       80 — name starts with query
       60 — query is a substring of the name
       20-50 — token overlap between query and name (10 per shared token)

    A small type-quality offset is applied as a tie-breaker: primary
    entities (monster / spell / item / class / …) get +2, ``*Fluff``
    gets -2. This ensures e.g. the canonical "Fireball" spell outranks
    "FireballFluff" or an adventure chapter accidentally named "Fireball"
    at the same match strength.

    Final tie-breaks are alphabetical on name then file_path so results
    are deterministic across runs.
    """
    if not isinstance(query, str):
        return []
    q = query.lower().strip()
    if not q:
        return []
    q_tokens = set(_TOKEN_RE.findall(q))

    out: list[Candidate] = []
    for c in catalog.entities:
        score = _score(c.name, q, q_tokens)
        if score <= 0:
            continue
        score += _type_quality(c.entity_type)
        out.append(Candidate(
            entity_type=c.entity_type,
            name=c.name,
            source=c.source,
            file_path=c.file_path,
            wrapper_key=c.wrapper_key,
            score=score,
            chapter_ordinal=c.chapter_ordinal,
            page=c.page,
        ))
    out.sort(key=lambda c: (-c.score, c.name.lower(), c.file_path))
    return out[:limit]


def _score(name: str, q: str, q_tokens: set[str]) -> int:
    if not name:
        return 0
    name_lower = name.lower()
    if name_lower == q:
        return 100
    if name_lower.startswith(q):
        return 80
    if q in name_lower:
        return 60
    name_tokens = set(_TOKEN_RE.findall(name_lower))
    overlap = len(q_tokens & name_tokens)
    if overlap == 0:
        return 0
    return 20 + 10 * overlap


def _type_quality(entity_type: str) -> int:
    if entity_type.endswith("Fluff"):
        return _TYPE_QUALITY_PENALTY
    if entity_type in ("chapter", "section"):
        return 0
    return _TYPE_QUALITY_BONUS


# ── Cache ──────────────────────────────────────────────────────────────────


def cache_path(
    data_root: Path,
    in_scope: set[str] | None = None,
    extra_files: Sequence[Path] | None = None,
) -> Path:
    """Cache file for ``data_root`` under the given scope and ``extra_files``.

    ``in_scope=None`` and no ``extra_files`` (the default) returns exactly
    ``<data_root>/.fivetools_catalog.pkl`` — byte-identical to every
    existing on-disk cache and every unscoped caller.

    When ``in_scope`` is set without ``extra_files``, the digest formula stays
    identical to PR #325 (sorted lowercased source codes). When ``extra_files``
    are also present, their resolved paths are folded into the digest so
    distinct campaigns never collide.
    """
    root = Path(data_root).expanduser().resolve()
    extra = _normalize_extra_files(extra_files)
    if in_scope is None and not extra:
        return root / _CACHE_FILENAME
    if not extra:
        payload = ",".join(sorted(s.lower() for s in in_scope)).encode("utf-8")
    else:
        canon_part = "*" if in_scope is None else ",".join(sorted(s.lower() for s in in_scope))
        extra_part = "\n".join(str(p) for p in extra)
        payload = f"{canon_part}\n{extra_part}".encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()[:12]
    return root / f"{_CACHE_FILENAME_STEM}.{digest}.{_CACHE_FILENAME_SUFFIX}"


def load_or_build(
    data_root: Path | None,
    *,
    force_rebuild: bool = False,
    in_scope: set[str] | None = None,
    extra_files: Sequence[Path] | None = None,
) -> CatalogIndex:
    """Load a cached catalog if fresh, otherwise rebuild and write the cache.

    Cache freshness check: deepest mtime over walked canonical JSON files
    (when canonical sources are included) and all ``extra_files`` against
    ``CatalogIndex.deepest_mtime``. Any newer or missing file → rebuild.
    """
    extra = _normalize_extra_files(extra_files)
    walk_canonical = in_scope is None or len(in_scope) > 0
    if data_root is None:
        if extra and not walk_canonical:
            return build_catalog(None, in_scope=in_scope, extra_files=extra)
        raise SystemExit(
            "fivetools_catalog: 5etools data root not configured. Pass it "
            "explicitly, or set FIVETOOLS_DATA_ROOT / render ~/.config/campaigngenerator/wiring.yaml "
            "(fivetools_data_root — mneme-owned external config)."
        )
    data_root = Path(data_root).expanduser().resolve()
    cache = cache_path(data_root, in_scope, extra)
    expected_extra = tuple(str(p) for p in extra)

    if not force_rebuild and cache.is_file():
        payload = _try_load_cache(cache)
        if payload is not None and tuple(getattr(payload, "extra_files", ())) == expected_extra:
            current = _deepest_mtime(data_root, extra, walk_canonical=walk_canonical)
            if current is not None and current <= payload.deepest_mtime + 0.001:
                logger.info("catalog: cache hit (%d entities)", len(payload.entities))
                return payload
            logger.info("catalog: cache stale (mtime drift); rebuilding")

    catalog = build_catalog(data_root, in_scope=in_scope, extra_files=extra)
    try:
        cache.write_bytes(pickle.dumps(catalog))
    except OSError as exc:
        logger.warning("catalog cache write failed: %s", exc)
    return catalog


def _try_load_cache(cache: Path) -> CatalogIndex | None:
    try:
        payload = pickle.loads(cache.read_bytes())
    except (OSError, pickle.UnpicklingError, EOFError, ValueError, AttributeError) as exc:
        logger.warning("catalog cache load failed: %s; rebuilding", exc)
        return None
    if not isinstance(payload, CatalogIndex):
        return None
    if payload.version != _CACHE_VERSION:
        logger.info("catalog: cache version mismatch (%s); rebuilding", payload.version)
        return None
    return payload


def _deepest_mtime(
    root: Path | None,
    extra_files: Sequence[Path] = (),
    *,
    walk_canonical: bool = True,
) -> float | None:
    deepest = 0.0
    if root is not None and walk_canonical:
        for p in _iter_json_files(root):
            try:
                m = p.stat().st_mtime
                if m > deepest:
                    deepest = m
            except OSError:
                pass
    for p in extra_files:
        try:
            m = p.stat().st_mtime
        except OSError:
            return None
        if m > deepest:
            deepest = m
    return deepest


# ── Stats ──────────────────────────────────────────────────────────────────


def count_by_type(catalog: CatalogIndex) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in catalog.entities:
        out[c.entity_type] = out.get(c.entity_type, 0) + 1
    return out


# ── CLI ────────────────────────────────────────────────────────────────────


def _parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Build/query the 5etools catalog.")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    build_p = sub.add_parser("build", help="Build the catalog and cache it.")
    build_p.add_argument(
        "data_root", type=Path, nargs="?", default=None,
        help=f"5etools data tree (default {_DEFAULT_DATA_ROOT}).",
    )
    build_p.add_argument(
        "--campaign-dir", type=Path, default=None,
        help="Campaign workspace directory; scope the catalog by its config/refs.yaml.",
    )
    build_p.add_argument(
        "--full-library", action="store_true",
        help="Bypass config/refs.yaml campaign scope and build over the entire canonical 5etools corpus.",
    )
    build_p.add_argument(
        "--force", action="store_true",
        help="Force rebuild even if the cache is fresh.",
    )

    search_p = sub.add_parser("search", help="Search the catalog.")
    search_p.add_argument("query", type=str)
    search_p.add_argument(
        "--data-root", type=Path, default=None,
        help=f"5etools data tree (default {_DEFAULT_DATA_ROOT}).",
    )
    search_p.add_argument(
        "--campaign-dir", type=Path, default=None,
        help="Campaign workspace directory; scope the search by its config/refs.yaml.",
    )
    search_p.add_argument(
        "--full-library", action="store_true",
        help="Bypass config/refs.yaml campaign scope and search the entire canonical 5etools corpus.",
    )
    search_p.add_argument("--limit", type=int, default=20)

    return p.parse_args(argv)


def _resolve_cli_scope_and_root(
    explicit_root: Path | None,
    campaign_dir: Path | None,
    full_library: bool,
) -> tuple[Path | None, set[str] | None, tuple[Path, ...] | None]:
    in_scope: set[str] | None = None
    extra_files: tuple[Path, ...] | None = None
    data_root = explicit_root

    if campaign_dir is not None and not full_library:
        scope = resolve_refs.resolve_campaign_scope(campaign_dir, required=True)
        assert scope is not None
        in_scope = resolve_refs.in_scope_source_codes(scope)
        extra_files = resolve_refs.in_scope_ref_paths(scope) or None
        if data_root is None and "fivetools_data" in scope.roots:
            data_root = scope.roots["fivetools_data"].path
    elif campaign_dir is not None and data_root is None:
        try:
            local_doc, _ = resolve_refs.load_local(campaign_dir)
            raw_root = (local_doc.get("roots") or {}).get("fivetools_data")
            if raw_root:
                data_root = Path(str(raw_root)).expanduser().resolve()
        except SystemExit:
            pass

    if data_root is None and (in_scope is None or len(in_scope) > 0):
        data_root = resolve_refs.default_fivetools_data_root()
    return data_root, in_scope, extra_files


def main(argv=None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    if args.cmd == "build":
        data_root, in_scope, extra_files = _resolve_cli_scope_and_root(
            args.data_root, args.campaign_dir, args.full_library
        )
        cat = load_or_build(
            data_root,
            force_rebuild=args.force,
            in_scope=in_scope,
            extra_files=extra_files,
        )
        cache_str = (
            str(cache_path(data_root, in_scope, extra_files))
            if data_root is not None
            else None
        )
        print(json.dumps({
            "data_root": cat.data_root,
            "entities": len(cat.entities),
            "by_type": count_by_type(cat),
            "cache": cache_str,
            "in_scope": sorted(in_scope) if in_scope is not None else None,
            "extra_files": list(cat.extra_files),
        }, indent=2))
        return 0
    if args.cmd == "search":
        data_root, in_scope, extra_files = _resolve_cli_scope_and_root(
            args.data_root, args.campaign_dir, args.full_library
        )
        cat = load_or_build(data_root, in_scope=in_scope, extra_files=extra_files)
        hits = search(cat, args.query, limit=args.limit)
        for h in hits:
            payload: dict = {
                "score": h.score,
                "type": h.entity_type,
                "name": h.name,
                "source": h.source,
                "file": h.file_path,
                "wrapper_key": h.wrapper_key,
            }
            if h.chapter_ordinal is not None:
                payload["chapter_ordinal"] = h.chapter_ordinal
            if h.page is not None:
                payload["page"] = h.page
            print(json.dumps(payload))
        return 0
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
