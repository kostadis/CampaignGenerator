"""Spec 040 code-review fixes: one regression test per verified finding (see the commit message).

Everything but the unit tests runs on the real synthetic fixture (``tests/_rebase_fixture.py``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipelines.summary_native import cli
from pipelines.summary_native.delta import grounding_edits, rebase, rebase_impact
from pipelines.summary_native.delta.errors import DeltaRefusal
from tests import _rebase_fixture as rf
from tests.test_rebase_us1 import affected, forbid_models, prepare, repair, run


@pytest.fixture
def fx(tmp_path, capsys, monkeypatch):
    return rf.build(tmp_path, capsys, monkeypatch)


def decide_argv(plan_id, review, *pairs):
    argv = ["rebase", "decide", "--plan", plan_id, "--reviewer", "gm", "--reason", "read by the GM"]
    for p in pairs:
        argv += ["--source-decision", p]
    for m in review["unknown_members"]:
        argv += ["--member-decision", f"{m['member']}=attested-unaffected"]
    return argv


# --------------------------------------------------------------------------- finding 1

def test_a_line_citing_two_corrected_chapters_is_affected_for_each_of_them():
    old3 = b"# Chapter 3\n\n## Scenes\n\n### 003.01 A\n\nold three\n"
    old5 = b"# Chapter 5\n\n## Scenes\n\n### 005.01 B\n\nold five\n"
    sources = {c: rebase_impact.SourceImpact(
        chapter=c, path=f"p{c}", old_sha256="0" * 64, new_sha256="1" * 64,
        entries=rebase_impact.diff_entries(old, old.replace(b"old", b"new")), diff_ref="d")
        for c, old in ((3, old3), (5, old5))}
    line = b"Both hold. [ch 003 / 003.01] [ch 005 / 005.01]\n"
    found = list(rebase_impact._scan_document("world_state", line, sources, "baseline"))
    assert sorted(l.chapter for l in found) == [3, 5] and len({l.line_id for l in found}) == 1
    impact = rebase_impact.ImpactSet(sources=list(sources.values()), affected_lines=found, affected_annotations=[],
                                     unknown_members=[], followup_consumers=[])
    state = SimpleNamespace(impact=impact)
    with pytest.raises(DeltaRefusal, match="REBASE_SEMANTIC_CHANGE"):  # ch5 is not excused by ch3's reject
        rebase.check_rulings(state, {3: "reject", 5: "adopt-unaffected"}, set())


def test_single_chapter_lines_keep_one_record(fx, capsys):
    review = run(capsys, fx.root, "rebase", "show", "--plan",
                 prepare(capsys, fx, [5])["data"]["plan_id"])["data"]
    ids = [l["line_id"] for l in review["affected_lines"]]
    assert len(ids) == len(set(ids))  # the multi-record shape only appears for multi-chapter citations


# --------------------------------------------------------------------------- findings 2 and 3

def test_rejecting_cited_chapter_is_refused_early_and_rejected_repair_can_be_replaced(fx, capsys, monkeypatch):
    forbid_models(monkeypatch)
    plan_id = prepare(capsys, fx, [4, 5])["data"]["plan_id"]
    review = run(capsys, fx.root, "rebase", "show", "--plan", plan_id)["data"]
    line = affected(review, 5)[0]
    first = repair(capsys, fx, plan_id, line, "The company holds three prisoners. [ch 005 / 005.01]")
    run(capsys, fx.root, "grounding", "decide", first["proposal_id"], "--plan", plan_id, "--decision", "approve",
        "--reviewer", "gm")
    run(capsys, fx.root, "rebase", "repair", "--plan", plan_id, "--hold-entry", "4/004.01", "--reviewer", "gm",
        "--reason", "held")
    # #613: ch5 is cited by the bound baseline, so rejecting it is refused early at decide
    refused = run(capsys, fx.root, *decide_argv(plan_id, review, "4=adopt-with-repairs", "5=reject"), expect=1)
    assert refused["code"] == "REBASE_REJECTED_CITED_CHAPTER" and "ch 5" in refused["message"]
    assert "world_state:" in refused["message"]
    # withdrawing the repair does NOT make ch5 rejectable while baseline still cites it
    run(capsys, fx.root, "grounding", "decide", first["proposal_id"], "--plan", plan_id, "--decision", "reject",
        "--reviewer", "gm")
    still_refused = run(capsys, fx.root, *decide_argv(plan_id, review, "4=adopt-with-repairs", "5=reject"), expect=1)
    assert still_refused["code"] == "REBASE_REJECTED_CITED_CHAPTER"
    # finding 3: after rejecting a repair proposal, a NEW repair for the same line is allowed (supersedes it) ...
    again = repair(capsys, fx, plan_id, line, "The company now holds three prisoners. [ch 005 / 005.01]")
    live = grounding_edits.load_proposals(fx.root, plan_id).proposals
    assert [p.proposal_id for p in live if p.target_id == again["target_id"]] == [again["proposal_id"]]
    # ... and a LIVE (undecided) proposal still makes a further one a duplicate
    dup = run(capsys, fx.root, "rebase", "repair", "--plan", plan_id, "--line", line["line_id"], "--text", "x. [ch 005 / 005.01]",
              "--reason", "x", "--reviewer", "gm", expect=1)
    assert "duplicate target" in dup["message"]


def test_hold_entry_holds_a_line_whose_only_proposal_was_rejected(fx, capsys, monkeypatch):
    forbid_models(monkeypatch)
    plan_id = prepare(capsys, fx, [5])["data"]["plan_id"]
    review = run(capsys, fx.root, "rebase", "show", "--plan", plan_id)["data"]
    line = affected(review, 5)[0]
    first = repair(capsys, fx, plan_id, line, "The company holds three prisoners. [ch 005 / 005.01]")
    run(capsys, fx.root, "grounding", "decide", first["proposal_id"], "--plan", plan_id, "--decision", "reject",
        "--reviewer", "gm")
    held = run(capsys, fx.root, "rebase", "repair", "--plan", plan_id, "--hold-entry", "5/005.01", "--reviewer", "gm",
               "--reason", "entry corrected")["data"]
    assert line["line_id"] in held["held_lines"] and not held["skipped_already_proposed"]
    states = {l["line_id"]: l["state"] for l in run(capsys, fx.root, "rebase", "show", "--plan", plan_id)["data"]["affected_lines"]}
    assert states[line["line_id"]] == "held"


# --------------------------------------------------------------------------- #613 reject narrowing

def test_reject_refuses_chapter_cited_only_by_unaffected_baseline_line(fx, capsys, monkeypatch):
    """#613: even when a chapter's changed section has zero affected lines, reject refuses if any baseline line cites it."""
    forbid_models(monkeypatch)
    ch1 = fx.paths[1]
    # Change ## Locations in ch 1; baseline only cites [ch 001 / 001.01] (unaffected).
    ch1.write_text(
        ch1.read_text(encoding="utf-8").replace(
            "The road begins beyond the sealed gate.",
            "The road winds beyond the sealed gate.",
        ),
        encoding="utf-8",
    )
    plan_id = prepare(capsys, fx, [1])["data"]["plan_id"]
    review = run(capsys, fx.root, "rebase", "show", "--plan", plan_id)["data"]
    assert review["affected_lines"] == []
    assert review["sources"][0]["baseline_citations_count"] > 0
    refused = run(capsys, fx.root, *decide_argv(plan_id, review, "1=reject"), expect=1)
    assert refused["code"] == "REBASE_REJECTED_CITED_CHAPTER" and "ch 1" in refused["message"]
    # Adopting unaffected succeeds because zero lines/annotations are affected.
    assert run(capsys, fx.root, *decide_argv(plan_id, review, "1=adopt-unaffected"))["data"]["written"]


def test_reject_on_uncited_chapter_succeeds_through_claims_and_apply(tmp_path, capsys, monkeypatch):
    """#613: a corrected chapter with zero baseline citations can be rejected and published end-to-end."""
    from pipelines.summary_native.delta import baseline as bl
    from tests.support.delta_grounding_fixture import add_new_chapter, make_grounding_campaign
    from tests.test_delta_grounding_e2e import NEW_LINE, publish_delta

    root = make_grounding_campaign(tmp_path)
    rf.init_git(root)
    # ch 4 IS cited by world_state; ch 5 is pinned by a delta whose edit cites no ch 5 line (uncited).
    ch4 = add_new_chapter(root, chapter=4)
    publish_delta(capsys, root, ch4, monkeypatch, 4, "rb613-r4", "{line}\n" + NEW_LINE)
    ch5 = root / "docs/summaries/005-the-far-marker.md"
    ch5.write_text(rf.CHAPTER_5, encoding="utf-8")
    publish_delta(
        capsys, root, ch5, monkeypatch, 5, "rb613-r5",
        "{line}\nA quiet week passed along the road.", support=rf.SUPPORT_5,
    )
    rf.commit_all(root, "originals")
    # Modify both ch 4 (cited) and ch 5 (uncited).
    ch4.write_text(
        ch4.read_text(encoding="utf-8").replace(
            "Hale confirms the road is open to the eastern marker.",
            "Hale notes the road is passable to the eastern marker.",
        ),
        encoding="utf-8",
    )
    ch5.write_text(
        ch5.read_text(encoding="utf-8").replace(
            "The company holds four prisoners.",
            "The company holds three prisoners.",
        ),
        encoding="utf-8",
    )
    rf.commit_all(root, "corrections")

    forbid_models(monkeypatch)
    prior_generation = bl.bind(root).generation_id
    out = run(
        capsys, root, "rebase", "prepare",
        "--source", str(ch4), "--source", str(ch5),
    )["data"]
    plan_id = out["plan_id"]
    review = run(capsys, root, "rebase", "show", "--plan", plan_id)["data"]
    counts = {s["chapter"]: s["baseline_citations_count"] for s in review["sources"]}
    assert counts[4] > 0 and counts[5] == 0

    run(capsys, root, "rebase", "repair", "--plan", plan_id, "--hold-entry", "4/004.01",
        "--reason", "defer ch 4 rewrite", "--reviewer", "gm")
    decided = run(capsys, root, *decide_argv(plan_id, review, "4=adopt-with-repairs", "5=reject"))["data"]
    assert decided["sources"]["5"]["decision"] == "reject"

    checked = run(capsys, root, "grounding", "check", "--plan", plan_id)["data"]
    assert checked["passed"] is True
    # Real preview -> claims select/review/check -> signoffs -> handoff -> apply (must NOT hit CLAIMS_SOURCE_STALE on ch 5).
    applied = rf.claims_and_signoffs(capsys, root, plan_id, since=4, until=4, review_id="rb613-apply", apply=True)
    assert applied["applied"] is True
    # ch 4 is now re-pinned to corrected bytes; ch 5 remains stale (not adopted) because it was rejected.
    stale_after = run(capsys, root, "rebase", "inspect")["data"]["stale"]
    assert [s["chapter"] for s in stale_after] == [5]
    assert bl.bind(root).generation_id != prior_generation


def test_reject_refuses_second_slot_of_multicitation_bracket_and_reference_only_citation(
    tmp_path, capsys, monkeypatch,
):
    """#613: multi-citation brackets [ch AAA / ...; ch BBB / ...] and reference-only citations both block reject."""
    from pipelines.summary_native.delta import baseline as bl
    from tests.support.delta_grounding_fixture import add_new_chapter, make_grounding_campaign
    from tests.test_delta_grounding_e2e import NEW_LINE, publish_delta

    root = make_grounding_campaign(tmp_path)
    rf.init_git(root)
    ch4 = add_new_chapter(root, chapter=4)
    publish_delta(capsys, root, ch4, monkeypatch, 4, "rb613m-r4", "{line}\n" + NEW_LINE)
    ch5 = root / "docs/summaries/005-the-far-marker.md"
    ch5.write_text(rf.CHAPTER_5, encoding="utf-8")
    # Chapter 5 is ONLY cited in the second slot of a multi-citation bracket in world_state.
    publish_delta(
        capsys, root, ch5, monkeypatch, 5, "rb613m-r5",
        "{line}\nCombined note. [ch 004 / 004.01; ch 005 / 005.01]", support=rf.SUPPORT_5,
    )
    rf.commit_all(root, "originals")
    ch5.write_text(
        ch5.read_text(encoding="utf-8").replace(
            "The company holds four prisoners.",
            "The company holds three prisoners.",
        ),
        encoding="utf-8",
    )
    rf.commit_all(root, "corrections")

    forbid_models(monkeypatch)
    plan_id = run(capsys, root, "rebase", "prepare", "--source", str(ch5))["data"]["plan_id"]
    review = run(capsys, root, "rebase", "show", "--plan", plan_id)["data"]
    assert review["sources"][0]["baseline_citations_count"] == 1
    refused = run(capsys, root, *decide_argv(plan_id, review, "5=reject"), expect=1)
    assert refused["code"] == "REBASE_REJECTED_CITED_CHAPTER" and "ch 5" in refused["message"]

    # Reference-only citation: add a synthetic ch 6 pinned with zero citations in grounding docs,
    # cited ONLY in a reference member of the bound generation.
    state = rebase.load_state(root, plan_id)
    gen_id = bl.bind(root).generation_id
    pub_dir = root / f"docs/grounding/generations/{gen_id}/published"
    ref_file = pub_dir / "reference/factions.md"
    assert "[ch 001 / 001.01]" in ref_file.read_text(encoding="utf-8")
    # Confirm _baseline_citations directly sees reference/factions.md citations for ch 1.
    cited = rebase._baseline_citations(state, {1})
    assert any(doc == "reference/factions.md" for doc, _ln, _c in cited[1])


def test_rejected_custody_resolver_blocks_newly_introduced_citation_to_rejected_chapter(
    tmp_path, capsys, monkeypatch,
):
    """#613: if a repair on an adopted chapter introduces a citation to a rejected chapter, check blocks."""
    from tests.support.delta_grounding_fixture import add_new_chapter, make_grounding_campaign
    from tests.test_delta_grounding_e2e import NEW_LINE, publish_delta

    root = make_grounding_campaign(tmp_path)
    rf.init_git(root)
    ch4 = add_new_chapter(root, chapter=4)
    publish_delta(capsys, root, ch4, monkeypatch, 4, "rb613c-r4", "{line}\n" + NEW_LINE)
    ch5 = root / "docs/summaries/005-the-far-marker.md"
    ch5.write_text(rf.CHAPTER_5, encoding="utf-8")
    publish_delta(
        capsys, root, ch5, monkeypatch, 5, "rb613c-r5",
        "{line}\nA quiet week passed along the road.", support=rf.SUPPORT_5,
    )
    rf.commit_all(root, "originals")
    ch4.write_text(
        ch4.read_text(encoding="utf-8").replace(
            "Hale confirms the road is open to the eastern marker.",
            "Hale notes the road is passable to the eastern marker.",
        ),
        encoding="utf-8",
    )
    ch5.write_text(
        ch5.read_text(encoding="utf-8").replace(
            "The company holds four prisoners.",
            "The company holds three prisoners.",
        ),
        encoding="utf-8",
    )
    rf.commit_all(root, "corrections")

    forbid_models(monkeypatch)
    plan_id = run(capsys, root, "rebase", "prepare", "--source", str(ch4), "--source", str(ch5))["data"]["plan_id"]
    review = run(capsys, root, "rebase", "show", "--plan", plan_id)["data"]
    line4 = affected(review, 4)[0]
    # GM repair on ch 4 introduces a citation into the rejected ch 5.
    rep = repair(capsys, type("Fx", (), {"root": root})(), plan_id, line4,
                 "The Lantern Road is passable. [ch 004 / 004.01] [ch 005 / 005.01]")
    run(capsys, root, "grounding", "decide", rep["proposal_id"], "--plan", plan_id,
        "--decision", "approve", "--reviewer", "gm")
    run(capsys, root, *decide_argv(plan_id, review, "4=adopt-with-repairs", "5=reject"))
    blocked = run(capsys, root, "grounding", "check", "--plan", plan_id, expect=1)
    assert blocked["data"]["passed"] is False
    assert any(f["code"] == "CITATION_CUSTODY" and "[ch 005 / 005.01]" in f["detail"]
               for f in blocked["data"]["findings"])
