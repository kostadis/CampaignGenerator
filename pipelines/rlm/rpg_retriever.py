"""
rpg_retriever.py — Step 3 orchestrator: tiered RPG retrieval over three piles.

Returns a single ranked-then-tiered hit list with discriminated records:

    * ``kind="drawer"``      — already-ingested MemPalace prose / table /
                                inset. Sorted by MemPalace AAAK score.
    * ``kind="statblock"``   — already-ingested MemPalace bestiary entry.
    * ``kind="candidate"``   — source the GM *could* ingest. Discriminated
                                further by ``cost``:
        * ``cost="cheap"``    — 5etools-canonical JSON on disk; surfaced
                                via :mod:`fivetools_catalog`. Carries a
                                ``ingest_command`` argv that runs the
                                ``fivetools_ingest`` console script.
        * ``cost="expensive"`` — rpg-library PDF needing pdf-translators
                                conversion. Carries a ``convert_command``
                                + ``ingest_command`` argv pair.

Tiering (no score normalization across sources):

    1. drawer / statblock                 (MemPalace native order)
    2. candidate (cost: cheap)            (fivetools_catalog score)
    3. candidate (cost: expensive)        (rpg-library /search or /nlq order)

Per-tier truncation via ``k_cheap`` and ``k_expensive``.

Three call modes (per Step 3 design D5):

    * Mode A (search):  ``retrieve(query="drow priestess")`` → ranked tiers.
    * Mode B (scoped):  ``retrieve(query="drow", source="MM")`` → cheap
      pool only (filtered to the named 5etools source); or
      ``retrieve(query="undead", book_id=42)`` → expensive pool only.
    * Mode C (pin):     ``retrieve(file_path=".../bestiary-mm.json",
      filter="name=Drow Priestess of Lolth")`` → one cheap candidate;
      or ``retrieve(book_id=42)`` → one expensive candidate.

rpg-library access is **HTTP-only** (per design D6) — `library_server`
must be running, or expensive-tier candidates are soft-skipped with a
logged warning. The 5etools-canonical catalog is local; cheap-tier
candidates do not depend on any server.
"""

from __future__ import annotations

import argparse
import json
import logging
import shlex
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

from concurrent.futures import ThreadPoolExecutor
from .mempalace_client import MempalaceClient
from .suggest_conversion import build_suggestion

if TYPE_CHECKING:  # annotation-only — the runtime import stays lazy (see retrieve_scoped)
    from . import resolve_refs

logger = logging.getLogger(__name__)


from campaignlib import wiring_get  # noqa: E402  (rpg-lib URL is EXTERNAL — mneme-owned)
_DEFAULT_RPGLIB_URL = wiring_get("rpg_library_url")
_DEFAULT_HTTP_TIMEOUT = 5.0


# ── rpg-library HTTP client ──────────────────────────────────────────────


def _http_get_json(
    url: str, *, timeout: float = _DEFAULT_HTTP_TIMEOUT
) -> Any | None:
    """GET ``url`` and return parsed JSON. None on connection / parse error."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        logger.warning("rpg-library GET %s failed: %s", url, e)
        return None
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.warning("rpg-library GET %s returned non-JSON: %s", url, e)
        return None


def _http_post_json(
    url: str, payload: dict, *, timeout: float = _DEFAULT_HTTP_TIMEOUT
) -> Any | None:
    """POST JSON to ``url`` and return parsed JSON response."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        logger.warning("rpg-library POST %s failed: %s", url, e)
        return None
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.warning("rpg-library POST %s returned non-JSON: %s", url, e)
        return None


def search_rpglib(
    query: str,
    *,
    base_url: str | None = _DEFAULT_RPGLIB_URL,
    limit: int = 20,
    game_system: str | None = None,
    product_type: str | None = None,
    book_id: int | None = None,
) -> list[dict]:
    """Search rpg-library for candidate books via its HTTP API.

    Soft-fails to ``[]`` with a logged warning when the server is
    unreachable, or when ``base_url`` is unset (rpg_library_url not
    configured) — drawers and cheap candidates still flow.

    When ``book_id`` is set, fetches ``/book/{id}`` directly and returns
    a one-element list (or empty if not found). Otherwise uses
    ``POST /nlq`` for free-text queries; falls back to
    ``GET /search?q=...`` when ``query`` is empty (used by Mode B
    scoped-search calls that pass only ``game_system`` or
    ``product_type``).
    """
    if not base_url:
        logger.warning("rpg-library base_url not configured — expensive tier skipped")
        return []
    base_url = base_url.rstrip("/")

    # Mode C pin by book_id: single fetch.
    if book_id is not None:
        detail = _http_get_json(f"{base_url}/api/library/book/{book_id}")
        if isinstance(detail, dict) and detail.get("id") is not None:
            return [detail]
        return []

    if query:
        result = _http_post_json(
            f"{base_url}/api/library/nlq", {"query": query}
        )
        books = result.get("results", []) if isinstance(result, dict) else []
    else:
        params: dict[str, str] = {"per_page": str(int(limit))}
        if game_system:
            params["game_system"] = game_system
        if product_type:
            params["product_type"] = product_type
        qs = urllib.parse.urlencode(params)
        result = _http_get_json(f"{base_url}/api/library/search?{qs}")
        books = result.get("results", []) if isinstance(result, dict) else []

    if not isinstance(books, list):
        return []

    # Apply post-filter for game_system / product_type when NLQ didn't.
    filtered: list[dict] = []
    for b in books:
        if not isinstance(b, dict):
            continue
        if game_system and b.get("game_system") != game_system:
            continue
        if product_type and b.get("product_type") != product_type:
            continue
        filtered.append(b)

    return [b for b in filtered[:limit] if b.get("filepath")]


# ── 5etools-canonical search (local, no network) ─────────────────────────


def _filter_candidates_by_source(
    candidates: list, source: str | None
) -> list:
    if not source:
        return candidates
    src = source.strip().lower()
    return [c for c in candidates if c.source.lower() == src]


def search_fivetools_catalog(
    query: str,
    *,
    catalog,
    limit: int = 20,
    source: str | None = None,
) -> list:
    """Run a name-token search against the 5etools-canonical catalog.

    Returns a list of :class:`fivetools_catalog.Candidate`. Empty when
    the catalog is None or the query is empty *and* no scoping arg is
    set.
    """
    if catalog is None:
        return []
    if not query and not source:
        return []
    from . import fivetools_catalog as fc

    if not query and source:
        # Source-only scope — return everything from that source up to
        # `limit`. Helps Mode B (rpg_search source="MM") with no query.
        out = [
            r for r in catalog.records
            if r.source.lower() == source.strip().lower()
        ]
        out = out[: limit * 2]
    else:
        out = fc.search(catalog, query, limit=limit * 2)
    return _filter_candidates_by_source(out, source)[:limit]


# ── Result shaping ───────────────────────────────────────────────────────


@dataclass
class RetrievalResult:
    query: str
    hits: list[dict] = field(default_factory=list)
    path: dict = field(default_factory=dict)
    total_before_filter: int = 0
    rpglib_candidates_seen: int = 0
    fivetools_candidates_seen: int = 0
    candidates_cheap_emitted: int = 0
    candidates_expensive_emitted: int = 0
    drawer_hits: int = 0
    statblock_hits: int = 0
    fallback: bool = False
    fallback_reason: str | None = None
    expensive_fallback_reason: str | None = None
    # Library passage tier (spec 044). None = tier not attempted (output is
    # then identical to the pre-feature output).
    library_status: str | None = None
    library_reason: str | None = None
    library_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out = {
            "query": self.query,
            "hits": self.hits,
            "path": self.path,
            "total_before_filter": self.total_before_filter,
            "rpglib_candidates_seen": self.rpglib_candidates_seen,
            "fivetools_candidates_seen": self.fivetools_candidates_seen,
            "candidates_cheap_emitted": self.candidates_cheap_emitted,
            "candidates_expensive_emitted": self.candidates_expensive_emitted,
            "drawer_hits": self.drawer_hits,
            "statblock_hits": self.statblock_hits,
            "fallback": self.fallback,
        }
        if self.fallback_reason:
            out["fallback_reason"] = self.fallback_reason
        if self.expensive_fallback_reason:
            out["expensive_fallback_reason"] = self.expensive_fallback_reason
        if self.library_status is not None:
            out["library_status"] = self.library_status
            if self.library_reason:
                out["library_reason"] = self.library_reason
            if self.library_warnings:
                out["library_warnings"] = self.library_warnings
        return out


def _classify_drawer_hit(hit: dict) -> str:
    wing = hit.get("wing", "")
    if wing == "wing_bestiary":
        return "statblock"
    return "drawer"


def _shape_drawer_hit(hit: dict, *, book: dict | None) -> dict:
    """Convert a MemPalace hit into the retriever's external hit dict."""
    kind = _classify_drawer_hit(hit)
    entry_type = None
    for candidate in ("entry_type", "matched_via"):
        if hit.get(candidate):
            entry_type = hit[candidate]
            break

    shaped: dict[str, Any] = {
        "kind": kind,
        "source": f"{hit.get('wing', '?')}/{hit.get('room', '?')}",
        "wing": hit.get("wing"),
        "room": hit.get("room"),
        "drawer_id": hit.get("drawer_id"),
        "drawer_text": hit.get("text"),
        "similarity": hit.get("similarity"),
        "distance": hit.get("distance"),
        "entry_type": entry_type,
        "page": hit.get("page"),
        "source_file": hit.get("source_file"),
    }
    if book:
        shaped["book_id"] = book.get("id")
        shaped["title"] = (
            book.get("pdf_title")
            or book.get("display_title")
            or book.get("filename")
        )
        shaped["publisher"] = book.get("publisher")
        shaped["game_system"] = book.get("game_system")
        shaped["product_type"] = book.get("product_type")
        shaped["tags"] = list(book.get("tags") or [])
    return shaped


def _shape_cheap_candidate(
    cand,
    *,
    palace: str | None,
    ingest_script: str = "fivetools_ingest",
) -> dict:
    """Convert a fivetools_catalog.Candidate into an external hit dict.

    ``ingest_script`` defaults to the ``fivetools_ingest`` console-script
    entry point (``[project.scripts]`` in pyproject.toml), not a
    ``<python> fivetools_ingest.py`` invocation — fivetools_ingest.py moved
    to pipelines/content_ingest/ in the source-tree restructure and is no
    longer a same-directory sibling script.
    """
    if cand.entity_type in ("chapter", "section"):
        # Adventure prose — filter by chapter ordinal.
        ordinal = cand.chapter_ordinal if cand.chapter_ordinal is not None else 0
        filter_arg = f"chapter={ordinal}"
    else:
        # Catalog entity — filter by name (and source for disambiguation).
        filter_arg = f"name={cand.name}"
        if cand.source:
            filter_arg += f",source={cand.source}"

    argv = [ingest_script, cand.file_path, "--filter", filter_arg]
    if palace:
        argv += ["--palace", palace]

    return {
        "kind": "candidate",
        "cost": "cheap",
        "score": int(cand.score),
        "entity_type": cand.entity_type,
        "name": cand.name,
        "source": cand.source,
        "file_path": cand.file_path,
        "wrapper_key": cand.wrapper_key,
        "chapter_ordinal": cand.chapter_ordinal,
        "page": cand.page,
        "palace": palace,
        "ingest_command": argv,
        "command": shlex.join(argv),
    }


def _shape_expensive_candidate(book: dict, *, palace: str | None) -> dict:
    """Convert an rpg-library book row into an expensive candidate hit."""
    suggestion = build_suggestion(book, palace=palace)
    payload = suggestion.to_dict()
    payload["kind"] = "candidate"
    payload["cost"] = "expensive"
    # rpg-library has no relevance score; constant 0 keeps tier-2 sorting
    # by source-native order (the input list ordering from /nlq or /search).
    payload["score"] = 0
    payload["command"] = shlex.join(suggestion.convert_command)
    return payload


# ── Reconciliation (pure function) ───────────────────────────────────────


_PASSAGE_PREVIEW_CHARS = 600


def _shape_passage(r: dict) -> dict:
    text = r.get("text") or ""
    return {
        "kind": "passage",
        "book_id": r.get("book_id"),
        "title": r.get("title"),
        "publisher": r.get("publisher"),
        "section_path": r.get("section_path") or [],
        "page": r.get("page"),
        "score": r.get("score"),
        "preview": text[:_PASSAGE_PREVIEW_CHARS] + ("…" if len(text) > _PASSAGE_PREVIEW_CHARS else ""),
        "library_file": r.get("file"),
    }


def _fetch_library(query: str, k_library: int) -> dict:
    """Passage-tier fetch. Module-level seam (tests stub it)."""
    return _fetch_library_impl(query, k_library)


def _fetch_library_impl(query: str, k_library: int) -> dict:
    """Search the DMsGuild library; never raises.

    Returns ``{"status", "reason", "results"}`` with optional warnings; status is one of ok,
    not_configured, not_built, embedder_mismatch, unavailable.
    """
    try:
        from pipelines.library import LibraryError
        from pipelines.library.config import load_library_config
        from pipelines.library.search import search_library
        from .mempalace_client import LibraryPalaceClient

        try:
            config = load_library_config()
            client = LibraryPalaceClient(config.palace, config.env)
            out = search_library(config, query, limit=k_library, client=client)
        except LibraryError as exc:
            status = exc.code if exc.code in ("not_configured", "not_built", "embedder_mismatch") else "unavailable"
            return {"status": status, "reason": str(exc), "results": []}
        payload = {"status": "ok", "reason": None, "results": out.results}
        if out.warnings:
            payload["warnings"] = out.warnings
        return payload
    except Exception as exc:  # noqa: BLE001
        logger.warning("library search failed: %s", exc)
        return {"status": "unavailable", "reason": str(exc), "results": []}


def reconcile(
    query: str,
    *,
    rpglib_books: Iterable[dict],
    fivetools_candidates: Iterable = (),
    mempalace_result: dict,
    include_expensive: bool = True,
    include_cheap: bool = True,
    k_cheap: int = 10,
    k_expensive: int = 10,
    palace: str | None = None,
    expensive_fallback_reason: str | None = None,
    library_result: dict | None = None,
    k_library: int = 10,
) -> RetrievalResult:
    """Merge MemPalace hits + library passages + cheap + expensive candidates
    into the tiered retrieval result. Pure function — no I/O.

    Tier order: drawer/statblock, passage, cheap, expensive. ``library_result``
    is ``{"status", "reason", "results"}`` (``None`` = tier not attempted).
    """
    rpglib_index = {
        int(b["id"]): b
        for b in rpglib_books
        if isinstance(b, dict) and b.get("id") is not None
    }
    drawer_hits = mempalace_result.get("results") or mempalace_result.get("primary") or []

    fivetools_list = list(fivetools_candidates)
    result = RetrievalResult(
        query=query,
        path=mempalace_result.get("path") or {},
        total_before_filter=int(mempalace_result.get("total_before_filter", 0) or 0),
        rpglib_candidates_seen=len(rpglib_index),
        fivetools_candidates_seen=len(fivetools_list),
        fallback=bool(mempalace_result.get("fallback")),
        fallback_reason=mempalace_result.get("fallback_reason"),
        expensive_fallback_reason=expensive_fallback_reason,
    )

    # ── Tier 1: drawers / statblocks ─────────────────────────────────────
    covered_book_ids: set[int] = set()
    for raw in drawer_hits:
        book_id = _coerce_int(raw.get("book_id"))
        if book_id is None:
            md = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else None
            if md:
                book_id = _coerce_int(md.get("book_id"))
        book = rpglib_index.get(book_id) if book_id is not None else None
        shaped = _shape_drawer_hit(raw, book=book)
        if shaped["kind"] == "statblock":
            result.statblock_hits += 1
        else:
            result.drawer_hits += 1
        result.hits.append(shaped)
        if book_id is not None:
            covered_book_ids.add(book_id)

    # ── Tier 2: library passages (spec 044) ──────────────────────────────
    if library_result is not None:
        result.library_status = library_result.get("status")
        result.library_reason = library_result.get("reason")
        result.library_warnings = library_result.get("warnings") or []
        for r in (library_result.get("results") or [])[:k_library]:
            result.hits.append(_shape_passage(r))
            bid = _coerce_int(r.get("book_id"))
            if bid is not None:
                covered_book_ids.add(bid)

    # ── Tier 3: cheap candidates (5etools-canonical) ─────────────────────
    if include_cheap:
        for cand in fivetools_list[:k_cheap]:
            result.hits.append(_shape_cheap_candidate(cand, palace=palace))
            result.candidates_cheap_emitted += 1

    # ── Tier 4: expensive candidates (rpg-library PDFs) ──────────────────
    if include_expensive and k_expensive > 0:
        emitted = 0
        for bid, book in rpglib_index.items():
            if bid in covered_book_ids:
                continue
            if not book.get("filepath"):
                continue
            result.hits.append(_shape_expensive_candidate(book, palace=palace))
            result.candidates_expensive_emitted += 1
            emitted += 1
            if emitted >= k_expensive:
                break

    return result


def _coerce_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        try:
            return int(value)
        except ValueError:
            return None
    return None


# ── Top-level orchestrator ───────────────────────────────────────────────


def _resolve_active_palace(palace: str | None) -> str | None:
    """Return the campaign palace name to use in cheap/expensive
    one-liners. Defaults to the explicit arg; otherwise None (the caller
    can paste-and-edit before running).
    """
    if palace:
        return palace
    return None


def _load_catalog_silently(
    data_root: Path | None,
    in_scope: set[str] | None = None,
    extra_files: tuple[Path, ...] | None = None,
):
    """Best-effort load the 5etools catalog. Returns None on any failure
    so cheap-tier candidates degrade gracefully.

    ``in_scope`` and ``extra_files`` thread straight through to
    ``fivetools_catalog.load_or_build`` — both ``None`` (the default) preserve
    the unrestricted, cache-path-unchanged behavior every existing caller
    already gets.
    """
    if data_root is None and not extra_files:
        logger.warning("no fivetools_data_root configured — cheap candidates disabled")
        return None
    try:
        from . import fivetools_catalog as fc
    except ImportError:
        logger.warning("fivetools_catalog import failed — cheap candidates disabled")
        return None
    try:
        if extra_files:
            return fc.load_or_build(data_root, in_scope=in_scope, extra_files=extra_files)
        return fc.load_or_build(data_root, in_scope=in_scope)
    except Exception as exc:  # noqa: BLE001
        logger.warning("fivetools_catalog load failed: %s — cheap candidates disabled", exc)
        return None


def retrieve_scoped(
    query: str = "",
    *,
    scope: "resolve_refs.ResolvedScope | None" = None,
    palace: str | None = None,
    rpg_library_url: str | None = _DEFAULT_RPGLIB_URL,
    fivetools_data_root: Path | None = None,
    fivetools_catalog=None,
    limit: int = 10,
    k_cheap: int = 10,
    k_expensive: int = 10,
    include_cheap: bool = True,
    include_expensive: bool = True,
    game_system: str | None = None,
    product_type: str | None = None,
    source: str | None = None,
    book_id: int | None = None,
    file_path: str | None = None,
    pin_filter: str | None = None,
    mp_client: MempalaceClient | None = None,
    max_depth: int = 2,
    include_library: bool = True,
    k_library: int = 10,
    scope_status: str | None = None,
) -> dict:
    """Run one tiered retrieval, scope-aware. Returns the result as a dict.

    Modes (per Step 3 design D5):
        * Mode A — pass ``query``. Searches all sources.
        * Mode B — pass ``query`` plus one of ``source`` / ``book_id``
          to scope the candidate pool.
        * Mode C — leave ``query`` empty; pass ``file_path`` (with
          optional ``pin_filter``) for a cheap pin, or ``book_id`` for
          an expensive pin.

    ``scope`` — a campaign's resolved ``refs.yaml`` scope
    (``resolve_refs.ResolvedScope``), or ``None`` for unrestricted (the
    default, and what the plain :func:`retrieve` wrapper always passes).
    When set, it is narrowed via ``resolve_refs.in_scope_source_codes`` to
    the set of canonical 5etools source codes the campaign whitelists, and
    that set restricts which entities the underlying 5etools catalog
    exposes (a Step 2 ``fivetools_catalog.build_catalog``/``load_or_build``
    filter, with its own scope-keyed cache file). ``scope=None`` and a
    whitelist-free ``"all"``-mode scope both resolve to ``in_scope=None``
    — unrestricted — so an unrestricted campaign shares the plain unscoped
    cache and pays no extra rebuild cost. ``scope`` is independent of the
    pre-existing ``source`` param: ``source`` post-filters *search results*
    down to one 5etools source code; ``scope`` restricts the underlying
    *catalog* to the campaign's whitelist before any search runs. Both can
    be set at once. Mode C's cheap pin (``file_path`` with no ``query``)
    returns before any catalog load, so ``scope`` has no effect on it.
    """
    effective_scope_status = (
        scope_status if scope_status is not None else ("scoped" if scope is not None else None)
    )
    if scope is not None:
        from . import resolve_refs as rr
        in_scope = rr.in_scope_source_codes(scope)
        extra_files = rr.in_scope_ref_paths(scope) or None
    else:
        in_scope = None
        extra_files = None

    active_palace = _resolve_active_palace(palace)
    expensive_fallback_reason = (
        "rpg-library unavailable: rpg_library_url not configured"
        if include_expensive and not rpg_library_url
        else None
    )

    # ── Mode C cheap pin: synthesize one cheap candidate, skip search ────
    if not query and file_path:
        pin_out = _retrieve_cheap_pin(
            file_path=file_path,
            pin_filter=pin_filter,
            palace=active_palace,
        )
        if effective_scope_status is not None:
            pin_out["scope_status"] = effective_scope_status
        return pin_out

    # ── Mode C expensive pin: single-book lookup ─────────────────────────
    # (handled by search_rpglib's book_id branch)

    # ── Validate: must have at least one driver ──────────────────────────
    if not query and book_id is None and source is None:
        raise ValueError(
            "rpg_retriever.retrieve: provide `query`, or one of "
            "`book_id` / `source` / `file_path` for a pin/scoped call"
        )

    # ── Closures for concurrent execution ────────────────────────────────
    def run_rpglib() -> list[dict]:
        if include_expensive:
            return search_rpglib(
                query,
                base_url=rpg_library_url,
                limit=max(limit * 2, 10),
                game_system=game_system,
                product_type=product_type,
                book_id=book_id,
            )
        return []

    def run_fivetools() -> list:
        if include_cheap and book_id is None:
            try:
                cat = fivetools_catalog or _load_catalog_silently(
                    fivetools_data_root, in_scope=in_scope, extra_files=extra_files
                )
                return search_fivetools_catalog(
                    query, catalog=cat, limit=max(k_cheap * 2, 10), source=source
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("5etools catalog search failed: %s", exc)
                return []
        return []

    def run_library() -> dict | None:
        if include_library and query:
            return _fetch_library(query, k_library)
        return None

    def run_mempalace() -> dict:
        client = mp_client
        owns = client is None
        res: dict = {"results": [], "primary": [], "path": {}, "fallback": False}
        if owns:
            try:
                client = MempalaceClient(palace=active_palace)
                client.start()
            except Exception as exc:  # noqa: BLE001
                logger.warning("MemPalace start failed: %s — drawer tier empty", exc)
                return {"results": [], "primary": [], "path": {}, "fallback": True,
                        "fallback_reason": f"mempalace unavailable: {exc}"}
        if client is not None:
            try:
                res = client.search_hierarchical(
                    query, limit=limit, max_depth=max_depth
                ) if query else {"results": [], "primary": [], "path": {}, "fallback": False}
            except Exception as exc:  # noqa: BLE001
                logger.warning("MemPalace search failed: %s", exc)
                res = {"results": [], "primary": [], "path": {}, "fallback": True,
                       "fallback_reason": f"mempalace search error: {exc}"}
            finally:
                if owns:
                    try:
                        client.close()
                    except Exception:
                        pass
        return res

    # ── Run queries concurrently ──────────────────────────────────────────
    with ThreadPoolExecutor(max_workers=4) as executor:
        future_rpglib = executor.submit(run_rpglib)
        future_fivetools = executor.submit(run_fivetools)
        future_mempalace = executor.submit(run_mempalace)
        future_library = executor.submit(run_library)

        rpglib_books = future_rpglib.result()
        cheap_candidates = future_fivetools.result()
        mempalace_result = future_mempalace.result()
        library_result = future_library.result()

    reconciled = reconcile(
        query,
        rpglib_books=rpglib_books,
        fivetools_candidates=cheap_candidates,
        mempalace_result=mempalace_result,
        include_expensive=include_expensive,
        include_cheap=include_cheap,
        k_cheap=k_cheap,
        k_expensive=k_expensive,
        palace=active_palace,
        expensive_fallback_reason=expensive_fallback_reason,
        library_result=library_result,
        k_library=k_library,
    )
    out = reconciled.to_dict()
    if effective_scope_status is not None:
        out["scope_status"] = effective_scope_status
    return out


def retrieve(
    query: str = "",
    *,
    palace: str | None = None,
    rpg_library_url: str | None = _DEFAULT_RPGLIB_URL,
    fivetools_data_root: Path | None = None,
    fivetools_catalog=None,
    limit: int = 10,
    k_cheap: int = 10,
    k_expensive: int = 10,
    include_cheap: bool = True,
    include_expensive: bool = True,
    game_system: str | None = None,
    product_type: str | None = None,
    source: str | None = None,
    book_id: int | None = None,
    file_path: str | None = None,
    pin_filter: str | None = None,
    mp_client: MempalaceClient | None = None,
    max_depth: int = 2,
    include_library: bool = True,
    k_library: int = 10,
    scope_status: str | None = None,
) -> dict:
    """Run one tiered retrieval. Returns the result as a dict.

    Unscoped convenience wrapper around :func:`retrieve_scoped` (called with
    ``scope=None``, i.e. unrestricted) — see that function for the full
    mode documentation (Mode A/B/C) and for campaign-scoped retrieval via
    a resolved ``refs.yaml`` scope.
    """
    return retrieve_scoped(
        query,
        scope=None,
        palace=palace,
        rpg_library_url=rpg_library_url,
        fivetools_data_root=fivetools_data_root,
        fivetools_catalog=fivetools_catalog,
        limit=limit,
        k_cheap=k_cheap,
        k_expensive=k_expensive,
        include_cheap=include_cheap,
        include_expensive=include_expensive,
        game_system=game_system,
        product_type=product_type,
        source=source,
        book_id=book_id,
        file_path=file_path,
        pin_filter=pin_filter,
        mp_client=mp_client,
        max_depth=max_depth,
        include_library=include_library,
        k_library=k_library,
    )


def _retrieve_cheap_pin(
    *,
    file_path: str,
    pin_filter: str | None,
    palace: str | None,
) -> dict:
    """Mode C cheap pin — synthesize a single cheap-candidate hit
    pointing at ``file_path`` with the GM-supplied filter, no search.

    The ingest command uses the ``fivetools_ingest`` console-script name
    (no ``<python> fivetools_ingest.py`` prefix — see ``_shape_cheap_candidate``).
    """
    fp = str(Path(file_path).expanduser())
    name_guess = Path(fp).stem
    argv = ["fivetools_ingest", fp]
    if pin_filter:
        argv += ["--filter", pin_filter]
    if palace:
        argv += ["--palace", palace]

    candidate = {
        "kind": "candidate",
        "cost": "cheap",
        "score": 100,  # pin → treat as exact
        "entity_type": "pin",
        "name": pin_filter or name_guess,
        "source": "",
        "file_path": fp,
        "wrapper_key": "",
        "chapter_ordinal": None,
        "page": None,
        "palace": palace,
        "ingest_command": argv,
        "command": shlex.join(argv),
    }
    return {
        "query": "",
        "hits": [candidate],
        "path": {},
        "total_before_filter": 1,
        "rpglib_candidates_seen": 0,
        "fivetools_candidates_seen": 1,
        "candidates_cheap_emitted": 1,
        "candidates_expensive_emitted": 0,
        "drawer_hits": 0,
        "statblock_hits": 0,
        "fallback": False,
    }


# ── CLI ──────────────────────────────────────────────────────────────────


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[1] if __doc__ else None,
    )
    parser.add_argument("query", nargs="?", default="", help="Free-text query (Mode A/B).")
    parser.add_argument(
        "--campaign-dir",
        type=Path,
        default=None,
        help="Campaign workspace directory (default: $CAMPAIGN_DIR or CWD).",
    )
    parser.add_argument(
        "--full-library",
        action="store_true",
        help="Bypass config/refs.yaml campaign scope and search the entire canonical 5etools corpus.",
    )
    parser.add_argument("--palace", default=None)
    parser.add_argument("--rpg-library-url", default=_DEFAULT_RPGLIB_URL)
    parser.add_argument("--fivetools-data-root", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--k-cheap", type=int, default=10)
    parser.add_argument("--k-expensive", type=int, default=10)
    parser.add_argument(
        "--no-cheap", dest="include_cheap", action="store_false", default=True,
    )
    parser.add_argument(
        "--no-expensive", dest="include_expensive", action="store_false", default=True,
    )
    parser.add_argument("--game-system", default=None)
    parser.add_argument("--product-type", default=None)
    parser.add_argument("--source", default=None,
                        help="Scope cheap pool to a 5etools source code (MM, OotA, ...).")
    parser.add_argument("--book-id", type=int, default=None,
                        help="Scope expensive pool to one rpg-library book id.")
    parser.add_argument("--file-path", default=None,
                        help="Mode C cheap pin: pin to a specific 5etools JSON file.")
    parser.add_argument("--filter", dest="pin_filter", default=None,
                        help="Mode C cheap pin: filter spec for fivetools_ingest.")
    parser.add_argument(
        "--no-library", dest="include_library", action="store_false", default=True,
        help="Suppress the library passage tier.",
    )
    parser.add_argument("--k-library", type=int, default=10)
    parser.add_argument("--max-depth", type=int, default=2, choices=[0, 1, 2])
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def _resolve_campaign_dir(arg: Path | None) -> Path:
    import os

    if arg is not None:
        return arg.expanduser().resolve()
    env = os.environ.get("CAMPAIGN_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return Path.cwd().resolve()


def _resolve_cli_defaults(
    args: argparse.Namespace,
    *,
    scope: "resolve_refs.ResolvedScope | None" = None,
    campaign_dir: Path | None = None,
) -> argparse.Namespace:
    """Backfill CLI args from config.yaml + refs.local.yaml + env vars where unset.

    ``fivetools_data_root`` precedence:
      1. explicit ``--fivetools-data-root`` CLI flag
      2. ``scope.roots["fivetools_data"].path`` (already enforces refs.local.yaml > env > wiring)
      3. ``refs.local.yaml`` ``roots.fivetools_data`` when ``--full-library`` bypassed scope
      4. ``FIVETOOLS_DATA_ROOT`` env var / external wiring
    """
    import os
    from campaignlib import find_default_config, load_config

    # Optional: a missing config is fine, a misplaced one raises (outside the try).
    config_path = find_default_config(optional=True)
    try:
        config, _ = load_config(config_path) if config_path else ({}, None)
    except Exception:  # noqa: BLE001
        config = {}

    if args.fivetools_data_root is None:
        if scope is not None and "fivetools_data" in scope.roots:
            args.fivetools_data_root = scope.roots["fivetools_data"].path
        else:
            local_root: Path | None = None
            if campaign_dir is not None:
                try:
                    from . import resolve_refs as rr

                    local_doc, _ = rr.load_local(campaign_dir)
                    raw_root = (local_doc.get("roots") or {}).get("fivetools_data")
                    if raw_root:
                        local_root = Path(str(raw_root)).expanduser().resolve()
                except SystemExit:
                    local_root = None
            if local_root is not None:
                args.fivetools_data_root = local_root
            else:
                env = os.environ.get("FIVETOOLS_DATA_ROOT")
                cfg = wiring_get("fivetools_data_root")
                if env:
                    args.fivetools_data_root = Path(env).expanduser()
                elif isinstance(cfg, str) and cfg:
                    args.fivetools_data_root = Path(cfg).expanduser()

    if args.rpg_library_url == _DEFAULT_RPGLIB_URL:
        env = os.environ.get("RPG_LIBRARY_URL")
        cfg = wiring_get("rpg_library_url")
        if env:
            args.rpg_library_url = env
        elif isinstance(cfg, str) and cfg:
            args.rpg_library_url = cfg

    return args


def main(argv: list[str] | None = None) -> int:
    from . import resolve_refs as rr

    args = _parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    campaign_dir = _resolve_campaign_dir(args.campaign_dir)
    if args.full_library:
        scope = None
        scope_status = "full_library"
    else:
        scope = rr.resolve_campaign_scope(campaign_dir, required=False)
        scope_status = "scoped" if scope is not None else "undeclared"
    args = _resolve_cli_defaults(args, scope=scope, campaign_dir=campaign_dir)
    out = retrieve_scoped(
        args.query,
        scope=scope,
        scope_status=scope_status,
        palace=args.palace,
        rpg_library_url=args.rpg_library_url,
        fivetools_data_root=args.fivetools_data_root,
        limit=args.limit,
        k_cheap=args.k_cheap,
        k_expensive=args.k_expensive,
        include_cheap=args.include_cheap,
        include_expensive=args.include_expensive,
        game_system=args.game_system,
        product_type=args.product_type,
        source=args.source,
        book_id=args.book_id,
        file_path=args.file_path,
        pin_filter=args.pin_filter,
        max_depth=args.max_depth,
        include_library=args.include_library,
        k_library=args.k_library,
    )
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
