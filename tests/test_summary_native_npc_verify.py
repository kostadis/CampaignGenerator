"""``npc-verify``: the mechanical trust report (spec 032 T027, research R10, FR-024)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipelines.summary_native import npc_draft, npc_verify, synth
from tests.conftest_npc import SINCE, UNTIL, npc_campaign, run_cli

EVIDENCE = """---
subject: Jimjar
---

# NPC — Jimjar

## Chapter 002

### Entry — Jimjar
- Source: x.md (line 1)

A deep gnome who says, "I don't know a way out."

### Scene 002.01 — Out of the Pens (mentioned)
- Source: x.md (line 7)

Jimjar whispered, "Follow me and stay low." The party followed.

### Moment (mentioned)
- Source: x.md (line 25)
- Scene: none

> "Keep your voices down, the walls listen."
> — Jimjar

## Chapter 003

### Scene 003.01 — Down the Stair (mentioned)
- Source: x.md (line 7)

Jimjar scouted the stair. He kept watch for the patrol.

## Chapter 006

### Scene 006.02 — The Last Camp (mentioned)
- Source: x.md (line 15)

Jimjar kept the first watch.
"""

CORPUS = npc_verify.CorpusIndex(
    frozenset({2, 3, 4, 5, 6}), frozenset({"002.01", "003.01", "004.01", "005.01", "006.02"})
)
MANUAL = ["Jimjar is a deep gnome."]

CLEAN = """<!-- summary_native npc draft | npc: Jimjar -->
---
subject: Jimjar
chapters: [2, 3, 6]
---

## Identity

A deep gnome. [ch 002 / entry] [manual 1]

## Personality and Motivations

Watchful. [ch 003 / 003.01]

## History with the Party

- Guides the party out of the pens. [ch 002 / 002.01]
- Keeps the first watch. [ch 006 / 006.02]

## Last Observed State

As of chapter 006 he kept the first watch. [ch 006 / 006.02]

## Relationships

- Travels with Eldeth. [ch 002 / 002.01]

## Notable Quotes

> "Keep your voices down, the walls listen." — Jimjar [ch 002 / moment]

> "Follow me and stay low." — Jimjar [ch 002 / 002.01]

## Arc-Score Candidates

- Candidate: he leads. [ch 002 / 002.01]
"""


def check(draft=CLEAN, manual=MANUAL, summaries="", evidence=EVIDENCE):
    return npc_verify.verify(draft, evidence, CORPUS, summaries, manual)


def codes(r):
    return [f.code for f in r.failures]


def test_a_clean_draft_passes_with_totals():
    r = check()
    assert r.passed and r.verdict == "pass" and not r.failures
    assert r.totals["quotes"] == 2 and r.totals["quotes_by_source"] == {"moment": 1, "scene": 1}
    assert r.totals["citations"] == r.totals["citations_valid"] == 9
    assert r.totals["manual_edits"] == 1 and r.counts["invalid"] == 0


def test_invalid_scene_id_absent_from_the_corpus():
    r = check(CLEAN.replace("[ch 002 / 002.01]\n- Keeps", "[ch 002 / 002.99]\n- Keeps"))
    f = [x for x in r.failures if x.code == "invalid"]
    assert len(f) == 1 and f[0].text == "[ch 002 / 002.99]" and f[0].line == 17 and not r.passed


def test_a_scene_whose_chapter_part_differs_is_invalid():
    assert "invalid" in codes(check(CLEAN.replace("[ch 003 / 003.01]", "[ch 002 / 003.01]")))


def test_outside_evidence_is_a_real_scene_not_in_this_npcs_pack():
    r = check(CLEAN.replace("[ch 003 / 003.01]", "[ch 005 / 005.01]"))
    assert codes(r) == ["outside-evidence"] and not r.passed


def test_not_found_quote_one_changed_character():
    r = check(CLEAN.replace("walls listen.", "walls listens."))
    assert codes(r) == ["not-found"]


def test_typography_normalised_is_an_advisory_and_the_verdict_stays_pass():
    r = check(CLEAN.replace('"Follow me and stay low."', '"Follow me and stay low’."').replace("stay low’.", "stay low."))
    assert r.passed
    ev = EVIDENCE.replace("Follow me and stay low.", "Don't follow me.")
    d = CLEAN.replace("Follow me and stay low.", "Don’t follow me.")
    r = check(d, evidence=ev)
    assert r.passed and r.counts["typography-normalised"] == 1
    assert [a.code for a in r.advisories] == ["typography-normalised"]


def test_a_quote_from_a_scene_body_or_entry_is_accepted_with_its_source():
    d = CLEAN.replace('> "Follow me and stay low." — Jimjar [ch 002 / 002.01]',
                      '> "I don\'t know a way out." — Jimjar [ch 002 / entry]\n\n> "Follow me and stay low." — Jimjar [ch 002 / 002.01]')
    r = check(d)
    assert r.passed and r.totals["quotes_by_source"] == {"entry": 1, "moment": 1, "scene": 1}


def test_there_is_no_not_from_moment_status():
    assert "not-from-moment" not in npc_verify.FAIL_CODES
    assert "not-from-moment" not in json.dumps(check().to_dict())


def test_a_quote_cited_to_the_wrong_item_is_a_citation_mismatch():
    r = check(CLEAN.replace('walls listen." — Jimjar [ch 002 / moment]', 'walls listen." — Jimjar [ch 002 / 002.01]'))
    assert codes(r) == ["citation-mismatch"]
    assert "uncited" not in codes(r)
    r = check(CLEAN.replace(' — Jimjar [ch 002 / moment]', ' — Jimjar'))
    assert codes(r) == ["citation-mismatch"]


def test_a_quoted_span_elsewhere_must_be_verbatim_too():
    r = check(CLEAN.replace("Watchful.", 'He said "nothing like this".'))
    assert codes(r) == ["not-found"]
    assert check(CLEAN.replace("Watchful.", 'He whispered "Follow me and stay low."')).passed


def test_a_quote_found_only_in_the_summaries_says_so():
    r = check(CLEAN.replace("Keep your voices down, the walls listen.", "the walls are thin."), summaries='x "the walls are thin." y')
    assert codes(r) == ["not-found"] and "summaries" in r.failures[0].detail


def test_placeholder_speaker_fails_verification():
    """#634: a placeholder attribution is a failing finding, not an advisory."""
    r = check(CLEAN.replace("— Jimjar [ch 002 / moment]", "— Speaker [ch 002 / moment]"))
    assert not r.passed and codes(r) == ["placeholder-speaker"]
    assert r.counts["placeholder-speaker"] == 1 and not r.advisories


def test_a_real_speaker_does_not_fail():
    r = check(CLEAN.replace("— Jimjar [ch 002 / moment]", "— Speaker Hallow [ch 002 / moment]"))
    assert "placeholder-speaker" not in codes(r)


def test_uncited_history_bullet():
    r = check(CLEAN.replace("- Keeps the first watch. [ch 006 / 006.02]", "- Keeps the first watch."))
    f = [x for x in r.failures if x.code == "uncited"]
    assert len(f) == 1 and "Keeps the first watch" in f[0].text and f[0].line == 18


def test_a_manual_citation_satisfies_a_history_bullet():
    assert check(CLEAN.replace("- Keeps the first watch. [ch 006 / 006.02]", "- Is a gnome. [manual 1]")).passed


def test_a_label_with_every_nested_bullet_cited_passes():
    d = CLEAN.replace("- Guides the party out of the pens. [ch 002 / 002.01]",
                      "- Ch 2:\n  - Guides the party out. [ch 002 / 002.01]\n  - Whispers. [ch 002 / moment]")
    r = check(d)
    assert r.passed and r.totals["history_bullets"] == 3


def test_a_label_with_one_uncited_nested_bullet_reports_that_nested_bullet():
    d = CLEAN.replace("- Guides the party out of the pens. [ch 002 / 002.01]",
                      "- Ch 2:\n  - Guides the party out. [ch 002 / 002.01]\n  - Whispers.")
    r = check(d)
    f = [x for x in r.failures if x.code == "uncited"]
    assert len(f) == 1 and f[0].text.endswith("Whispers.")


def test_manual_edit_dropped_when_never_cited():
    r = check(CLEAN.replace(" [manual 1]", ""))
    f = [x for x in r.failures if x.code == "manual-dropped"]
    assert len(f) == 1 and "Jimjar is a deep gnome." in f[0].text and not r.passed


def test_manual_citation_out_of_range_is_invalid():
    r = check(CLEAN.replace("[manual 1]", "[manual 1] [manual 4]"), manual=MANUAL + ["b", "c"])
    assert "manual-invalid" in codes(r)          # [manual 4] with 3 edits
    assert "manual-dropped" in codes(r)          # edits 2 and 3 never cited
    r = check(CLEAN.replace("[manual 1]", "[manual 4]"), manual=["a", "b", "c"])
    assert codes(r).count("manual-invalid") == 1


def test_the_report_carries_the_used_not_meaning_note_and_pairs_edits_with_passages():
    r = check()
    md = npc_verify.render_verify_md(r, "Jimjar")
    assert npc_verify.USED_NOT_MEANING in md
    assert "[manual 1] Jimjar is a deep gnome." in md and "A deep gnome. [ch 002 / entry] [manual 1]" in md
    assert "**Verdict: pass**" in md
    md = npc_verify.render_verify_md(check(CLEAN.replace(" [manual 1]", "")), "Jimjar")
    assert "DROPPED" in md and "manual-dropped" in md


def test_status_claim_unsupported_is_reported_but_leaves_the_verdict_at_pass():
    r = check(CLEAN.replace("he kept the first watch.", "he was killed."))
    assert r.passed and [a.code for a in r.advisories] == ["status-claim-unsupported"]
    assert '"killed"' in r.advisories[0].detail
    # a status word the evidence itself uses is not reported
    ev = EVIDENCE.replace("Jimjar kept the first watch.", "Jimjar kept the first watch; Sarith was killed.")
    assert check(CLEAN.replace("he kept the first watch.", "he was killed."), evidence=ev).advisories == []


# ── US3: status words accept reviewed synonyms and ignore negated statements (spec 041) ──

def _status(last_state, evidence_extra=""):
    return check(CLEAN.replace("As of chapter 006 he kept the first watch. [ch 006 / 006.02]", last_state),
                 evidence=EVIDENCE + evidence_extra)


def test_status_synonym_in_evidence_is_noise_not_a_finding():
    r = _status("He departed. [ch 006 / 006.02]", "\nJimjar leaves at dawn.\n")
    assert r.advisories == []
    assert [(n.noise_class, n.token, n.resolved_by, n.check) for n in r.noise] == [
        ("synonym", "departed", "leaves", "status")]
    a = r.accounting["status-word"]
    assert (a["examined"], a["supported"], a["findings"], a["noise"]["synonym"]) == (1, 0, 0, 1)


def test_not_established_sentence_negates_each_status_word():
    r = _status("No further status (alive, dead) is established. [ch 006 / 006.02]")
    assert r.advisories == []
    assert [(n.noise_class, n.token) for n in r.noise] == [("negated-status", "alive"), ("negated-status", "dead")]
    assert r.noise[0].resolved_by.lower().startswith("no further status")
    assert r.accounting["status-word"]["examined"] == 2


def test_unsupported_status_word_is_one_finding_naming_word_sentence_and_scenes():
    r = _status("Belg was captured. [ch 006 / 006.02]")
    assert len(r.advisories) == 1 and r.noise == ()
    f = r.advisories[0]
    assert f.code == "status-claim-unsupported" and f.text.startswith("Belg was captured.")
    assert '"captured"' in f.detail and "ch 006 / 006.02" in f.detail


def test_off_table_synonym_is_still_flagged():
    r = _status("He was captured. [ch 006 / 006.02]", "\nJimjar was apprehended.\n")
    assert [a.code for a in r.advisories] == ["status-claim-unsupported"]


def test_a_bare_negation_does_not_negate_a_later_status_claim():
    r = _status("He did not flee; he died. [ch 006 / 006.02]")
    assert [a.code for a in r.advisories] == ["status-claim-unsupported"] and '"died"' in r.advisories[0].detail


def test_is_not_established_closed_patterns():
    from pipelines.summary_native.noise import is_not_established
    assert is_not_established("It is unknown whether he is alive.")
    assert is_not_established("He did not flee; he died.") is None


def test_verification_result_round_trips_noise_and_loads_old_dicts():
    r = _status("He departed. [ch 006 / 006.02]", "\nJimjar leaves at dawn.\n")
    back = npc_verify.VerificationResult.from_dict(r.to_dict())
    assert back.noise == r.noise and back.accounting == r.accounting
    d = r.to_dict(); d.pop("noise"); d.pop("accounting")
    old = npc_verify.VerificationResult.from_dict(d)
    assert old.noise == () and old.accounting == {}


def test_verify_md_has_classified_noise_section():
    r = _status("He departed. [ch 006 / 006.02]", "\nJimjar leaves at dawn.\n")
    md = npc_verify.render_verify_md(r, "Jimjar")
    assert "## Classified noise" in md and "- synonym: 1" in md
    assert "(resolved by: leaves)" in md and "examined 1 = supported 0 + noise 1 + findings 0" in md


def test_verify_md_reports_number_noise_and_advisory_accounting():
    draft = CLEAN.replace("As of chapter 006 he kept the first watch.", "In Chapter 006 he kept the first watch.")
    r = check(draft)
    assert any(n.check == "number" and n.noise_class == "label" for n in r.noise)
    assert r.accounting["number"]["examined"] >= 1 and "status-word" in r.accounting
    md = npc_verify.render_verify_md(r, "Jimjar")
    assert "[label]" in md and "number: examined" in md and "status: examined" not in md or "number: examined" in md
    scoped = npc_verify.verify_scoped(draft, EVIDENCE, CORPUS, "", MANUAL, npc_verify.CHECK_IDS)
    assert r.failures == scoped.failures and r.advisories == scoped.advisories and r.verdict == scoped.verdict
    assert not any("number-inconsistency" in a.code or "ordinal-inconsistency" in a.code for a in r.advisories)
    bad = check(CLEAN.replace("he kept the first watch.", "he kept 99 watches."))
    assert bad.passed and [a.code for a in bad.advisories] == ["number-inconsistency"]
    assert bad.accounting["number"]["findings"] == 1


# ── through the CLI ─────────────────────────────────────────────────────────

OUT = "docs/npcs/summary_native/ch002-006"


def _args(root, cmd, *extra):
    return [
        cmd, "--config", str(root / "config/config.yaml"), "--summaries-dir", str(root / "docs/summaries"),
        "--since", str(SINCE), "--until", str(UNTIL), *extra,
    ]


@pytest.fixture
def drafted(tmp_path, monkeypatch):
    root = npc_campaign(tmp_path)
    assert run_cli(_args(root, "npc-link"))[0] == 0
    body = "\n".join(f"{h}\n\n- ok [ch 002 / 002.01]\n" for h in synth.load_outline("npc_dossier"))
    monkeypatch.setattr(npc_draft, "render_part", lambda *a, **k: body)
    monkeypatch.setattr(npc_draft, "client_from_args", lambda a, **k: object())
    rc, so, err = run_cli(_args(root, "npc-draft", "--mode", "one-shot", "--name", "Jimjar"))
    assert rc == 0, err
    return root, so


def test_the_verdict_is_in_record_json_and_the_verify_report_is_written(drafted):
    root, so = drafted
    run = sorted((root / OUT / "runs").iterdir())[-1]
    rec = json.loads((run / "record.json").read_text())
    assert rec["npcs"]["npc_jimjar"]["verify"]["verdict"] in ("pass", "fail")
    assert (root / OUT / "draft/npc_jimjar.verify.md").is_file() and "verify:" in so
    assert "npc_jimjar" in json.loads((run / "verify.json").read_text())


def test_npc_verify_passes_a_clean_draft_and_never_edits_it(drafted):
    root, _ = drafted
    p = root / OUT / "draft/npc_jimjar.md"
    before = p.read_bytes()
    rc, so, _ = run_cli(_args(root, "npc-verify"))
    assert rc == 0 and "Jimjar: pass" in so and "1 pass, 0 fail" in so
    assert p.read_bytes() == before


def test_npc_verify_exits_5_listing_each_seeded_defect(drafted):
    root, _ = drafted
    p = root / OUT / "draft/npc_jimjar.md"
    p.write_text(p.read_text().replace("[ch 002 / 002.01]", "[ch 002 / 002.99]", 1), encoding="utf-8")
    before = p.read_bytes()
    rc, so, _ = run_cli(_args(root, "npc-verify", "--name", "Jimjar"))
    assert rc == 5 and "Jimjar: fail (invalid 1" in so
    assert "002.99" in (root / OUT / "draft/npc_jimjar.verify.md").read_text()
    assert p.read_bytes() == before


def test_npc_verify_reports_a_dropped_manual_edit(drafted):
    root, _ = drafted
    d = root / "docs/npcs/authored"
    d.mkdir(parents=True)
    (d / "jimjar.authored.yaml").write_text("subject: Jimjar\nmanual:\n  - Jimjar is a deep gnome.\n")
    rc, so, err = run_cli(_args(root, "npc-verify", "--name", "Jimjar"))
    assert rc == 5 and "manual-dropped 1" in so and 'manual edit 1 dropped' in err and "Jimjar is a deep gnome." in err


def test_npc_verify_exits_2_with_no_drafts_or_an_unknown_name(tmp_path, drafted):
    root, _ = drafted
    rc, _, err = run_cli(_args(root, "npc-verify", "--name", "Nobody"))
    assert rc == 2 and "no evidence" in err
    rc, _, err = run_cli(_args(root, "npc-verify", "--name", "Spider"))
    assert rc == 2 and "no draft" in err
    for f in (root / OUT / "draft").glob("*.md"):
        f.unlink()
    rc, _, err = run_cli(_args(root, "npc-verify"))
    assert rc == 2 and "no draft dossiers" in err


def test_two_verify_runs_in_the_same_second_get_distinct_dirs(drafted, monkeypatch):
    from datetime import datetime, timezone

    root, _ = drafted
    monkeypatch.setattr(synth, "_utcnow", lambda: datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 0
    first = root / OUT / "verify_runs" / "verify-20260102T030405Z"
    first_record = (first / "record.json").read_text()
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 0
    second = root / OUT / "verify_runs" / "verify-20260102T030405Z-1"
    assert json.loads(first_record)["run_id"] == first.name
    assert json.loads((second / "record.json").read_text())["run_id"] == second.name
    assert (first / "record.json").read_text() == first_record


def test_verify_writes_a_stable_local_journal_and_explicit_resume_accepts_it(drafted):
    root, _ = drafted
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 0
    record_path = next((root / OUT / "verify_runs").glob("*/record.json"))
    record = json.loads(record_path.read_text())
    assert record["operation"] == "npc-verify" and record["status"] == "completed"
    assert record["items"] == [{"id": "npc_jimjar", "key": record["items"][0]["key"]}]
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar", "--resume", record["run_id"]))[0] == 0


def test_verifier_taxonomy_preserves_legacy_codes_on_the_shared_axis():
    from pipelines.summary_native import npc_verify

    assert npc_verify.verifier_category(npc_verify.INVALID) == "missing_source"
    assert npc_verify.verifier_category(npc_verify.NOT_FOUND) == "unsupported_or_contradicted"
    assert npc_verify.verifier_category(npc_verify.STATUS_UNSUPPORTED) == "citation_non_entailment"
    assert npc_verify.verifier_category("superseded-claim") == "superseded_claim"
    assert npc_verify.verifier_category("knowledge-leak") == "knowledge_leak"
    assert npc_verify.verifier_category(npc_verify.TYPOGRAPHY) == "presentation_only"
    assert npc_verify.verifier_category("verifier-transport-or-protocol") == "verifier_transport_or_protocol"


def test_verifier_failure_envelopes_keep_each_legacy_code_and_two_axes():
    from pipelines.summary_native import npc_verify
    result = npc_verify.VerificationResult(
        "fail", [npc_verify.Finding(npc_verify.INVALID, 7, "bad", "bad pointer")],
        [npc_verify.Finding(npc_verify.TYPOGRAPHY, 8, "quote", "curly quote")], {},
    )
    envelopes = npc_verify.failure_envelopes(result)
    assert [(e.operational_category, e.code, e.verifier_category) for e in envelopes] == [
        ("verifier_finding", "invalid", "missing_source"),
        ("verifier_finding", "typography-normalised", "presentation_only"),
    ]


def test_completed_verify_resume_reuses_current_result_without_local_execution(drafted, monkeypatch):
    """T031/T034/T035: a completed local result has the same zero-call rule."""
    root, _ = drafted
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 0
    record_path = next((root / OUT / "verify_runs").glob("*/record.json"))
    run_id = json.loads(record_path.read_text())["run_id"]
    monkeypatch.setattr(npc_verify, "verify_draft", lambda *a, **k: pytest.fail("completed item was recomputed"))
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar", "--resume", run_id))[0] == 0


def test_completed_failing_verify_resume_preserves_its_verdict_without_execution(drafted, monkeypatch):
    root, _ = drafted
    authored = root / "docs/npcs/authored"
    authored.mkdir(parents=True)
    (authored / "jimjar.authored.yaml").write_text("subject: Jimjar\nmanual: [This claim is uncited.]\n")
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 5
    record_path = next((root / OUT / "verify_runs").glob("*/record.json"))
    run_id = json.loads(record_path.read_text())["run_id"]
    monkeypatch.setattr(npc_verify, "verify_draft", lambda *a, **k: pytest.fail("completed item was recomputed"))
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar", "--resume", run_id))[0] == 5


def test_verify_resume_recomputes_when_journal_result_has_no_artifact(drafted, monkeypatch):
    """A journal cannot claim success when the corresponding verify artifact vanished."""
    root, _ = drafted
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 0
    record_path = next((root / OUT / "verify_runs").glob("*/record.json"))
    record = json.loads(record_path.read_text())
    (root / OUT / "draft/npc_jimjar.verify.md").unlink()
    calls = []
    original = npc_verify.verify_draft
    monkeypatch.setattr(npc_verify, "verify_draft", lambda *a, **k: calls.append(1) or original(*a, **k))
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar", "--resume", record["run_id"]))[0] == 0
    assert calls == [1]


def test_verify_resume_refuses_changed_inputs_without_local_execution(drafted, monkeypatch):
    root, _ = drafted
    assert run_cli(_args(root, "npc-verify", "--name", "Jimjar"))[0] == 0
    record_path = next((root / OUT / "verify_runs").glob("*/record.json"))
    run_id = json.loads(record_path.read_text())["run_id"]
    draft = root / OUT / "draft/npc_jimjar.md"
    draft.write_text(draft.read_text() + "\nChanged after verification.\n")
    monkeypatch.setattr(npc_verify, "verify_draft", lambda *a, **k: pytest.fail("stale run executed"))
    rc, _, err = run_cli(_args(root, "npc-verify", "--name", "Jimjar", "--resume", run_id))
    assert rc == 2 and "inputs are stale" in err


# ── --edits: verify proposed edits on a scratch copy ────────────────────────


@pytest.fixture(autouse=True)
def _scratch_in_tmp(tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def _write_edits(tmp_path, edits):
    path = tmp_path / "edits.json"
    path.write_text(json.dumps(edits), encoding="utf-8")
    return str(path)


def test_edits_verify_a_scratch_copy_and_never_touch_the_real_drafts(drafted, tmp_path):
    root, _ = drafted
    draft = root / OUT / "draft/npc_jimjar.md"
    report = root / OUT / "draft/npc_jimjar.verify.md"
    before, report_before = draft.read_bytes(), report.read_bytes()
    runs_before = sorted((root / OUT / "verify_runs").glob("*")) if (root / OUT / "verify_runs").exists() else []
    edits = _write_edits(tmp_path, [{"stem": "npc_jimjar", "old": "[ch 002 / 002.01]", "new": "[ch 002 / 002.99]"}])
    rc, so, _ = run_cli(_args(root, "npc-verify", "--edits", edits))
    assert rc == 2  # the citation occurs once per section, not once: exact-count refusal
    count = before.decode().count("[ch 002 / 002.01]")
    edits = _write_edits(tmp_path, [{"stem": "npc_jimjar", "old": "[ch 002 / 002.01]", "new": "[ch 002 / 002.99]", "count": count}])
    rc, so, _ = run_cli(_args(root, "npc-verify", "--edits", edits))
    assert rc == 5 and "Jimjar: fail (invalid" in so and "real drafts untouched" in so
    assert draft.read_bytes() == before and report.read_bytes() == report_before
    after_runs = sorted((root / OUT / "verify_runs").glob("*")) if (root / OUT / "verify_runs").exists() else []
    assert after_runs == runs_before


def test_edits_that_keep_the_draft_valid_pass(drafted, tmp_path):
    root, _ = drafted
    edits = _write_edits(tmp_path, {"edits": [{"stem": "npc_jimjar", "old": "- ok [ch 002 / 002.01]", "new": "- fine [ch 002 / 002.01]",
                                               "count": (root / OUT / "draft/npc_jimjar.md").read_text().count("- ok [ch 002 / 002.01]")}]})
    rc, so, _ = run_cli(_args(root, "npc-verify", "--edits", edits))
    assert rc == 0 and "1 pass, 0 fail" in so


def test_edits_refuse_unknown_stems_malformed_entries_and_resume(drafted, tmp_path):
    root, _ = drafted
    rc, _, err = run_cli(_args(root, "npc-verify", "--edits", _write_edits(tmp_path, [{"stem": "npc_nobody", "old": "x", "new": "y"}])))
    assert rc == 2 and "npc_nobody" in err
    rc, _, err = run_cli(_args(root, "npc-verify", "--edits", _write_edits(tmp_path, [{"stem": "npc_jimjar", "old": "", "new": "y"}])))
    assert rc == 2 and "nonempty" in err
    rc, _, err = run_cli(_args(root, "npc-verify", "--resume", "--edits", _write_edits(tmp_path, [{"stem": "npc_jimjar", "old": "ok", "new": "y"}])))
    assert rc == 2 and "--resume" in err


def test_verify_md_lists_the_number_findings_the_accounting_counts():
    d = CLEAN.replace("Guides the party out of the pens. [ch 002 / 002.01]",
                      "Guides the party out of the pens, 9999 times. [ch 002 / 002.01]")
    r = check(d)
    assert r.passed and len(r.advisories) == 1
    md = npc_verify.render_verify_md(r, "Jimjar")
    assert "## Advisories" in md and "number-inconsistency" in md and "9999" in md
    assert npc_verify.VerificationResult.from_dict(r.to_dict()).advisories == r.advisories


def test_placeholder_speaker_is_a_missing_attribution_not_a_cosmetic_finding():
    """#634: a blocking finding must not be filed under the presentation category."""
    from pipelines.summary_native.review.models import FindingCategory
    from pipelines.summary_native.review.verification import _DIRECT_CATEGORIES

    assert npc_verify.verifier_category(npc_verify.PLACEHOLDER) == "missing_source"
    assert _DIRECT_CATEGORIES["placeholder-speaker"] == frozenset({FindingCategory.MISSING_SOURCE_OR_POINTER})


def test_mixed_manual_citation_names_the_format_problem():
    result = check(CLEAN.replace("[ch 002 / entry] [manual 1]", "[ch 002 / entry; manual 1]"))
    invalid = next(f for f in result.failures if f.code == "invalid")
    assert "mixed manual citation" in invalid.detail
    assert "[ch …] [manual N]" in invalid.detail


@pytest.mark.parametrize("valid", [True, False])
def test_apply_edits_only_writes_a_verified_draft_and_records_edit_hash(drafted, tmp_path, valid):
    import hashlib

    root, _ = drafted
    draft = root / OUT / "draft/npc_jimjar.md"
    verification = draft.with_name("npc_jimjar.verify.md")
    original = draft.read_text()
    report = verification.read_text()
    old = "- ok [ch 002 / 002.01]"
    new = "- fine [ch 002 / 002.01]" if valid else "- invalid [ch 002 / 002.99]"
    edits = _write_edits(tmp_path, [{"stem": draft.stem, "old": old, "new": new, "count": original.count(old)}])
    digest = hashlib.sha256(Path(edits).read_bytes()).hexdigest()
    rc, _, err = run_cli(_args(root, "npc-verify", "--edits", edits, "--apply"))
    assert rc == (0 if valid else 5), err
    if valid:
        assert new in draft.read_text() and digest in draft.read_text().splitlines()[0]
        assert digest in verification.read_text()
        assert run_cli(_args(root, "npc-verify"))[0] == 0
        assert digest in verification.read_text()
    else:
        assert draft.read_text() == original and verification.read_text() == report


def test_apply_edits_rolls_back_when_replacing_the_report_fails(drafted, tmp_path, monkeypatch):
    from pipelines.summary_native import cli

    root, _ = drafted
    draft = root / OUT / "draft/npc_jimjar.md"
    report = draft.with_name("npc_jimjar.verify.md")
    before = draft.read_bytes()
    before_report = report.read_bytes()
    old = "- ok [ch 002 / 002.01]"
    edits = _write_edits(tmp_path, [
        {"stem": draft.stem, "old": old, "new": old.replace("ok", "fine"), "count": before.decode().count(old)}
    ])
    write = cli.atomic_write_bytes

    def interrupted(path, data):
        if path == report:
            raise OSError("injected report write failure")
        write(path, data)

    monkeypatch.setattr(cli, "atomic_write_bytes", interrupted)
    rc, _, err = run_cli(_args(root, "npc-verify", "--edits", edits, "--apply"))
    assert rc == 2 and "injected report write failure" in err
    assert draft.read_bytes() == before and report.read_bytes() == before_report


def test_apply_edits_refuses_a_draft_changed_during_verification(drafted, tmp_path, monkeypatch):
    root, _ = drafted
    draft = root / OUT / "draft/npc_jimjar.md"
    report = draft.with_name("npc_jimjar.verify.md")
    before = draft.read_text()
    before_report = report.read_bytes()
    concurrent = before + "\nConcurrent draft change.\n"
    old = "- ok [ch 002 / 002.01]"
    edits = _write_edits(tmp_path, [
        {"stem": draft.stem, "old": old, "new": old.replace("ok", "fine"), "count": before.count(old)}
    ])
    verify = npc_verify.verify_draft

    def changed_during_verify(*args, **kwargs):
        result = verify(*args, **kwargs)
        draft.write_text(concurrent)
        return result

    monkeypatch.setattr(npc_verify, "verify_draft", changed_during_verify)
    rc, _, err = run_cli(_args(root, "npc-verify", "--edits", edits, "--apply"))
    assert rc == 2 and "draft changed while verifying edits" in err
    assert draft.read_text() == concurrent and report.read_bytes() == before_report


def test_checked_history_disagreement_requires_same_event_roles():
    draft = """## Identity

Jimjar rescued Eldeth at the gate. [ch 002 / 002.01]
Jimjar rescued Eldeth by the river. [ch 002 / 002.01]

## History with the Party

- Jimjar rescued Topsy at the gate. [ch 002 / 002.01]
- Jimjar rescued Eldeth by the river. [ch 002 / 002.01]
"""
    evidence = EVIDENCE.replace(
        'Jimjar whispered, "Follow me and stay low." The party followed.',
        "Jimjar rescued Topsy at the gate. Jimjar rescued Eldeth by the river.",
    )
    result = check(draft, manual=[], evidence=evidence)
    assert result.passed
    disagreement, = result.advisories
    assert disagreement.code == "same-citation-inconsistency"
    assert disagreement.line == 3
    assert disagreement.section == "Identity"
    assert "Topsy at the gate" in disagreement.checked_bullet
    assert "002.01" in npc_verify.render_verify_md(result)


def test_quote_checks_remain_separate_from_unquoted_claims_on_the_same_line():
    draft = """## Identity

The third simulacrum guarded the vault and said “Wait for the fourth bell.” [ch 002 / 002.01] Jimjar carried 7 keys. [ch 002 / 002.01]

## History with the Party

- The second simulacrum guarded the vault and said “Wait for the fourth bell.” [ch 002 / 002.01]
"""
    evidence = EVIDENCE.replace(
        'Jimjar whispered, "Follow me and stay low." The party followed.',
        "The second simulacrum guarded the vault and said “Wait for the fourth bell.” Jimjar carried 2 keys.",
    )
    result = check(draft, manual=[], evidence=evidence)

    assert result.passed
    assert result.totals["quoted_spans"] == 2
    assert result.accounting["number"]["examined"] == 3
    ordinal, cardinal = result.advisories
    assert (ordinal.line, ordinal.position, ordinal.tokens) == (3, 0, ("third",))
    assert ordinal.checked_bullet.startswith("- The second simulacrum")
    assert ordinal.text.endswith("bell.” [ch 002 / 002.01]")
    assert (cardinal.line, cardinal.position, cardinal.tokens) == (3, 1, ("7",))
    assert cardinal.text.startswith("Jimjar carried")


def test_orphaned_attribution_is_a_hard_quote_failure():
    draft = CLEAN.replace("## Notable Quotes\n", "## Notable Quotes\n\n— Jimjar [ch 002 / moment]\n")
    result = check(draft)
    assert result.verdict == "fail"
    assert any(f.code == npc_verify.PLACEHOLDER and "no preceding quote" in f.detail for f in result.failures)


@pytest.mark.parametrize(("scene_text", "history_bullet", "expected_reason"), [
    (
        "Manshoon never created a third simulacrum.",
        "- Manshoon never created a third simulacrum. [ch 002 / 002.01]",
        "matching polarity",
    ),
    (
        "Borin created a third simulacrum. Manshoon has a second.",
        "- Borin created a third simulacrum. [ch 002 / 002.01]",
        "same actor",
    ),
])
def test_negated_and_other_actor_ordinals_match_between_verify_scoped_and_cli(
    drafted, scene_text, history_bullet, expected_reason,
):
    root, _ = drafted
    draft_text = (
        "## Identity\n\n"
        "Manshoon created a third simulacrum. [ch 002 / 002.01]\n\n"
        "## History with the Party\n\n"
        f"{history_bullet}\n"
    )
    evidence_text = EVIDENCE.replace(
        'Jimjar whispered, "Follow me and stay low." The party followed.',
        scene_text,
    )
    direct = check(draft_text, manual=[], evidence=evidence_text)
    scoped = npc_verify.verify_scoped(
        draft_text, evidence_text, CORPUS, "", [], npc_verify.CHECK_IDS,
    )
    assert direct.passed and scoped.passed
    assert direct.failures == scoped.failures == []
    assert direct.advisories == scoped.advisories
    assert [a.code for a in direct.advisories] == ["ordinal-inconsistency"]
    assert expected_reason in direct.advisories[0].detail
    assert direct.advisories[0].checked_bullet == history_bullet

    # Verify CLI parity and advisory-only publication pass (exit 0).
    ev_path = root / OUT / "evidence/npc_jimjar.md"
    ev_path.write_text(
        ev_path.read_text(encoding="utf-8").replace(
            "The party slipped out of the pens.",
            f"The party slipped out of the pens. {scene_text}",
            1,
        ),
        encoding="utf-8",
    )
    draft_path = root / OUT / "draft/npc_jimjar.md"
    outline_sections = [
        f"{h}\n\n" + (
            "Manshoon created a third simulacrum. [ch 002 / 002.01]\n" if h == "## Identity"
            else f"{history_bullet}\n" if h == "## History with the Party"
            else "- ok [ch 002 / 002.01]\n"
        )
        for h in synth.load_outline("npc_dossier")
    ]
    draft_path.write_text("\n".join(outline_sections), encoding="utf-8")
    rc, out, err = run_cli(_args(root, "npc-verify", "--name", "Jimjar"))
    assert rc == 0, err
    assert "Jimjar: pass" in out
    report = (root / OUT / "draft/npc_jimjar.verify.md").read_text(encoding="utf-8")
    assert "ordinal-inconsistency" in report
    assert expected_reason in report
    assert "checked History bullet" in report
