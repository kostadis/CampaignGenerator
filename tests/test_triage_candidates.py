"""Tests for registry.py's triage-candidates / mark-distinct / mark-rejected
subcommands (Packet 3b).

triage-candidates deterministically diffs proper nouns found in a campaign's
session outputs against the registry and emits a queue JSON of UNKNOWN
surface forms — the human checkpoint before the (separate) interactive
entity-triage skill walks the GM through them. No API calls anywhere here.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from entity_registry import registry  # noqa: E402
from campaignlib.registry import load_registry  # noqa: E402


def _init(tmp_path, campaign="test-campaign") -> Path:
    campaign_dir = tmp_path / campaign
    campaign_dir.mkdir()
    assert registry.main(["init", str(campaign_dir)]) == 0
    return campaign_dir


def _add(campaign_dir, name, type_="npc", aliases=None):
    args = ["add", str(campaign_dir), "--name", name, "--type", type_]
    if aliases:
        args += ["--aliases", *aliases]
    assert registry.main(args) == 0


# ── triage-candidates ────────────────────────────────────────────────────────

def _make_campaign(tmp_path):
    """A tmp campaign with one known entity and an ensemble merged.json fact
    corpus (the canonical registry source), plus a summary file whose surface
    ("Xyzzy") must be IGNORED — summaries are upstream of the ensemble and are
    not scanned when an ensemble exists. Shared fixture for the tests below.

    Subjects are lowercase descriptive phrases (as in real merged.json), so the
    only proper nouns tokenized out of subject+fact text are the capitalized
    names: Ilvara(1, known→dropped), Zalthir(3), Grazzt(1), Orcus(2)."""
    campaign_dir = _init(tmp_path, campaign="out-of-the-abyss")
    _add(campaign_dir, "Ilvara Mizzrym", aliases=["Ilvara"])

    ensemble_dir = campaign_dir / "docs" / "ensemble"
    ensemble_dir.mkdir(parents=True)
    (ensemble_dir / "merged.json").write_text(
        json.dumps([
            {"subject": "the drow priestess", "fact": "Ilvara addressed the drow."},
            {"subject": "a shadow figure", "fact": "Zalthir emerged from the shadows."},
            {"subject": "a shadow figure", "fact": "Zalthir spoke to Zalthir again."},
            {"subject": "a demon lord", "fact": "Grazzt watched from the throne."},
            {"subject": "a demon lord", "fact": "Orcus appeared in the vision."},
            {"subject": "a demon lord", "fact": "Orcus was summoned by the cultists."},
        ]),
        encoding="utf-8",
    )

    # Summaries are upstream of the ensemble and must NOT be scanned when an
    # ensemble is present. "Xyzzy" is the tripwire for that.
    summary_dir = campaign_dir / "summaries" / "20260101"
    summary_dir.mkdir(parents=True)
    (summary_dir / "session-summary.md").write_text(
        "Xyzzy the forgotten haunts the archive.\n",
        encoding="utf-8",
    )
    return campaign_dir


def _append_ensemble_fact(campaign_dir, subject, fact):
    """Append one fact to the campaign's ensemble merged.json corpus."""
    merged = campaign_dir / "docs" / "ensemble" / "merged.json"
    data = json.loads(merged.read_text(encoding="utf-8"))
    data.append({"subject": subject, "fact": fact})
    merged.write_text(json.dumps(data), encoding="utf-8")


def test_triage_candidates_drops_knowns_and_queues_unknowns(tmp_path):
    campaign_dir = _make_campaign(tmp_path)
    out = tmp_path / "queue.json"

    rc = registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)])
    assert rc == 0

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["campaign"] == "out-of-the-abyss"

    surfaces = {c["surface"] for c in payload["candidates"]}
    assert "Ilvara" not in surfaces  # known (registered alias) — dropped
    assert "Xyzzy" not in surfaces   # summary-only surface — ignored (ensemble is source)

    zalthir = next(c for c in payload["candidates"] if c["surface"] == "Zalthir")
    assert zalthir["count"] == 3
    assert zalthir["norm"] == "zalthir"
    assert any("merged.json" in s for s in zalthir["sources"])
    assert zalthir["near_miss"] is None

    grazzt = next(c for c in payload["candidates"] if c["surface"] == "Grazzt")
    assert grazzt["count"] == 1

    orcus = next(c for c in payload["candidates"] if c["surface"] == "Orcus")
    assert orcus["count"] == 2
    assert any("merged.json" in s for s in orcus["sources"])

    # ensemble is the source; summaries are not scanned when one exists
    assert any("merged.json" in g for g in payload["generated_from"])
    assert not any("summaries" in g for g in payload["generated_from"])

    # sorted by count desc then surface: Zalthir(3) before Orcus(2)/Grazzt(1)
    counts = [c["count"] for c in payload["candidates"]]
    assert counts == sorted(counts, reverse=True)


def test_triage_candidates_near_miss_hint(tmp_path):
    campaign_dir = _make_campaign(tmp_path)
    # Add a near-miss typo of the known alias "Ilvara" to the ensemble corpus.
    _append_ensemble_fact(campaign_dir, "a speaker", "Ilvaraa gave a speech. Ilvaraa again.")

    rc = registry.main(["triage-candidates", str(campaign_dir)])
    assert rc == 0
    # captured via stdout — re-run with --out to inspect the JSON directly
    out = tmp_path / "queue.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))

    ilvaraa = next(c for c in payload["candidates"] if c["surface"] == "Ilvaraa")
    assert ilvaraa["near_miss"] is not None
    assert ilvaraa["near_miss"]["name"] == "Ilvara Mizzrym"
    assert 0.0 < ilvaraa["near_miss"]["ratio"] <= 1.0


def test_triage_candidates_suppresses_near_miss_for_settled_ruling(tmp_path):
    campaign_dir = _make_campaign(tmp_path)
    _append_ensemble_fact(campaign_dir, "a speaker", "Ilvaraa gave a speech. Ilvaraa again.")

    # GM already ruled "Ilvaraa" and "Ilvara" (the alias that would have
    # matched) are DIFFERENT entities — the hint must be suppressed.
    assert registry.main(["mark-distinct", str(campaign_dir), "Ilvaraa", "Ilvara"]) == 0

    out = tmp_path / "queue.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))

    ilvaraa = next(c for c in payload["candidates"] if c["surface"] == "Ilvaraa")
    assert ilvaraa["near_miss"] is None  # suppressed — settled GM ruling
    # still present in the queue — only the hint is nulled, not the candidate
    assert ilvaraa["count"] == 2


def test_triage_candidates_min_count_filters(tmp_path):
    campaign_dir = _make_campaign(tmp_path)

    rc = registry.main([
        "triage-candidates", str(campaign_dir), "--min-count", "2",
        "--out", str(tmp_path / "q.json"),
    ])
    assert rc == 0
    payload = json.loads((tmp_path / "q.json").read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}
    assert "Grazzt" not in surfaces  # count 1 < min-count 2
    assert "Zalthir" in surfaces     # count 3 >= 2
    assert "Orcus" in surfaces       # count 2 >= 2


def test_triage_candidates_bible_source(tmp_path):
    campaign_dir = _init(tmp_path)
    bible = tmp_path / "bible.md"
    bible.write_text("Vlaakith rules the githyanki.\n", encoding="utf-8")

    out = tmp_path / "q.json"
    rc = registry.main([
        "triage-candidates", str(campaign_dir), "--bible", str(bible), "--out", str(out),
    ])
    assert rc == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}
    assert "Vlaakith" in surfaces
    assert any(str(bible) in g for g in payload["generated_from"])


def test_triage_candidates_drops_pc_names_from_party_yaml(tmp_path):
    campaign_dir = _make_campaign(tmp_path)
    # A PC named "Grygum" lives in party.yaml, not the registry — the union of
    # known_names + PC names must suppress it (it would otherwise be queued).
    #
    # config/party.yaml, not docs/party.yaml: this fixture used to pin the one
    # layout only load_pc_names understood, which is exactly the Split-Brain
    # Track 0 removed — the Party page and ensemble PC-exclusion never looked
    # in docs/ at all (docs/config/grounding-isolation.md, problem 6).
    (campaign_dir / "config").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config" / "party.yaml").write_text(
        "characters:\n  - name: Grygum\n  - name: Zalthir\n",
        encoding="utf-8",
    )
    _append_ensemble_fact(campaign_dir, "a skirmish", "Grazzt fought Grygum near the throne.")

    out = tmp_path / "q.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}

    assert "Grygum" not in surfaces   # PC name — suppressed via party.yaml union
    assert "Zalthir" not in surfaces  # also a listed PC now — suppressed
    assert "Grazzt" in surfaces        # not a PC, still an unknown candidate


def test_triage_candidates_ignores_summaries_when_ensemble_present(tmp_path):
    # Regression guard: when an ensemble exists, raw summaries (incl. the
    # summaries/old archive) must not be scanned — they are upstream of the
    # ensemble and re-derive noisy/archived entities.
    campaign_dir = _make_campaign(tmp_path)  # ensemble corpus + a summary with "Xyzzy"
    # Also drop an archived scene extraction that would otherwise be swept in.
    old = campaign_dir / "summaries" / "old" / "20260101" / "scene_extractions_new"
    old.mkdir(parents=True)
    (old / "01_archived.md").write_text("Archivius stalks the stacks.\n", encoding="utf-8")

    out = tmp_path / "q.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}

    assert "Orcus" in surfaces          # ensemble surface — queued
    assert "Xyzzy" not in surfaces      # current summary — ignored
    assert "Archivius" not in surfaces  # summaries/old archive — ignored
    assert not any("summaries" in g for g in payload["generated_from"])


def test_triage_candidates_falls_back_to_summaries_without_ensemble(tmp_path):
    # No docs/ensemble/* at all → legacy fallback scans raw summaries directly.
    campaign_dir = _init(tmp_path, campaign="legacy")
    _add(campaign_dir, "Ilvara Mizzrym", aliases=["Ilvara"])
    summary_dir = campaign_dir / "summaries" / "20260101"
    summary_dir.mkdir(parents=True)
    (summary_dir / "session-summary.md").write_text(
        "Zalthir emerged from the shadows. Grazzt watched from the throne.\n",
        encoding="utf-8",
    )

    out = tmp_path / "q.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}

    assert "Zalthir" in surfaces
    assert "Grazzt" in surfaces
    assert any("session-summary.md" in g for g in payload["generated_from"])


def test_triage_candidates_missing_registry_errors(tmp_path):
    campaign_dir = tmp_path / "no-registry"
    campaign_dir.mkdir()
    rc = registry.main(["triage-candidates", str(campaign_dir)])
    assert rc == 1


def test_triage_candidates_no_sources_is_empty_queue(tmp_path):
    campaign_dir = _init(tmp_path)
    out = tmp_path / "q.json"
    rc = registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)])
    assert rc == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["candidates"] == []
    assert payload["generated_from"] == []


# ── mark-distinct / mark-rejected ───────────────────────────────────────────

def test_mark_distinct_writes_and_reloads(tmp_path):
    campaign_dir = _init(tmp_path)
    _add(campaign_dir, "Topsy")
    _add(campaign_dir, "Turvy")

    rc = registry.main(["mark-distinct", str(campaign_dir), "Topsy", "Turvy"])
    assert rc == 0

    reg = load_registry(campaign_dir / "docs" / "entity_registry.yaml")
    assert any(
        {n.lower() for n in pair} == {"topsy", "turvy"} for pair in reg.distinct
    )


def test_mark_distinct_same_entity_raises_and_leaves_file_unchanged(tmp_path):
    campaign_dir = _init(tmp_path)
    _add(campaign_dir, "Ilvara Mizzrym", aliases=["Ilvara"])

    path = campaign_dir / "docs" / "entity_registry.yaml"
    before = path.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        registry.main(["mark-distinct", str(campaign_dir), "Ilvara Mizzrym", "Ilvara"])

    after = path.read_text(encoding="utf-8")
    assert before == after


def test_mark_rejected_writes_and_reloads(tmp_path):
    campaign_dir = _init(tmp_path)
    _add(campaign_dir, "Shoor")
    _add(campaign_dir, "Stool")

    rc = registry.main(["mark-rejected", str(campaign_dir), "Shoor", "Stool"])
    assert rc == 0

    reg = load_registry(campaign_dir / "docs" / "entity_registry.yaml")
    assert any(
        {n.lower() for n in group} == {"shoor", "stool"} for group in reg.rejected_aliases
    )


def test_mark_rejected_requires_two_names(tmp_path):
    campaign_dir = _init(tmp_path)
    rc = registry.main(["mark-rejected", str(campaign_dir), "OnlyOne"])
    assert rc == 1


# ── known-additions triage integration (064 US1) ─────────────────────────────

def test_triage_candidates_surfaces_known_additions_and_merges_sources(tmp_path):
    campaign_dir = _make_campaign(tmp_path)
    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)
    ka_path = notes_dir / "vtt_known_additions.md"
    ka_text = (
        "# VTT known additions\n\n"
        "- **Philemon** — possible new NPC — 2026-07-08\n"
        "- **First Reader** — Candlekeep title — 2026-07-08\n"
        "- **Orcus** — repeated from session — 2026-07-08\n"
        "- **Philemon** — second mention — 2026-07-09\n"
        "- **Elvara Mizzrym** — similar to Ilvara Mizzrym\n"
    )
    ka_path.write_text(ka_text, encoding="utf-8")
    reg_before = (campaign_dir / "docs" / "entity_registry.yaml").read_text(encoding="utf-8")

    out = tmp_path / "q.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0

    # Strictly read-only guarantee
    assert ka_path.read_text(encoding="utf-8") == ka_text
    assert (campaign_dir / "docs" / "entity_registry.yaml").read_text(encoding="utf-8") == reg_before

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert "notes/vtt_known_additions.md" in payload["generated_from"]
    by_surface = {c["surface"]: c for c in payload["candidates"]}

    # Duplicate lines in known_additions collapse into one candidate with combined count & both line refs
    philemon = by_surface["Philemon"]
    assert philemon["count"] == 2
    assert philemon["sources"] == ["notes/vtt_known_additions.md:3", "notes/vtt_known_additions.md:6"]

    # Multi-word name preserved whole (not split into tokens)
    assert "First Reader" in by_surface
    assert by_surface["First Reader"]["sources"] == ["notes/vtt_known_additions.md:4"]

    # Shared surface merges session output + known_additions into one candidate
    orcus = by_surface["Orcus"]
    assert orcus["count"] == 3  # 2 from merged.json + 1 from known_additions
    assert "notes/vtt_known_additions.md:5" in orcus["sources"]
    assert any("merged.json" in s for s in orcus["sources"])

    # Near-miss hint computed for known_additions candidates
    elvara = by_surface["Elvara Mizzrym"]
    assert elvara["near_miss"] is not None
    assert elvara["near_miss"]["name"] == "Ilvara Mizzrym"


def test_triage_candidates_known_additions_without_session_outputs_or_empty_file(tmp_path):
    campaign_dir = _init(tmp_path)
    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)
    ka_path = notes_dir / "vtt_known_additions.md"

    # Headings-only file contributes zero candidates and is omitted from generated_from
    ka_path.write_text("# VTT known additions\n\n## Earlier rulings\n", encoding="utf-8")
    out = tmp_path / "empty.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["candidates"] == []
    assert payload["generated_from"] == []

    # Populated known_additions works even when no session outputs exist yet
    ka_path.write_text("# VTT known additions\n\n- **Vespera** — new wizard\n", encoding="utf-8")
    out2 = tmp_path / "pop.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out2)]) == 0
    payload2 = json.loads(out2.read_text(encoding="utf-8"))
    assert payload2["generated_from"] == ["notes/vtt_known_additions.md"]
    assert [c["surface"] for c in payload2["candidates"]] == ["Vespera"]
    assert payload2["candidates"][0]["sources"] == ["notes/vtt_known_additions.md:3"]


# ── vtt-only global suppression & mark-vtt-only CLI (064 US2) ────────────────

def test_triage_candidates_suppresses_vtt_only_and_settled_entries(tmp_path):
    campaign_dir = _make_campaign(tmp_path)
    # Add party.yaml PC + alias, and registry not_entity
    (campaign_dir / "config").mkdir(parents=True)
    (campaign_dir / "config" / "party.yaml").write_text(
        "characters:\n  - name: Brewbarry\n    aliases: [Brew]\n",
        encoding="utf-8",
    )
    assert registry.main([
        "mark-not-entity", str(campaign_dir), "Stone Giant Guard", "--reason", "role",
    ]) == 0

    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "vtt_known_additions.md").write_text(
        "# VTT known additions\n\n"
        "- **Ilvara Mizzrym** — registered canonical\n"
        "- **Ilvara** — registered alias\n"
        "- **Brewbarry** — PC\n"
        "- **Brew** — PC alias\n"
        "- **Stone Giant Guard** — registry not_entity\n"
        "- **Orcus** — table nickname [vtt-only]\n\n"
        "## VTT-only\n"
        "- **Grazzt** — slang in section\n\n"
        "## Session 12\n"
        "- **Philemon** — real candidate\n",
        encoding="utf-8",
    )

    out = tmp_path / "q.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}

    # Settled entries + both vtt-only forms (inline + section) suppressed across ALL sources
    # (Orcus and Grazzt are also in merged.json, and both must be suppressed!)
    assert surfaces == {"Zalthir", "Philemon"}


def test_mark_vtt_only_tags_idempotently_and_preserves_file(tmp_path, capsys):
    campaign_dir = _init(tmp_path)
    reg_path = campaign_dir / "docs" / "entity_registry.yaml"
    reg_before = reg_path.read_text(encoding="utf-8")

    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)
    ka_path = notes_dir / "vtt_known_additions.md"
    ka_path.write_text(
        "# VTT known additions\n\n"
        "## Session 10\n"
        "- **Overbright** — Underdark slang\n"
        "- **Philemon** — possible NPC\n\n"
        "## VTT-only\n"
        "- **Surface Slang** — already in section\n",
        encoding="utf-8",
    )

    assert registry.main(["mark-vtt-only", str(campaign_dir), "Overbright"]) == 0
    content_after_first = ka_path.read_text(encoding="utf-8")
    assert "- **Overbright** — Underdark slang [vtt-only]\n" in content_after_first
    assert "- **Philemon** — possible NPC\n" in content_after_first
    assert reg_path.read_text(encoding="utf-8") == reg_before

    # Idempotent: calling again on inline-tagged or section-scoped entry does not duplicate tag
    assert registry.main(["mark-vtt-only", str(campaign_dir), "Overbright", "Surface Slang"]) == 0
    assert ka_path.read_text(encoding="utf-8") == content_after_first


def test_mark_vtt_only_refuses_missing_and_glossary_wrong_form(tmp_path, capsys):
    campaign_dir = _init(tmp_path)
    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)

    # Missing known_additions file
    assert registry.main(["mark-vtt-only", str(campaign_dir), "Overbright"]) == 1

    ka_path = notes_dir / "vtt_known_additions.md"
    ka_before = (
        "# VTT known additions\n\n"
        "- **Overbright** — Underdark slang\n"
        "- **Callan Strongbench** — ranger\n"
    )
    ka_path.write_text(ka_before, encoding="utf-8")
    (notes_dir / "vtt_transcription_corrections.md").write_text(
        "| Wrong | Right |\n|---|---|\n| Callan Strongbench | **Kalan Strongbranch** |\n",
        encoding="utf-8",
    )

    # All-or-nothing: one missing name prevents modifying Overbright
    assert registry.main(["mark-vtt-only", str(campaign_dir), "Overbright", "NoSuchName"]) == 1
    assert ka_path.read_text(encoding="utf-8") == ka_before

    # Glossary wrong-form is refused with canonical name in stderr
    capsys.readouterr()
    assert registry.main(["mark-vtt-only", str(campaign_dir), "Callan Strongbench"]) == 1
    err = capsys.readouterr().err
    assert "Kalan Strongbranch" in err
    assert ka_path.read_text(encoding="utf-8") == ka_before


# ── stale glossary wrong-forms in known_additions (064 US3) ──────────────────

def test_triage_candidates_flags_stale_glossary_wrong_forms_as_fix_at_source(tmp_path):
    campaign_dir = _init(tmp_path)
    # Register canonical target AND a stale-alias breach (Edge Case 4)
    _add(campaign_dir, "Kalan Strongbranch")
    _add(campaign_dir, "The Zhentarim", type_="faction", aliases=["Zentarim"])

    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "vtt_transcription_corrections.md").write_text(
        "# VTT transcription corrections\n\n"
        "| Wrong | Right |\n"
        "|---|---|\n"
        "| Callan Strongbench | **Kalan Strongbranch** |\n"
        "| Zentarim | **The Zhentarim** |\n"
        "| Ebum Mir | **Ebonmire** |\n",
        encoding="utf-8",
    )
    (notes_dir / "vtt_known_additions.md").write_text(
        "# VTT known additions\n\n"
        "- **Callan Strongbench** — ranger\n"
        "- **Zentarim** — stale polluted alias\n"
        "- **Ebum Mir** — marked vtt-only before glossary ruled it wrong [vtt-only]\n"
        "- **Philemon** — genuinely new\n",
        encoding="utf-8",
    )

    # Even with --min-count 3, all three stale glossary contradictions MUST surface
    out = tmp_path / "q.json"
    assert registry.main([
        "triage-candidates", str(campaign_dir), "--min-count", "3", "--out", str(out),
    ]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    by_surface = {c["surface"]: c for c in payload["candidates"]}

    # Normal 1-count candidate respects --min-count 3
    assert "Philemon" not in by_surface

    # All three stale glossary wrong-forms surface once each as fix_at_source
    assert len(payload["candidates"]) == 3
    callan = by_surface["Callan Strongbench"]
    assert callan["kind"] == "fix_at_source"
    assert callan["glossary_canonical"] == "Kalan Strongbranch"
    assert callan["glossary_source"] == "notes/vtt_transcription_corrections.md:5"
    assert callan["sources"] == ["notes/vtt_known_additions.md:3"]

    zent = by_surface["Zentarim"]
    assert zent["kind"] == "fix_at_source"
    assert zent["glossary_canonical"] == "The Zhentarim"
    assert zent["glossary_source"] == "notes/vtt_transcription_corrections.md:6"

    ebum = by_surface["Ebum Mir"]
    assert ebum["kind"] == "fix_at_source"
    assert ebum["glossary_canonical"] == "Ebonmire"
    assert ebum["glossary_source"] == "notes/vtt_transcription_corrections.md:7"


# ── known_additions real-world formatting in triage (064 US4) ────────────────

def test_triage_candidates_splits_slash_bold_unescapes_and_ignores_unbolded(tmp_path):
    campaign_dir = _init(tmp_path)
    _add(campaign_dir, "Miloites", type_="faction")

    notes_dir = campaign_dir / "notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "vtt_known_additions.md").write_text(
        "# VTT known additions\n\n"
        "- **Whistlerites / Miloites / Protanthians** — cult names\n"
        "- **Name A** / **Name B** — separate bold spans\n"
        r"- **Drow\'s Rest** — tavern" + "\n"
        "- Unbolded Entry — should be ignored\n",
        encoding="utf-8",
    )

    out = tmp_path / "q.json"
    assert registry.main(["triage-candidates", str(campaign_dir), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    surfaces = {c["surface"] for c in payload["candidates"]}

    # Miloites is already registered so dropped; remaining slash-variants + unescaped apostrophe surface whole
    assert surfaces == {"Whistlerites", "Protanthians", "Name A", "Name B", "Drow's Rest"}
    assert "Unbolded Entry" not in surfaces




