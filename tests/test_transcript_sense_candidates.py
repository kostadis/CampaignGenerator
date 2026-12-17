from pathlib import Path

from campaignlib.vtt import Cue, parse
from session_doc.sense_candidates import discover_candidates

FIXTURES = Path(__file__).parent / "fixtures" / "transcript_sense"


def _load(name):
    return parse((FIXTURES / name).read_text(encoding="utf-8")).cues


def test_sanitized_replay_recovers_the_three_cue_alternatives_within_budget():
    cues = _load("reference.vtt")
    candidates = discover_candidates(cues)
    by_index = {candidate.cue.index: candidate for candidate in candidates}
    assert len(by_index) <= 100
    assert {880, 892, 946} <= by_index.keys()
    assert "feat" in by_index[880].suggestions
    assert "Dex" in by_index[892].suggestions
    assert "damage hack" in by_index[946].suggestions
    assert by_index[946].cue is cues[-1]
    assert all(candidate.signals for candidate in candidates)
    assert candidates == discover_candidates(cues)


def test_ordinary_words_disfluency_and_a_valid_change_in_rules_language():
    assert discover_candidates(_load("ordinary_speech.vtt")) == []


def test_unseen_vocabulary_word_and_phrase_echo_generalize():
    cues = [
        Cue(12, "", ["GM: You spend a spell slot on that."]),
        Cue(13, "", ["A: Do I spend a smell slot for this spell?"]),
        Cue(20, "", ["GM: You get additional radiant damage from the spell."]),
        Cue(21, "", ["A: Does the spell grant additional radiance dummage?"]),
    ]
    found = {candidate.cue.index: candidate for candidate in discover_candidates(cues, ("spell slot",))}
    assert "spell slot" in found[13].suggestions
    assert "radiant damage" in found[21].suggestions


def test_stable_cue_order_breaks_equal_priority_ties():
    cues = [
        Cue(11, "", ["A: Add plus 3 to decks."]),
        Cue(12, "", ["B: Add plus 2 to decks."]),
    ]
    assert [candidate.cue.index for candidate in discover_candidates(cues)] == [11, 12]
