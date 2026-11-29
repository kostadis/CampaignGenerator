"""Check the acceptance fixture independently of a persistence implementation."""
import json
import re
from pathlib import Path
from shutil import copytree

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "hillsfar_prep_replay"


def load(relative):
    return json.loads((FIXTURE / relative).read_text(encoding="utf-8"))


def replay(case, destination):
    """Apply the reviewed exact edits to a disposable copy of the baseline."""
    copytree(FIXTURE / case / "before", destination)
    for edit in load(f"{case}/edits.json"):
        path = destination / edit["path"]
        before = edit["before"].encode()
        after = edit["after"].encode()
        if before:
            original = path.read_bytes()
            assert original.count(before) == 1, path
            path.write_bytes(original.replace(before, after, 1))
        else:
            with path.open("xb") as stream:
                stream.write(after)
    return {str(path.relative_to(destination)): path.read_bytes()
            for path in destination.rglob("*") if path.is_file()}


@pytest.mark.parametrize("case", ["mother", "heist_window"])
def test_replay_repeats_without_changing_baseline(case, tmp_path):
    original = {path: path.read_bytes()
                for path in (FIXTURE / case / "before").iterdir()}
    first = replay(case, tmp_path / "first")
    second = replay(case, tmp_path / "second")
    assert first == second
    assert all(path.read_bytes() == value for path, value in original.items())


def test_mother_answer_is_distinct_from_firing(tmp_path):
    decision = load("mother/decision.json")
    expected = replay("mother", tmp_path / "replay")
    lines = expected["move.md"].decode().splitlines()
    columns = [cell.strip() for cell in lines[0].strip("|").split("|")]
    values = [cell.strip() for cell in lines[-1].strip("|").split("|")]
    move = dict(zip(columns, values, strict=True))
    assert move["id"] == "maerimydra.mother.1"
    assert move["state"] == "pending"
    assert move["commit"] == "ask"
    assert "losses" in move["elsewhere"]
    assert "Hillsfar" in move["elsewhere"]
    assert "Lords' Alliance" in move["elsewhere"]
    stamps = re.findall(r"\[GM (\d{4}-\d{2}-\d{2})\]", move["elsewhere"])
    assert stamps == [decision["date"]] == ["2026-11-27"]
    assert decision["outcome_if_triggered"] == "losses"


def test_heist_changes_declared_uses_and_preserves_approved_text(tmp_path):
    result = replay("heist_window", tmp_path / "replay")
    edits = load("heist_window/edits.json")
    assert {edit["path"] for edit in edits} == {
        "ledger.md", "sandbox.md", "audit.md", "prep.md", "review.json",
    }
    for edit in edits:
        if edit["path"].endswith(".md"):
            assert "Undying Temple" in edit["after"]
            assert edit["after"].encode() in result[edit["path"]]
    assert result["approved-passage.md"] == (
        FIXTURE / "heist_window/before/approved-passage.md"
    ).read_bytes()
    assert json.loads(result["review.json"]) == {
        "passage": "approved-passage.md",
        "depends_on": "A7",
        "status": "revision_requires_review",
        "replacement": None,
    }


@pytest.mark.parametrize(
    "case, key, before, after",
    [
        ("travel", "due", False, True),
        ("commitment", "commit", "ask", "committed"),
        ("offscreen_firing", "state", "pending", "fired offscreen Day 10"),
    ],
)
def test_synthetic_expected_transitions(case, key, before, after, tmp_path):
    source = FIXTURE / "synthetic" / f"{case}.json"
    local = tmp_path / source.name
    local.write_bytes(source.read_bytes())
    data = json.loads(local.read_bytes())
    assert data["synthetic"] is True
    assert data["before"][key] == before
    assert data["expected"][key] == after
    assert data["decision"]["source"]
    if case == "offscreen_firing":
        assert data["decision"]["overrule_offered"]
        assert data["before"]["commit"] == "committed"
    else:
        assert data["expected"]["state"] == "pending"
