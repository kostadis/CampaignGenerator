"""Tests for ``rpg_retriever.py`` (Step 3 contract).

Step 3 reshapes the retriever:
  * `search_rpglib` is HTTP-only (was direct SQLite). Tested against an
    in-process stdlib HTTPServer fixture.
  * `reconcile` is a pure function — tested with in-memory fixtures and
    asserts the new tiered (`drawer`/`statblock`/`candidate(cost: ...)`)
    output shape.
  * `retrieve` is the top-level orchestrator — tested end-to-end with a
    `FakeMempalaceClient`, the HTTP fixture, and a synthetic
    fivetools_catalog stand-in.
"""

import json
import threading
import unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import pipelines.rlm.rpg_retriever as rpgr
from pipelines.rlm import resolve_refs
from pipelines.rlm.mempalace_client import FakeMempalaceClient


# ── HTTP fixture for rpg-library API ─────────────────────────────────────


class _CannedRpgLibraryHandler(BaseHTTPRequestHandler):
    """In-process rpg-library API stand-in. Reads canned responses from
    ``self.server.responses`` keyed by (method, path-or-prefix).
    """

    def log_message(self, *_args, **_kwargs):
        return

    def _respond(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        responses = self.server.responses
        if self.path.startswith("/api/library/book/"):
            book_id = int(self.path.rsplit("/", 1)[-1])
            book = responses.get("books", {}).get(book_id)
            if not book:
                self._respond({"detail": "not found"}, 404)
                return
            self._respond(book)
            return
        if self.path.startswith("/api/library/search"):
            self._respond({"results": responses.get("search", []), "total": 0,
                           "page": 1, "per_page": 50, "total_pages": 0})
            return
        self._respond({"detail": "unhandled"}, 404)

    def do_POST(self):  # noqa: N802
        responses = self.server.responses
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        if self.path == "/api/library/nlq":
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                payload = {}
            results = responses.get("nlq", [])
            self._respond({
                "query_parsed": {"keywords": payload.get("query", "")},
                "results": results,
                "total": len(results),
            })
            return
        self._respond({"detail": "unhandled"}, 404)


@pytest.fixture
def rpglib_http(monkeypatch):
    """Spin up a local HTTPServer on an ephemeral port. Yields
    ``(base_url, responses_dict)``; mutate the dict in-test to control
    the canned payloads.
    """
    server = HTTPServer(("127.0.0.1", 0), _CannedRpgLibraryHandler)
    server.responses = {
        "nlq": [],
        "search": [],
        "books": {},
    }
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield base_url, server.responses
    finally:
        server.shutdown()
        thread.join(timeout=2)


# ── search_rpglib ────────────────────────────────────────────────────────


def test_search_rpglib_uses_nlq_for_free_text(rpglib_http):
    base_url, responses = rpglib_http
    responses["nlq"] = [
        {"id": 1, "filepath": "/m/A.pdf", "pdf_title": "Adventure A",
         "publisher": "WotC", "game_system": "D&D 5e", "product_type": "adventure",
         "tags": ["horror"], "page_count": 100},
    ]
    out = rpgr.search_rpglib("horror adventure", base_url=base_url)
    assert len(out) == 1
    assert out[0]["pdf_title"] == "Adventure A"


def test_search_rpglib_filters_game_system(rpglib_http):
    base_url, responses = rpglib_http
    responses["nlq"] = [
        {"id": 1, "filepath": "/m/A.pdf", "pdf_title": "A", "game_system": "D&D 5e",
         "product_type": "adventure", "tags": [], "page_count": 80},
        {"id": 2, "filepath": "/m/B.pdf", "pdf_title": "B", "game_system": "Pathfinder 2e",
         "product_type": "adventure", "tags": [], "page_count": 80},
    ]
    out = rpgr.search_rpglib("any", base_url=base_url, game_system="D&D 5e")
    assert {b["pdf_title"] for b in out} == {"A"}


def test_search_rpglib_book_id_pin(rpglib_http):
    base_url, responses = rpglib_http
    responses["books"][42] = {
        "id": 42, "filepath": "/x/y.pdf", "pdf_title": "Pinned",
        "publisher": "WotC", "game_system": "D&D 5e", "product_type": "adventure",
        "tags": [], "page_count": 200,
    }
    out = rpgr.search_rpglib("", base_url=base_url, book_id=42)
    assert len(out) == 1
    assert out[0]["id"] == 42


def test_search_rpglib_unreachable_server_soft_fails():
    out = rpgr.search_rpglib("anything", base_url="http://127.0.0.1:1")  # nothing listening
    assert out == []


def test_search_rpglib_none_base_url_soft_fails():
    # Unwired rpg_library_url (mneme wiring absent) must soft-fail like an
    # unreachable server, not crash on base_url.rstrip().
    out = rpgr.search_rpglib("anything", base_url=None)
    assert out == []


def test_search_rpglib_empty_query_uses_search_endpoint(rpglib_http):
    base_url, responses = rpglib_http
    responses["search"] = [
        {"id": 1, "filepath": "/m/A.pdf", "pdf_title": "A",
         "game_system": "D&D 5e", "product_type": "adventure",
         "tags": [], "page_count": 80},
    ]
    out = rpgr.search_rpglib("", base_url=base_url, game_system="D&D 5e")
    assert len(out) == 1


# ── reconcile ────────────────────────────────────────────────────────────


def _fake_mp_result(
    hits: list[dict] | None = None,
    *,
    fallback: bool = False,
    path: dict | None = None,
) -> dict:
    return {
        "query": "x",
        "max_depth": 2,
        "path": path or {"wings": [], "rooms": []},
        "results": hits or [],
        "total_before_filter": len(hits or []),
        "fallback": fallback,
    }


class TestReconcile:
    def test_drawer_hit_joined_with_book_metadata(self):
        mp = _fake_mp_result([
            {"drawer_id": "d1", "wing": "wing_rpglib", "room": "room_obojima",
             "text": "An encounter with a kappa.", "similarity": 0.82,
             "book_id": 2, "page": 45},
        ])
        books = [
            {"id": 2, "pdf_title": "Obojima", "publisher": "Atlas",
             "game_system": "D&D 5e", "product_type": "adventure",
             "filepath": "/mnt/g/Obojima.pdf", "tags": ["asian"],
             "page_count": 260},
        ]
        got = rpgr.reconcile("kappa", rpglib_books=books, mempalace_result=mp,
                             k_expensive=0)
        assert got.drawer_hits == 1
        assert got.statblock_hits == 0
        shaped = got.hits[0]
        assert shaped["kind"] == "drawer"
        assert shaped["book_id"] == 2
        assert shaped["title"] == "Obojima"
        assert shaped["game_system"] == "D&D 5e"

    def test_bestiary_hit_becomes_statblock(self):
        mp = _fake_mp_result([
            {"drawer_id": "sb1", "wing": "wing_bestiary", "text": "# Kappa",
             "book_id": 2},
        ])
        got = rpgr.reconcile(
            "kappa", rpglib_books=[
                {"id": 2, "pdf_title": "Obojima", "filepath": "/o.pdf",
                 "tags": [], "page_count": 100}
            ],
            mempalace_result=mp, k_expensive=0,
        )
        assert got.statblock_hits == 1
        assert got.hits[0]["kind"] == "statblock"

    def test_uncovered_book_becomes_expensive_candidate(self):
        mp = _fake_mp_result([])
        books = [
            {"id": 7, "pdf_title": "Some Adventure", "filepath": "/m/u.pdf",
             "filename": "u.pdf", "publisher": "Indie", "game_system": "D&D 5e",
             "product_type": "adventure", "page_count": 80, "tags": ["urban"]},
        ]
        got = rpgr.reconcile("urban", rpglib_books=books, mempalace_result=mp)
        assert got.candidates_expensive_emitted == 1
        hit = got.hits[0]
        assert hit["kind"] == "candidate"
        assert hit["cost"] == "expensive"
        assert hit["book_id"] == 7
        assert hit["convert_command"][1].endswith("pdf_to_5etools_v2.py")
        # Console-script name, not a `<python> fivetools_ingest.py` invocation.
        assert hit["ingest_command"][0] == "fivetools_ingest"

    def test_drawer_suppresses_expensive_for_same_book(self):
        mp = _fake_mp_result([
            {"drawer_id": "d1", "wing": "wing_rpglib", "text": "prose", "book_id": 2},
        ])
        books = [
            {"id": 2, "pdf_title": "A", "filepath": "/o.pdf", "filename": "o.pdf",
             "page_count": 100, "tags": []},
            {"id": 3, "pdf_title": "B", "filepath": "/b.pdf", "filename": "b.pdf",
             "page_count": 200, "tags": []},
        ]
        got = rpgr.reconcile("q", rpglib_books=books, mempalace_result=mp)
        kinds = [(h["kind"], h.get("cost")) for h in got.hits]
        assert kinds[0] == ("drawer", None)
        # Only book 3 (no drawer) becomes an expensive candidate.
        cand_book_ids = [h.get("book_id") for h in got.hits
                         if h["kind"] == "candidate"]
        assert cand_book_ids == [3]

    def test_k_expensive_caps_emission(self):
        mp = _fake_mp_result([])
        books = [
            {"id": i, "pdf_title": f"B{i}", "filepath": f"/b{i}.pdf",
             "filename": f"b{i}.pdf", "page_count": 50, "tags": []}
            for i in range(1, 11)
        ]
        got = rpgr.reconcile("q", rpglib_books=books, mempalace_result=mp,
                             k_expensive=3)
        assert got.candidates_expensive_emitted == 3

    def test_include_expensive_false_suppresses_all(self):
        mp = _fake_mp_result([])
        books = [{"id": 1, "pdf_title": "X", "filepath": "/p.pdf",
                  "filename": "p.pdf", "page_count": 10, "tags": []}]
        got = rpgr.reconcile("q", rpglib_books=books, mempalace_result=mp,
                             include_expensive=False)
        assert got.candidates_expensive_emitted == 0
        assert got.hits == []

    def test_cheap_candidates_emitted_in_order(self):
        from pipelines.rlm.fivetools_catalog import Candidate as FC
        cheap = [
            FC(entity_type="monster", name="Drow Priestess of Lolth",
               source="MM", file_path="/d/bestiary-mm.json",
               wrapper_key="monster", score=82, page=129),
            FC(entity_type="chapter", name="Velkynvelve", source="OotA",
               file_path="/d/adventure-oota.json", wrapper_key="data",
               score=100, chapter_ordinal=0),
        ]
        mp = _fake_mp_result([])
        got = rpgr.reconcile(
            "drow", rpglib_books=[], fivetools_candidates=cheap,
            mempalace_result=mp, palace="abyss",
        )
        assert got.candidates_cheap_emitted == 2
        first, second = got.hits[:2]
        assert first["kind"] == "candidate" and first["cost"] == "cheap"
        # Catalog order is preserved (the catalog itself sorts by score).
        assert first["name"] == "Drow Priestess of Lolth"
        assert "--filter" in first["ingest_command"]
        assert "name=Drow Priestess of Lolth,source=MM" in first["ingest_command"]
        assert "--palace" in first["ingest_command"]
        assert first["ingest_command"][-1] == "abyss"
        # Adventure cheap candidate uses chapter filter.
        assert second["entity_type"] == "chapter"
        assert "chapter=0" in second["ingest_command"]

    def test_include_cheap_false_suppresses_cheap_tier(self):
        from pipelines.rlm.fivetools_catalog import Candidate as FC
        cheap = [FC(entity_type="monster", name="X", source="MM",
                    file_path="/d/m.json", wrapper_key="monster", score=80)]
        mp = _fake_mp_result([])
        got = rpgr.reconcile("q", rpglib_books=[], fivetools_candidates=cheap,
                             mempalace_result=mp, include_cheap=False)
        assert got.candidates_cheap_emitted == 0


# ── retrieve (top-level) ─────────────────────────────────────────────────


def test_retrieve_end_to_end_with_fakes(rpglib_http, monkeypatch):
    base_url, responses = rpglib_http
    responses["nlq"] = [
        {"id": 7, "pdf_title": "Some Book", "filepath": "/m/s.pdf",
         "publisher": "Indie", "game_system": "D&D 5e", "product_type": "adventure",
         "tags": ["urban"], "page_count": 80},
    ]
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "max_depth": kw.get("max_depth", 2),
            "path": {"wings": [], "rooms": []}, "results": [],
            "total_before_filter": 0, "fallback": False,
        },
    })
    out = rpgr.retrieve(
        "urban", rpg_library_url=base_url, mp_client=fake_mp,
        limit=5, k_cheap=0, k_expensive=2, palace="abyss",
    )
    # No drawers, no cheap (k_cheap=0), one expensive candidate from rpglib.
    assert out["drawer_hits"] == 0
    assert out["candidates_cheap_emitted"] == 0
    assert out["candidates_expensive_emitted"] == 1
    hit = out["hits"][0]
    assert hit["kind"] == "candidate"
    assert hit["cost"] == "expensive"
    # Palace is plumbed into the ingest command.
    assert "--palace" in hit["ingest_command"]
    assert hit["ingest_command"][hit["ingest_command"].index("--palace") + 1] == "abyss"


def test_retrieve_mode_c_cheap_pin():
    # Mode C: no query, file_path + pin_filter → single cheap candidate.
    out = rpgr.retrieve(
        query="",
        file_path="/d/bestiary-mm.json",
        pin_filter="name=Drow Priestess of Lolth",
        palace="abyss",
    )
    assert out["candidates_cheap_emitted"] == 1
    assert out["candidates_expensive_emitted"] == 0
    hit = out["hits"][0]
    assert hit["kind"] == "candidate"
    assert hit["cost"] == "cheap"
    assert hit["score"] == 100
    cmd = hit["ingest_command"]
    # Console-script name, not a `<python> fivetools_ingest.py` invocation.
    assert cmd[0] == "fivetools_ingest"
    assert cmd[1].endswith("bestiary-mm.json")
    assert "--filter" in cmd
    assert cmd[cmd.index("--filter") + 1] == "name=Drow Priestess of Lolth"
    assert "--palace" in cmd
    assert cmd[cmd.index("--palace") + 1] == "abyss"


def test_retrieve_validation_requires_some_driver():
    with pytest.raises(ValueError):
        rpgr.retrieve(query="")


def test_retrieve_rpg_library_url_none_soft_skips_expensive_tier():
    # Unwired rpg_library_url (mneme wiring absent) must not crash retrieve();
    # drawer tier stays intact and the expensive tier soft-skips with a
    # fallback reason instead of raising on base_url.rstrip(None).
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "max_depth": kw.get("max_depth", 2),
            "path": {"wings": [], "rooms": []},
            "results": [
                {"drawer_id": "d1", "wing": "wing_rpglib", "room": "room_x",
                 "text": "some prose", "similarity": 0.9},
            ],
            "total_before_filter": 1, "fallback": False,
        },
    })
    out = rpgr.retrieve(
        "kappa", rpg_library_url=None, mp_client=fake_mp,
        limit=5, k_cheap=0, k_expensive=5,
    )
    assert out["drawer_hits"] == 1
    assert out["candidates_expensive_emitted"] == 0
    assert out["expensive_fallback_reason"] == (
        "rpg-library unavailable: rpg_library_url not configured"
    )
    assert out["fallback"] is False  # mempalace tier itself was healthy


def test_retrieve_book_id_only_targets_expensive(rpglib_http):
    base_url, responses = rpglib_http
    responses["books"][42] = {
        "id": 42, "filepath": "/x/y.pdf", "pdf_title": "Pinned",
        "publisher": "WotC", "game_system": "D&D 5e",
        "product_type": "adventure", "tags": [], "page_count": 200,
    }
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": "", "max_depth": 2, "path": {"wings": [], "rooms": []},
            "results": [], "total_before_filter": 0, "fallback": False,
        },
    })
    out = rpgr.retrieve(query="", book_id=42, rpg_library_url=base_url,
                        mp_client=fake_mp)
    assert out["candidates_expensive_emitted"] == 1
    assert out["candidates_cheap_emitted"] == 0
    assert out["hits"][0]["book_id"] == 42


def test_retrieve_end_to_end_with_source_filter(rpglib_http):
    # Coverage gap called out by the Step 3 plan: `retrieve(..., source=...)`
    # was never exercised end-to-end. "Goblin" matches an MM monster
    # (exact) and a VGM monster (prefix) — source="MM" must drop the VGM one.
    base_url, _responses = rpglib_http
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "max_depth": kw.get("max_depth", 2),
            "path": {"wings": [], "rooms": []}, "results": [],
            "total_before_filter": 0, "fallback": False,
        },
    })
    from pipelines.rlm.fivetools_catalog import CatalogIndex
    from pipelines.rlm.fivetools_catalog import Candidate as FC

    catalog = CatalogIndex(entities=[
        FC(entity_type="monster", name="Goblin", source="MM",
           file_path="/d/bestiary-mm.json", wrapper_key="monster"),
        FC(entity_type="monster", name="Goblin Boss", source="VGM",
           file_path="/d/bestiary-vgm.json", wrapper_key="monster"),
    ])
    out = rpgr.retrieve(
        "Goblin", source="MM", fivetools_catalog=catalog,
        rpg_library_url=base_url, mp_client=fake_mp, include_expensive=False,
    )
    cheap_hits = [h for h in out["hits"] if h["kind"] == "candidate"]
    assert cheap_hits
    assert {h["source"] for h in cheap_hits} == {"MM"}


# ── retrieve_scoped / scope-aware retrieval ──────────────────────────────


@pytest.fixture
def scoped_fivetools_data_root(tmp_path: Path) -> Path:
    """A tiny on-disk 5etools tree with entities from two sources (MM,
    VGM) so scope filtering has something to prove. Real
    ``fivetools_data_root`` (not an injected ``fivetools_catalog=``
    object) so ``_load_catalog_silently`` -> ``fc.load_or_build(in_scope=...)``
    is genuinely exercised end-to-end.
    """
    root = tmp_path / "data"
    bestiary = root / "bestiary"
    bestiary.mkdir(parents=True)
    (bestiary / "bestiary-mm.json").write_text(json.dumps({
        "_meta": {},
        "monster": [{"name": "Goblin", "source": "MM", "page": 166}],
    }))
    (bestiary / "bestiary-vgm.json").write_text(json.dumps({
        "_meta": {},
        "monster": [{"name": "Goblin Boss", "source": "VGM", "page": 120}],
    }))
    return root


def _mp_for_scoped_tests() -> FakeMempalaceClient:
    return FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "max_depth": kw.get("max_depth", 2),
            "path": {"wings": [], "rooms": []}, "results": [],
            "total_before_filter": 0, "fallback": False,
        },
    })


def _whitelist_scope(sources: list[str]) -> resolve_refs.ResolvedScope:
    """A minimal ResolvedScope built directly (not via resolve_refs.resolve())
    — same convention as tests/test_resolve_refs.py's `_scope()` helper.
    Only canonical_mode/canonical_sources/canonical_excluded matter for
    `in_scope_source_codes`; the rest are harmless placeholders.
    """
    return resolve_refs.ResolvedScope(
        canonical_mode="whitelist",
        canonical_sources=sources,
        canonical_excluded=[],
        refs=[],
        roots={},
        refs_path=Path("/tmp/refs.yaml"),
        local_path=None,
    )


def _all_mode_scope(sources: list[str]) -> resolve_refs.ResolvedScope:
    return resolve_refs.ResolvedScope(
        canonical_mode="all",
        canonical_sources=sources,
        canonical_excluded=[],
        refs=[],
        roots={},
        refs_path=Path("/tmp/refs.yaml"),
        local_path=None,
    )


def test_retrieve_scoped_whitelist_restricts_cheap_candidates(scoped_fivetools_data_root):
    scope = _whitelist_scope(["MM"])
    scoped_out = rpgr.retrieve_scoped(
        "Goblin", scope=scope, fivetools_data_root=scoped_fivetools_data_root,
        mp_client=_mp_for_scoped_tests(), include_expensive=False,
    )
    cheap_hits = [h for h in scoped_out["hits"] if h["kind"] == "candidate"]
    assert cheap_hits
    assert {h["source"] for h in cheap_hits} == {"MM"}


def test_retrieve_scoped_none_returns_full_unrestricted_set(scoped_fivetools_data_root):
    unscoped_out = rpgr.retrieve_scoped(
        "Goblin", scope=None, fivetools_data_root=scoped_fivetools_data_root,
        mp_client=_mp_for_scoped_tests(), include_expensive=False,
    )
    cheap_hits = [h for h in unscoped_out["hits"] if h["kind"] == "candidate"]
    assert {h["source"] for h in cheap_hits} == {"MM", "VGM"}


def test_retrieve_plain_also_returns_full_unrestricted_set(scoped_fivetools_data_root):
    # Plain retrieve() has no scope knob at all — must behave like
    # retrieve_scoped(scope=None): the full, unrestricted entity set.
    out = rpgr.retrieve(
        "Goblin", fivetools_data_root=scoped_fivetools_data_root,
        mp_client=_mp_for_scoped_tests(), include_expensive=False,
    )
    cheap_hits = [h for h in out["hits"] if h["kind"] == "candidate"]
    assert {h["source"] for h in cheap_hits} == {"MM", "VGM"}


def test_retrieve_scoped_all_mode_no_excludes_matches_scope_none(scoped_fivetools_data_root):
    # "all" mode with nothing excluded -> in_scope_source_codes() returns
    # None -> identical unscoped cache + identical entity set as scope=None.
    # This is the "unrestricted campaigns pay nothing extra" guarantee.
    scope = _all_mode_scope(["MM", "VGM"])
    out_all_mode = rpgr.retrieve_scoped(
        "Goblin", scope=scope, fivetools_data_root=scoped_fivetools_data_root,
        mp_client=_mp_for_scoped_tests(), include_expensive=False,
    )
    out_none = rpgr.retrieve_scoped(
        "Goblin", scope=None, fivetools_data_root=scoped_fivetools_data_root,
        mp_client=_mp_for_scoped_tests(), include_expensive=False,
    )
    assert out_all_mode["hits"] == out_none["hits"]


def test_retrieve_is_faithful_wrapper_around_retrieve_scoped(scoped_fivetools_data_root):
    # retrieve(...) must be indistinguishable from
    # retrieve_scoped(..., scope=None) for identical inputs.
    kwargs = dict(
        fivetools_data_root=scoped_fivetools_data_root,
        include_expensive=False,
        limit=5,
        k_cheap=10,
    )
    out_wrapper = rpgr.retrieve("Goblin", mp_client=_mp_for_scoped_tests(), **kwargs)
    out_scoped = rpgr.retrieve_scoped(
        "Goblin", scope=None, mp_client=_mp_for_scoped_tests(), **kwargs
    )
    assert out_wrapper == out_scoped


class TestLoadCatalogSilentlyThreading:
    """Direct unit coverage that `in_scope` reaches `fc.load_or_build`,
    independent of the real-data-root end-to-end tests above.
    """

    def test_forwards_in_scope_when_given(self, monkeypatch, tmp_path):
        captured = {}

        def fake_load_or_build(data_root, **kwargs):
            captured["data_root"] = data_root
            captured["kwargs"] = kwargs
            return "sentinel-catalog"

        import pipelines.rlm.fivetools_catalog as fc
        monkeypatch.setattr(fc, "load_or_build", fake_load_or_build)

        result = rpgr._load_catalog_silently(tmp_path, in_scope={"MM"})
        assert result == "sentinel-catalog"
        assert captured["kwargs"] == {"in_scope": {"MM"}}

    def test_omitting_in_scope_passes_none(self, monkeypatch, tmp_path):
        captured = {}

        def fake_load_or_build(data_root, **kwargs):
            captured["kwargs"] = kwargs
            return "sentinel-catalog"

        import pipelines.rlm.fivetools_catalog as fc
        monkeypatch.setattr(fc, "load_or_build", fake_load_or_build)

        result = rpgr._load_catalog_silently(tmp_path)
        assert result == "sentinel-catalog"
        assert captured["kwargs"] == {"in_scope": None}


# ── Library passage tier (spec 044, T020) ────────────────────────────────


def _lib_result(*pairs, status="ok", reason=None):
    return {
        "status": status,
        "reason": reason,
        "results": [
            {"book_id": bid, "title": f"Book{bid}", "publisher": "P", "section_path": ["S", str(n)],
             "page": 3, "score": 0.7, "file": f"b{bid}/00{n}.md", "text": "x" * 900}
            for n, bid in enumerate(pairs, 1)
        ],
    }


def _reconcile_inputs():
    mp = {"results": [{"wing": "w", "room": "r", "text": "drawer text", "book_id": 5,
                       "similarity": 0.9, "source_file": "f.md"}]}
    books = [{"id": 5, "pdf_title": "Five", "filepath": "/m/5.pdf"},
             {"id": 8, "pdf_title": "Eight", "filepath": "/m/8.pdf"},
             {"id": 9, "pdf_title": "Nine", "filepath": "/m/9.pdf"}]
    from pipelines.rlm.fivetools_catalog import Candidate as FC
    cheap = [FC(entity_type="monster", name="Goblin", source="MM", file_path="/d/m.json",
                wrapper_key="monster", score=80)]
    return mp, books, cheap


def test_reconcile_passage_tier_order_and_coverage():
    mp, books, _ = _reconcile_inputs()
    out = rpgr.reconcile("q", rpglib_books=books, mempalace_result=mp,
                         library_result=_lib_result(8, 8, 7), k_library=2)
    kinds = [h["kind"] for h in out.hits]
    assert kinds[0] in ("drawer", "statblock")
    assert kinds[1:3] == ["passage", "passage"]
    assert kinds.count("passage") == 2  # truncated to k_library, search order
    p = out.hits[1]
    assert p["book_id"] == 8 and p["library_file"] == "b8/001.md"
    assert p["preview"].startswith("x") and len(p["preview"]) <= 604
    assert "text" not in p
    # book 8 has passages: not offered as expensive. 5 is drawer-covered. 9 remains.
    exp = [h for h in out.hits if h["kind"] == "candidate" and h["cost"] == "expensive"]
    assert [h["book_id"] for h in exp] == [9]
    assert out.library_status == "ok"


def test_reconcile_passages_before_cheap():
    mp, books, cheap = _reconcile_inputs()
    out = rpgr.reconcile("q", rpglib_books=books, fivetools_candidates=cheap, mempalace_result=mp,
                         library_result=_lib_result(8), k_library=5)
    kinds = [(h["kind"], h.get("cost")) for h in out.hits]
    assert kinds.index(("passage", None)) < kinds.index(("candidate", "cheap"))


@pytest.mark.parametrize("status", ["not_configured", "not_built", "embedder_mismatch"])
def test_reconcile_library_status_empty_tier(status):
    mp, books, _ = _reconcile_inputs()
    out = rpgr.reconcile("q", rpglib_books=books, mempalace_result=mp,
                         library_result={"status": status, "reason": "why", "results": []})
    assert out.library_status == status
    d = out.to_dict()
    assert d["library_status"] == status and d["library_reason"] == "why"
    assert not [h for h in out.hits if h["kind"] == "passage"]


def test_reconcile_without_library_result_equals_pre_feature():
    mp, books, cheap = _reconcile_inputs()
    a = rpgr.reconcile("q", rpglib_books=books, fivetools_candidates=cheap, mempalace_result=mp).to_dict()
    assert "library_status" not in a and "library_reason" not in a


def test_retrieve_include_library_false_equals_pre_feature(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("library must not be queried")
    monkeypatch.setattr(rpgr, "_fetch_library", boom)
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "path": {}, "results": [], "total_before_filter": 0, "fallback": False},
    })
    out = rpgr.retrieve("q", rpg_library_url=None, mp_client=fake_mp, include_library=False,
                        include_cheap=False, include_expensive=False)
    assert "library_status" not in out


def test_retrieve_includes_passages_and_passes_k_library(monkeypatch):
    seen = {}

    def fake(query, k_library):
        seen.update(query=query, k=k_library)
        return _lib_result(3)
    monkeypatch.setattr(rpgr, "_fetch_library", fake)
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "path": {}, "results": [], "total_before_filter": 0, "fallback": False},
    })
    out = rpgr.retrieve("tavern", rpg_library_url=None, mp_client=fake_mp, k_library=4,
                        include_cheap=False, include_expensive=False)
    assert seen == {"query": "tavern", "k": 4}
    assert [h["kind"] for h in out["hits"]] == ["passage"]
    assert out["library_status"] == "ok"


def test_cli_flags():
    a = rpgr._parse_args(["q", "--no-library", "--k-library", "3"])
    assert a.include_library is False and a.k_library == 3
    b = rpgr._parse_args(["q"])
    assert b.include_library is True and b.k_library == 10


def test_fetch_library_maps_errors(monkeypatch):
    import pipelines.library.config as lc
    from pipelines.library import NotBuilt, NotConfigured

    real = rpgr._fetch_library_impl  # the conftest stub replaces only _fetch_library

    def nc():
        raise NotConfigured("nope")
    monkeypatch.setattr(lc, "load_library_config", nc)
    r = real("q", 5)
    assert r["status"] == "not_configured" and r["results"] == [] and "nope" in r["reason"]

    def nb():
        raise NotBuilt("build it")
    monkeypatch.setattr(lc, "load_library_config", nb)
    assert real("q", 5)["status"] == "not_built"


# ── US1: CLI campaign scope parity (063-unify-refs-scope) ────────────────


def _make_scoped_campaign(
    tmp_path: Path,
    *,
    canonical: object = ("MM",),
    canonical_exclude: list[str] | None = None,
    sources: list[str] = ("MM", "MPMM", "OotA"),
    local_root_override: Path | None = None,
) -> tuple[Path, Path]:
    """Create a campaign dir with config/refs.yaml + a fake canonical 5etools tree."""
    import yaml

    data_root = local_root_override or (tmp_path / "fivetools-data")
    (data_root / "bestiary").mkdir(parents=True, exist_ok=True)
    (data_root / "spells").mkdir(parents=True, exist_ok=True)
    (data_root / "adventures.json").write_text(json.dumps({"adventure": []}), encoding="utf-8")
    (data_root / "books.json").write_text(json.dumps({"book": []}), encoding="utf-8")
    (data_root / "spells" / "index.json").write_text(json.dumps({}), encoding="utf-8")
    bestiary_idx = {}
    for src in sources:
        fname = f"bestiary-{src.lower()}.json"
        bestiary_idx[src] = fname
        (data_root / "bestiary" / fname).write_text(
            json.dumps({
                "monster": [
                    {"name": f"Goblin Scout ({src})", "source": src, "page": 1},
                ]
            }),
            encoding="utf-8",
        )
    (data_root / "bestiary" / "index.json").write_text(
        json.dumps(bestiary_idx), encoding="utf-8"
    )

    campaign = tmp_path / "campaign"
    (campaign / "config").mkdir(parents=True, exist_ok=True)
    refs_doc: dict = {"canonical": list(canonical) if isinstance(canonical, tuple) else canonical}
    if canonical_exclude is not None:
        refs_doc["canonical_exclude"] = canonical_exclude
    (campaign / "config" / "refs.yaml").write_text(
        yaml.safe_dump(refs_doc), encoding="utf-8"
    )
    (campaign / "config" / "refs.local.yaml").write_text(
        yaml.safe_dump({"roots": {"fivetools_data": str(data_root)}}),
        encoding="utf-8",
    )
    return campaign, data_root


def _stub_cli_mempalace(monkeypatch):
    class _SilentMP:
        def __init__(self, palace=None):
            self.palace = palace

        def start(self):
            pass

        def close(self):
            pass

        def search_hierarchical(self, query, limit=10, max_depth=2):
            return {"query": query, "path": {}, "results": [], "total_before_filter": 0, "fallback": False}

    monkeypatch.setattr(rpgr, "MempalaceClient", _SilentMP)


def test_cli_scopes_by_campaign_dir_and_full_library_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    campaign, _ = _make_scoped_campaign(tmp_path, canonical=("MM",))
    _stub_cli_mempalace(monkeypatch)

    rc = rpgr.main([
        "Goblin", "--campaign-dir", str(campaign), "--no-expensive", "--no-library",
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scope_status"] == "scoped"
    sources = {h["source"] for h in out["hits"] if h["kind"] == "candidate"}
    assert sources == {"MM"}

    rc = rpgr.main([
        "Goblin", "--campaign-dir", str(campaign), "--full-library",
        "--no-expensive", "--no-library",
    ])
    assert rc == 0
    full_out = json.loads(capsys.readouterr().out)
    assert full_out["scope_status"] == "full_library"
    full_sources = {h["source"] for h in full_out["hits"] if h["kind"] == "candidate"}
    assert full_sources == {"MM", "MPMM", "OotA"}


def test_cli_auto_detects_cwd_campaign_scope_and_refs_local_overrides_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    other_root = tmp_path / "wrong-env-root"
    other_root.mkdir()
    campaign, local_root = _make_scoped_campaign(
        tmp_path, canonical="all", canonical_exclude=["MPMM"]
    )
    monkeypatch.chdir(campaign)
    monkeypatch.setenv("FIVETOOLS_DATA_ROOT", str(other_root))
    _stub_cli_mempalace(monkeypatch)

    rc = rpgr.main(["Goblin", "--no-expensive", "--no-library"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scope_status"] == "scoped"
    sources = {h["source"] for h in out["hits"] if h["kind"] == "candidate"}
    assert sources == {"MM", "OotA"}
    # Also verify refs.local.yaml root beat FIVETOOLS_DATA_ROOT
    assert all(str(local_root) in h["file_path"] for h in out["hits"])


def test_cli_source_filter_intersects_campaign_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    campaign, _ = _make_scoped_campaign(tmp_path, canonical=("MM",))
    _stub_cli_mempalace(monkeypatch)

    rc = rpgr.main([
        "Goblin", "--campaign-dir", str(campaign), "--source", "MPMM",
        "--no-expensive", "--no-library",
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert [h for h in out["hits"] if h["kind"] == "candidate"] == []

    rc = rpgr.main([
        "Goblin", "--campaign-dir", str(campaign), "--source", "MPMM",
        "--full-library", "--no-expensive", "--no-library",
    ])
    assert rc == 0
    out2 = json.loads(capsys.readouterr().out)
    sources = {h["source"] for h in out2["hits"] if h["kind"] == "candidate"}
    assert sources == {"MPMM"}


def test_cli_absent_refs_reports_undeclared_and_malformed_refs_fails_loudly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    campaign = tmp_path / "no-refs-campaign"
    (campaign / "config").mkdir(parents=True)
    _stub_cli_mempalace(monkeypatch)

    rc = rpgr.main([
        "Goblin", "--campaign-dir", str(campaign),
        "--no-cheap", "--no-expensive", "--no-library",
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scope_status"] == "undeclared"

    (campaign / "config" / "refs.yaml").write_text("canonical: [broken\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        rpgr.main([
            "Goblin", "--campaign-dir", str(campaign),
            "--no-expensive", "--no-library",
        ])


# ── US2: Non-canonical refs in retrieve_scoped (063-unify-refs-scope) ────


def test_retrieve_scoped_surfaces_declared_non_canonical_refs_including_empty_canonical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import yaml
    from pipelines.rlm import resolve_refs as rr

    hb = tmp_path / "hb-goblins.json"
    hb.write_text(
        json.dumps({"monster": [{"name": "Goblin Artificer", "source": "HB"}]}),
        encoding="utf-8",
    )
    campaign, data_root = _make_scoped_campaign(tmp_path, canonical=("MM",))
    (campaign / "config" / "refs.yaml").write_text(
        yaml.safe_dump({"canonical": ["MM"], "refs": [{"path": str(hb)}]}),
        encoding="utf-8",
    )
    scope = rr.resolve(campaign)
    fake_mp = FakeMempalaceClient(responses={
        "mempalace_search_hierarchical": lambda **kw: {
            "query": kw["query"], "path": {}, "results": [], "total_before_filter": 0, "fallback": False
        },
    })

    out = rpgr.retrieve_scoped(
        "Goblin",
        scope=scope,
        fivetools_data_root=data_root,
        mp_client=fake_mp,
        include_expensive=False,
        include_library=False,
    )
    names = {h["name"] for h in out["hits"] if h["kind"] == "candidate"}
    assert names == {"Goblin Scout (MM)", "Goblin Artificer"}

    # Pure-homebrew empty canonical scope with no fivetools_data_root at all
    monkeypatch.delenv("FIVETOOLS_DATA_ROOT", raising=False)
    monkeypatch.setitem(rr._DEFAULT_ROOTS, "fivetools_data", None)
    hb_camp = tmp_path / "hb-only"
    (hb_camp / "config").mkdir(parents=True)
    (hb_camp / "config" / "refs.yaml").write_text(
        yaml.safe_dump({"canonical": [], "refs": [{"path": str(hb)}]}),
        encoding="utf-8",
    )
    hb_scope = rr.resolve(hb_camp)
    out_hb = rpgr.retrieve_scoped(
        "Goblin",
        scope=hb_scope,
        fivetools_data_root=None,
        mp_client=fake_mp,
        include_expensive=False,
        include_library=False,
    )
    assert [h["name"] for h in out_hb["hits"] if h["kind"] == "candidate"] == ["Goblin Artificer"]


# ── SC-001: 4-surface scope parity test (063-unify-refs-scope) ───────────


def test_four_surface_scope_parity_canonical_plus_non_canonical_refs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    """SC-001: fivetools_catalog, rpg_retriever, dossier_proposer, and mcp_server.rpg_search
    return identical in-scope (name, source, file_path) candidate sets for the same campaign."""
    import yaml
    from pipelines.rlm import dossier_proposer as dp
    from pipelines.rlm import fivetools_catalog as fc
    from pipelines.rlm import mcp_server

    hb = tmp_path / "hb-goblin.json"
    hb.write_text(
        json.dumps({"monster": [{"name": "Goblin Scribe", "source": "HB", "page": 3}]}),
        encoding="utf-8",
    )
    campaign, data_root = _make_scoped_campaign(tmp_path, canonical=("MM",))
    (campaign / "config" / "refs.yaml").write_text(
        yaml.safe_dump({"canonical": ["MM"], "refs": [{"path": str(hb)}]}),
        encoding="utf-8",
    )
    _stub_cli_mempalace(monkeypatch)
    monkeypatch.setattr(mcp_server, "campaign_dir", campaign)
    monkeypatch.setattr(mcp_server, "_resolve_rpg_library_url", lambda: None)
    monkeypatch.setattr(mcp_server, "_resolve_palace_path", lambda: None)

    # 1. cg fivetools_catalog search
    assert fc.main(["search", "Goblin", "--campaign-dir", str(campaign)]) == 0
    cat_hits = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    cat_set = {(h["name"], h["source"], h["file"]) for h in cat_hits}

    # 2. cg rpg_retriever
    assert rpgr.main([
        "Goblin", "--campaign-dir", str(campaign), "--no-expensive", "--no-library",
    ]) == 0
    ret_out = json.loads(capsys.readouterr().out)
    ret_set = {
        (h["name"], h["source"], h["file_path"])
        for h in ret_out["hits"]
        if h["kind"] == "candidate"
    }

    # 3. cg dossier_proposer (via propose() with CLI-resolved scope via main --print)
    assert dp.main([
        "Goblin", "--campaign-dir", str(campaign), "--print",
        "--no-expensive", "--no-library",
    ]) == 0
    dp_md = capsys.readouterr().out

    # 4. mcp_server.rpg_search
    mcp_raw = mcp_server.rpg_search(
        "Goblin", include_expensive=False, include_library=False
    )
    assert not mcp_raw.startswith("Error"), mcp_raw
    mcp_out = json.loads(mcp_raw)
    mcp_set = {
        (h["name"], h["source"], h["file_path"])
        for h in mcp_out["hits"]
        if h["kind"] == "candidate"
    }

    expected = {
        ("Goblin Scout (MM)", "MM", str((data_root / "bestiary" / "bestiary-mm.json").resolve())),
        ("Goblin Scribe", "HB", str(hb.resolve())),
    }
    assert cat_set == expected
    assert ret_set == expected
    assert mcp_set == expected
    for name, _src, fp in expected:
        assert name in dp_md and fp in dp_md
    assert "Goblin Scout (MPMM)" not in dp_md
    assert "Goblin Scout (OotA)" not in dp_md
