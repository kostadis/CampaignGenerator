"""Source-backed campaign build through extraction and synthesis, with offline model output."""

import json
from pathlib import Path

import pytest

from pipelines.summary_native import extract, schema
from tests import conftest_state as cs

FIXTURE = Path(__file__).parent / "fixtures/claim_support/stormgiants/cases.json"


def note_with_support(row):
    target = row["target"]
    chapter = int(target.split(".")[0])
    cite = f"[ch {chapter:03d} / {target}]"
    metadata = dict(assertion=row["text"], chapter=chapter, target=target, excerpt=row["excerpt"])
    if "offset" in row:
        metadata["offset"] = row["offset"]
    return f"- {row['text']} {cite}\n  @support {json.dumps(metadata, ensure_ascii=False)}"


def _replay(tmp_path, monkeypatch, backend):
    """Build, extract and synthesise the Storm Giants rows with offline model output."""
    cases = json.loads(FIXTURE.read_text())
    summaries = tmp_path / "docs/summaries"
    summaries.mkdir(parents=True)
    config = tmp_path / "config/config.yaml"
    config.parent.mkdir()
    config.write_text("paths: {}\n")
    by_chapter = {}
    for case in cases:
        for row in (case["good"], case["bad"]):
            number = int(row["target"].split(".")[0])
            by_chapter.setdefault(number, {})[row["target"]] = row["context"]
    for number, targets in by_chapter.items():
        sections = [f"### {target} {body}" for target, body in sorted(targets.items())]
        (summaries / f"{number:03d}-reviewed.md").write_text(
            f"# Chapter {number}\n\n## Scenes\n\n" + "\n\n".join(sections) + "\n"
        )

    flags = ["--config", str(config), "--summaries-dir", str(summaries), "--since", "29", "--until", "86"]
    models = cs.fake_models(monkeypatch)
    calls = []

    def answer(client, system, user, model, max_tokens):
        calls.append(user)
        lines = [note_with_support(row) for case in cases for row in (case["bad"], case["good"])
                 if row["context"] in user]
        return "\n".join(h + "\n" + ("\n".join(lines) if h == "## Concluded" else "- (none)")
                         for h in schema.STATE_MAP_SECTIONS)

    monkeypatch.setattr(extract, "render_part", answer)
    for args in (["build", *flags], ["extract", *flags, "--backend", backend, "--model", "fake-model",
                                    "--chunk-chars", "1"], ["synth", "campaign_state", *flags]):
        rc, out, err = cs.run_cli(args)
        assert rc == 0, (out, err)
    return cases, tmp_path / "docs/summary_native/ch029-086/state", models, calls, by_chapter


@pytest.mark.parametrize("backend", ["dgx", "claude-code"])
def test_extraction_keeps_all_fourteen_storm_giants_notes(tmp_path, monkeypatch, backend):
    """Spec 060: extraction is provenance only. All seven unsupported notes and all seven corrected
    controls have an excerpt located at the cited scene, so all fourteen are kept, none dropped."""
    cases, state, _, calls, by_chapter = _replay(tmp_path, monkeypatch, backend)
    checked = [n for p in (state / "notes").glob("*.checked.json") for n in json.loads(p.read_text())["notes"]]
    drops = (state / "notes/drops.md").read_text()
    assert len(checked) == 14 == 2 * len(cases)
    for case in cases:
        for which in ("bad", "good"):
            line = note_with_support(case[which]).splitlines()[0]
            assert any(line in n["text"] and n.get("support") for n in checked), (case["id"], which)
            ref = next(n for n in checked if line in n["text"])["support"][0]
            assert ref["excerpt"] == case[which]["excerpt"] and ref["offset"] >= 0
    assert "unsupported-claim" not in drops and len(calls) == len(by_chapter)
    assert "0 notes dropped" in drops


@pytest.mark.xfail(strict=True, reason="stage 2 reviewer (#749): the retired meaning comparison dropped the "
                   "seven unsupported notes; their removal now belongs to the note reviewer")
@pytest.mark.parametrize("backend", ["dgx", "claude-code"])
def test_source_replay_keeps_corrections_out_of_drops_and_false_claims_out_of_drafts(
    tmp_path, monkeypatch, backend,
):
    cases, state, models, calls, by_chapter = _replay(tmp_path, monkeypatch, backend)
    drops = (state / "notes/drops.md").read_text()
    checked = [n for p in (state / "notes").glob("*.checked.json") for n in json.loads(p.read_text())["notes"]]
    draft = (state / "drafts/campaign_state.draft.md").read_text()
    for case in cases:
        bad = note_with_support(case["bad"]).splitlines()[0]
        good = note_with_support(case["good"]).splitlines()[0]
        assert bad in drops and bad not in draft
        assert good in draft
        assert any(good in n["text"] and n.get("support") for n in checked)
        assert all(bad not in call["user"] for call in models.prose_calls)
    assert len(checked) == len(cases)
    assert "unsupported-claim" in drops and len(calls) == len(by_chapter)
