"""The provenance-only extraction gate (spec 060, #748).

Extraction keeps a note when its citations are valid, its quotations are verbatim, its row is well
formed, it has at least one support line, and every support excerpt is *located* at its cited target.
Whether the excerpt means what the note says is not decided here. A chunk that keeps nothing is a
failed chunk. No test here reaches a backend."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from pipelines.summary_native import extract, notes
from tests.conftest_state import extract_args, fake_models, notes_dir, range_dir, run_cli, state_campaign


@pytest.fixture
def camp(tmp_path):
    return state_campaign(tmp_path)


@pytest.fixture
def fm(monkeypatch):
    return fake_models(monkeypatch)


def _raw(**sections: str) -> str:
    names = {"Events": "## Events", "Concluded": "## Concluded", "Threads": "## Threads",
             "Status": "## NPC Status", "World": "## World", "Party": "## Party"}
    return "\n\n".join(f"{names[k]}\n{v}" for k, v in sections.items()) + "\n"


def _chapter(*scene_texts: str, number: int = 2) -> notes.Chapter:
    body = "".join(f"### {number:03d}.{k:02d} Scene {k}\n\n{t}\n\n" for k, t in enumerate(scene_texts, 1))
    return notes.Chapter(number, Path(f"{number:03d}-x.md"), f"# Chapter {number}\n\n## Scenes\n\n{body}",
                         {f"{number:03d}.{k:02d}" for k in range(1, len(scene_texts) + 1)})


def _support(assertion, excerpt=None, target="002.01", **extra):
    return "  @support " + json.dumps({"assertion": assertion, "chapter": 2, "target": target,
                                       "excerpt": assertion if excerpt is None else excerpt, **extra})


# ── notes.locate_excerpt ────────────────────────────────────────────────────


class TestLocateExcerpt:
    def test_an_exact_match_is_located(self):
        found = notes.locate_excerpt("Mira opens the gate. Ren waits.", "Ren waits.")
        assert (found.start, found.end, found.excerpt) == (21, 31, "Ren waits.")

    @pytest.mark.parametrize("source,excerpt", [
        ("Mira says “Open the gate” softly.", 'Mira says "Open the gate" softly.'),
        ("Ren’s gate opens.", "Ren's gate opens."),
        ('He says "go" now.', "He says “go” now."),
    ])
    def test_quotation_marks_and_apostrophes_fold(self, source, excerpt):
        found = notes.locate_excerpt(source, excerpt)
        assert found.excerpt == source and (found.start, found.end) == (0, len(source))

    def test_the_stored_excerpt_is_the_sources_slice_with_its_offset(self):
        context = "Prelude. Mira says “Open the gate” softly. Coda."
        found = notes.locate_excerpt(context, 'Mira says "Open the gate" softly.')
        assert context[found.start:found.end] == found.excerpt == "Mira says “Open the gate” softly."
        assert found.start == context.index("Mira says")

    def test_an_offset_that_matches_and_one_that_does_not(self):
        context = "Mira opens. Mira opens."
        assert notes.locate_excerpt(context, "Mira opens.", 12).start == 12
        assert notes.locate_excerpt(context, "Mira opens.", 5) == "verbatim excerpt does not occur at the cited target"
        assert notes.locate_excerpt("Say “go”.", 'Say "go".', 0).excerpt == "Say “go”."
        assert isinstance(notes.locate_excerpt(context, "Mira opens.", 400), str)

    def test_an_exact_match_is_preferred_over_a_folded_one(self):
        context = 'He said "go" first and “go” later.'
        found = notes.locate_excerpt(context, '"go"')
        assert found.start == context.index('"go"') and found.excerpt == '"go"'

    def test_ambiguous_exact(self):
        assert notes.locate_excerpt("Mira leaves. Mira leaves.", "Mira leaves.") == \
            "ambiguous excerpt (exact); include its source offset"

    def test_ambiguous_only_after_folding(self):
        assert notes.locate_excerpt("He said “go” and ‘go’ again.", "‘go’ and").start == 8  # once: not ambiguous
        assert notes.locate_excerpt("Say “go”, then \"go\".", "‘go’") == \
            "ambiguous excerpt (after folding quotation marks); include its source offset"

    @pytest.mark.parametrize("excerpt", [
        "mira opens the gate.",          # case
        "Mira  opens the gate.",         # whitespace
        "Mira *opens* the gate.",        # emphasis
        "Mira ... the gate.",            # elision
    ])
    def test_case_whitespace_emphasis_and_elisions_are_still_not_found(self, excerpt):
        assert notes.locate_excerpt("Mira opens the gate.", excerpt) == \
            "verbatim excerpt does not occur at the cited target"


# ── notes._check_support, through check_chunk ───────────────────────────────


class TestProvenanceOnly:
    def test_a_note_whose_wording_differs_from_its_excerpt_is_kept(self):
        raw = _raw(Events="- Ilvara closes the door. [ch 002 / 002.01]\n" + _support("Ilvara closes the door", "Mira opens the gate."))
        cc = notes.check_chunk(raw, [_chapter("Mira opens the gate.")])
        assert not cc.drops and len(cc.notes) == 1
        assert cc.notes[0].support[0].excerpt == "Mira opens the gate."

    def test_a_note_with_no_support_line_is_dropped(self):
        cc = notes.check_chunk(_raw(Events="- Mira opens the gate. [ch 002 / 002.01]"), [_chapter("Mira opens the gate.")])
        assert not cc.notes and cc.drops[0].reason.endswith(": missing support attachment")

    def test_an_excerpt_found_only_in_another_target_is_dropped_naming_it(self):
        chapter = _chapter("Mira leaves.", "Mira opens the gate.")
        raw = _raw(Events="- Mira opens the gate. [ch 002 / 002.01]\n" + _support("Mira opens the gate"))
        cc = notes.check_chunk(raw, [chapter])
        assert not cc.notes
        assert cc.drops[0].reason.endswith("does not occur at the cited target; found at [ch 002 / 002.02]")

    def test_found_at_names_at_most_three_targets(self):
        chapter = _chapter("Mira leaves.", *["Mira opens the gate."] * 5)
        raw = _raw(Events="- Mira opens the gate. [ch 002 / 002.01]\n" + _support("Mira opens the gate"))
        reason = notes.check_chunk(raw, [chapter]).drops[0].reason
        assert reason.count("[ch 002 / 002.0") == 1 + 3  # the cited target in the anchor, then three found
        assert "found at [ch 002 / 002.02], [ch 002 / 002.03], [ch 002 / 002.04]" in reason

    def test_a_miss_that_is_nowhere_has_no_found_at(self):
        raw = _raw(Events="- Mira opens the gate. [ch 002 / 002.01]\n" + _support("Mira opens the gate"))
        reason = notes.check_chunk(raw, [_chapter("Mira leaves.")]).drops[0].reason
        assert "found at" not in reason

    def test_stored_excerpt_is_the_sources_text_not_the_models(self):
        source = "Mira says “Open the gate” softly."
        raw = _raw(Events="- Mira speaks. [ch 002 / 002.01]\n" + _support("Mira speaks", 'Mira says "Open the gate" softly.'))
        chapter = _chapter(source)
        cc = notes.check_chunk(raw, [chapter])
        assert not cc.drops
        ref = cc.notes[0].support[0]
        scene = notes.target_text(chapter, "002.01")
        assert ref.excerpt == source and scene[ref.offset:ref.offset + len(ref.excerpt)] == source

    def test_ambiguous_exact_and_folded_messages_reach_the_drop(self):
        raw = _raw(Events="- Mira leaves. [ch 002 / 002.01]\n" + _support("Mira leaves", "Mira leaves."))
        assert "ambiguous excerpt (exact); include its source offset" in \
            notes.check_chunk(raw, [_chapter("Mira leaves. Mira leaves.")]).drops[0].reason
        raw = _raw(Events="- Say go. [ch 002 / 002.01]\n" + _support("Say go", "‘go’"))
        assert "ambiguous excerpt (after folding quotation marks); include its source offset" in \
            notes.check_chunk(raw, [_chapter("Say “go”, then \"go\".")]).drops[0].reason

    def test_no_material_assertion_is_still_a_drop(self):
        cc = notes.check_chunk(_raw(Events="- [ch 002 / 002.01]\n" + _support("Mira leaves")), [_chapter("Mira leaves.")])
        assert not cc.notes and "no material assertion" in cc.drops[0].reason

    def test_a_status_row_with_no_values_must_name_its_npc_in_the_excerpt(self):
        row = "- Kalan | Unknown | — | — [ch 002 / 002.01]\n"
        chapter = _chapter("Kalan waits at the stair. Ren leaves.")
        unnamed = notes.check_chunk(_raw(Status=row + _support("Kalan", "Ren leaves.")), [chapter])
        assert not unnamed.notes and "does not mention this NPC" in unnamed.drops[0].reason
        named = notes.check_chunk(_raw(Status=row + _support("Kalan", "Kalan waits at the stair.")), [chapter])
        assert len(named.notes) == 1 and not named.drops

    def test_nested_bullets_and_unsupported_meaning_are_decided_elsewhere(self):
        # A claim the old comparison rejected ("opens" vs "tried to open") is now kept: meaning is the
        # reviewer's question (#749), not the extractor's.
        raw = _raw(Events="- Mira opens the gate. [ch 002 / 002.01]\n" + _support("Mira opens the gate", "Mira tried to open the gate."))
        assert notes.check_chunk(raw, [_chapter("Mira tried to open the gate.")]).notes
        nested = notes.check_chunk(_raw(Events="  - Mira opens the gate. [ch 002 / 002.01]"), [_chapter("x")])
        assert nested.drops[0].reason == notes.NESTED_BULLET


# ── nothing kept ────────────────────────────────────────────────────────────


class TestNothingKept:
    def test_nothing_kept_names_the_three_most_common_reasons_with_counts(self):
        lines = "\n".join(f"- Claim {n}. [ch 002 / 002.01]\n" + _support(f"Claim {n}", "absent text") for n in range(4))
        lines += "\n- Bare claim. [ch 002 / 002.01]"
        cc = notes.check_chunk(_raw(Events=lines), [_chapter("Mira leaves.")])
        problem = cc.nothing_kept()
        assert problem.startswith("none of the 5 candidate notes could be kept")
        assert "verbatim excerpt does not occur at the cited target (4)" in problem
        assert "missing support attachment (1)" in problem

    def test_a_chunk_with_no_candidates_is_not_a_problem(self):
        cc = notes.check_chunk(_raw(Events="- (none)", Concluded="- (none)"), [_chapter("x")])
        assert cc.nothing_kept() is None

    def test_a_chunk_that_kept_something_is_not_a_problem(self):
        raw = _raw(Events="- Mira leaves. [ch 002 / 002.01]\n" + _support("Mira leaves") + "\n- Bad. [ch 002 / 002.01]")
        cc = notes.check_chunk(raw, [_chapter("Mira leaves.")])
        assert cc.drops and cc.nothing_kept() is None

    def test_orphan_attachments_alone_are_not_candidates(self):
        cc = notes.check_chunk(_raw(Events=_support("Mira leaves")), [_chapter("Mira leaves.")])
        assert cc.drops and cc.nothing_kept() is None


def _bogus_excerpts(fm, target_range):
    """An extraction whose every excerpt for ``target_range`` is invented, so nothing can be kept."""
    def render(client, system, user, model, max_tokens):
        raw = fm.extract_render(client, system, user, model, max_tokens)
        if f"CHAPTERS IN THIS CHUNK: {target_range}" in user:
            return re.sub(r'"excerpt":"[^"]*"', '"excerpt":"an invented excerpt"', raw)
        return raw
    return render


def _all_none(fm, target_range):
    def render(client, system, user, model, max_tokens):
        raw = fm.extract_render(client, system, user, model, max_tokens)
        if f"CHAPTERS IN THIS CHUNK: {target_range}" in user:
            return "".join(f"## {h}\n- (none)\n\n" for h in ("Events", "Concluded", "Threads", "NPC Status", "World", "Party"))
        return raw
    return render


def test_nothing_kept_fresh_chunk_retries_once_with_the_nudge_then_fails(camp, fm, monkeypatch):
    monkeypatch.setattr(extract, "render_part", _bogus_excerpts(fm, "004-004"))
    rc, _, err = run_cli(extract_args(camp))
    assert rc == extract.EXIT_INCOMPLETE, err
    calls = [c for c in fm.extract_calls if c["range"] == "004-004"]
    assert len(calls) == 2
    nudge = ("Retry: none of the previous output's notes could be kept. Each support excerpt must be copied "
             "exactly from the scene or section the note cites, and every note needs one.")
    assert nudge in calls[1]["user"] and nudge not in calls[0]["user"]
    nd = notes_dir(camp)
    assert not (nd / "chunk03.004-004.checked.json").exists() and (nd / "chunk03.004-004.out.md").exists()
    report = (nd / "drops.md").read_text()
    assert "## Failed chunks (nothing could be kept)" in report
    assert "004-004: none of the" in report and "verbatim excerpt does not occur at the cited target" in report
    raw = (nd / "chunk03.004-004.out.md").read_text()
    for candidate in re.findall(r"^- (.+?) \[ch 004", raw, re.M):  # every candidate is listed
        assert candidate in report, candidate


def test_nothing_kept_an_all_none_chunk_is_fine(camp, fm, monkeypatch):
    monkeypatch.setattr(extract, "render_part", _all_none(fm, "004-004"))
    rc, _, err = run_cli(extract_args(camp))
    assert rc == 0, err
    assert len([c for c in fm.extract_calls if c["range"] == "004-004"]) == 1


def _poison_cached(camp, stem="chunk03.004-004"):
    f = notes_dir(camp) / f"{stem}.out.md"
    f.write_text(re.sub(r'"excerpt":"[^"]*"', '"excerpt":"an invented excerpt"', f.read_text()))


def test_nothing_kept_cached_chunk_is_reported_by_dump_only_with_zero_calls(camp, fm):
    assert run_cli(extract_args(camp))[0] == 0
    _poison_cached(camp)
    fm.extract_calls.clear()
    rc, out, err = run_cli(extract_args(camp, "--dump-only"))
    assert rc == extract.EXIT_INCOMPLETE and not fm.extract_calls
    assert "004-004" in err and "INCOMPLETE" in err and "none of the" in err
    assert "no model call" in out
    nd = notes_dir(camp)
    assert not (nd / "chunk03.004-004.checked.json").exists()
    assert json.loads((nd / "manifest.json").read_text())["complete"] is False


def test_nothing_kept_cached_chunk_is_never_reused_and_a_rerun_calls_only_that_chunk(camp, fm):
    assert run_cli(extract_args(camp))[0] == 0
    _poison_cached(camp)
    fm.extract_calls.clear()
    rc, _, err = run_cli(extract_args(camp))  # reported like an incomplete cached chunk: no call
    assert rc == extract.EXIT_INCOMPLETE and not fm.extract_calls and "cached INCOMPLETE" in err
    rc, _, err = run_cli(extract_args(camp))  # the next run extracts that chunk, and only that chunk
    assert rc == 0, err
    assert [c["range"] for c in fm.extract_calls] == ["004-004"]


# ── check revision ──────────────────────────────────────────────────────────


def test_check_revision_is_stamped_in_checked_json_and_the_manifest(camp, fm):
    assert notes.CHECK_REVISION == 4 and notes.SUPPORT_REVISION == 3
    assert run_cli(extract_args(camp))[0] == 0
    nd = notes_dir(camp)
    manifest = json.loads((nd / "manifest.json").read_text())
    assert manifest["check_revision"] == 4 and manifest["support_revision"] == 3
    assert [c["check_revision"] for c in manifest["chunks"]] == [4] * 4
    for checked in nd.glob("*.checked.json"):
        assert json.loads(checked.read_text())["check_revision"] == 4


def test_check_revision_is_not_part_of_the_cache_key(camp, fm):
    assert run_cli(extract_args(camp))[0] == 0
    keys = [json.loads(p.read_text())["cache_key"] for p in sorted(notes_dir(camp).glob("*.checked.json"))]
    # Re-checking under a new revision must not change a key (a model call is keyed by what it was asked).
    import inspect
    assert "check_revision" not in inspect.signature(notes.cache_key).parameters
    assert len(set(keys)) == 4


def test_a_missing_or_old_check_revision_is_refused_naming_the_dump_only_command(camp, fm):
    assert run_cli(extract_args(camp))[0] == 0
    nd = notes_dir(camp)
    target = nd / "chunk02.003-003.checked.json"
    for edit in (lambda d: d.pop("check_revision"), lambda d: d.update(check_revision=3)):
        data = json.loads(target.read_text())
        edit(data)
        target.write_text(json.dumps(data))
        with pytest.raises(notes.NotesIncomplete) as err:
            notes.load_checked(range_dir(camp))
        assert "summary_native extract --since 2 --until 5 --dump-only" in str(err.value)
        assert "003-003" in str(err.value)


def test_dump_only_rechecks_revision_3_output_with_no_call_and_restores_the_stamp(camp, fm):
    assert run_cli(extract_args(camp))[0] == 0
    nd = notes_dir(camp)
    for p in nd.glob("*.checked.json"):  # what a pre-feature range looks like on disk
        data = json.loads(p.read_text())
        data.pop("check_revision")
        p.write_text(json.dumps(data))
    manifest = json.loads((nd / "manifest.json").read_text())
    manifest.pop("check_revision")
    for c in manifest["chunks"]:
        c.pop("check_revision")
    (nd / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(notes.NotesIncomplete):
        notes.load_checked(range_dir(camp))
    fm.extract_calls.clear()
    rc, out, err = run_cli(extract_args(camp, "--dump-only"))
    assert rc == 0, err
    assert not fm.extract_calls and "no model call" in out
    _, results = notes.load_checked(range_dir(camp))
    assert {r.check_revision for r in results} == {4}
    assert json.loads((nd / "manifest.json").read_text())["check_revision"] == 4


def test_a_legacy_chunk_with_no_support_revision_is_still_accepted(camp, fm):
    assert run_cli(extract_args(camp))[0] == 0
    nd = notes_dir(camp)
    p = nd / "chunk01.002-002.checked.json"
    data = json.loads(p.read_text())
    for key in ("support_revision", "check_revision"):
        data.pop(key)
    for note in data["notes"]:
        note.pop("support", None)
    p.write_text(json.dumps(data))
    manifest = json.loads((nd / "manifest.json").read_text())
    for key in ("support_revision", "check_revision"):
        manifest["chunks"][0].pop(key)
    (nd / "manifest.json").write_text(json.dumps(manifest))
    _, results = notes.load_checked(range_dir(camp))
    assert results[0].support_revision is None and results[0].check_revision is None


def test_kept_is_reported_as_located_not_reviewed(camp, fm):
    rc, out, err = run_cli(extract_args(camp))
    assert rc == 0, err
    assert re.search(r"kept \d+ \(located, not reviewed\), dropped \d+", out)
    assert "note-review" not in out + err
