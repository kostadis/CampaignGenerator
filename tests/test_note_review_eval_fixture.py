"""The note-review evaluation cases (spec 060, FR-009): shape, provenance and per-source counts.

The cases preserve what the retired extraction rules decided. ``source_tests.json`` records how many
cases each retired test produced, so deleting a test cannot silently drop its cases."""
import json
from collections import Counter
from importlib import resources
from pathlib import Path

import pytest

KINDS = {"event", "concluded", "thread", "status_row", "world", "party"}
CATEGORIES = {"actor", "qualifier", "count", "quote_boundary", "vital_state", "closure", "status_row",
              "paraphrase", "storm_giants"}
LABEL_SOURCES = {"derived", "storm_giants", "gm", "gm_ruled"}
VERDICTS = {"SUPPORTED", "NOT SUPPORTED"}
SOURCE_TESTS = Path(__file__).parent / "fixtures/note_review/source_tests.json"


@pytest.fixture(scope="module")
def cases():
    text = (resources.files("pipelines.summary_native.data") / "note_review_eval.json").read_text(encoding="utf-8")
    return json.loads(text)


def test_every_case_has_the_schema_fields_and_values(cases):
    assert cases
    for c in cases:
        assert set(c) == {"id", "category", "label_source", "source_test", "in_bar", "note", "targets",
                          "excerpts", "aliases", "expected", "derived_expected"}, c["id"]
        assert isinstance(c["id"], str) and c["id"]
        assert c["category"] in CATEGORIES, c["id"]
        assert c["label_source"] in LABEL_SOURCES, c["id"]
        assert isinstance(c["in_bar"], bool)
        assert c["expected"] in VERDICTS, c["id"]
        assert c["derived_expected"] in VERDICTS | {None}, c["id"]
        assert set(c["note"]) == {"kind", "text", "tag", "status", "location", "disposition"}, c["id"]
        assert c["note"]["kind"] in KINDS and c["note"]["text"].strip(), c["id"]
        assert c["targets"] and c["excerpts"], c["id"]
        for t in c["targets"]:
            assert set(t) == {"citation", "text"} and t["citation"].startswith("[ch ") and t["text"], c["id"]
        assert all(isinstance(e, str) and e for e in c["excerpts"]), c["id"]
        assert isinstance(c["aliases"], dict), c["id"]
    assert len({c["id"] for c in cases}) == len(cases), "case ids must be unique"


def test_derived_cases_carry_their_retired_rules_label(cases):
    for c in (c for c in cases if c["label_source"] == "derived"):
        assert c["derived_expected"] == c["expected"], c["id"]
        assert c["in_bar"] is False, c["id"]


def test_case_counts_per_source_test_equal_the_manifest(cases):
    manifest = json.loads(SOURCE_TESTS.read_text(encoding="utf-8"))
    counted = Counter(c["source_test"] for c in cases if c["source_test"])
    assert dict(counted) == {node: n for node, n in manifest.items() if n}
    assert sum(manifest.values()) == len(cases)


def test_exactly_fourteen_storm_giants_rows_and_none_duplicated_as_derived(cases):
    storm = [c for c in cases if c["label_source"] == "storm_giants"]
    assert len(storm) == 14
    assert Counter(c["expected"] for c in storm) == {"NOT SUPPORTED": 7, "SUPPORTED": 7}
    assert all(c["in_bar"] and c["category"] == "storm_giants" for c in storm)
    assert not any(c["label_source"] == "derived" and c["source_test"].endswith("test_storm_giants_reviewed_pairs")
                   for c in cases if c["source_test"])
    source = json.loads((Path(__file__).parent / "fixtures/claim_support/stormgiants/cases.json").read_text())
    assert {c["id"] for c in storm} == {f"sg-{row['id']}-{which}" for row in source for which in ("bad", "good")}
    texts = {c["note"]["text"] for c in storm}
    assert len(texts) == 14


def test_every_non_gm_case_has_a_source_test_or_is_storm_giants(cases):
    for c in cases:
        if c["label_source"] in {"gm", "gm_ruled"}:
            continue
        assert c["source_test"] or c["label_source"] == "storm_giants", c["id"]
