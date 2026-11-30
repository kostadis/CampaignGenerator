import json
from pathlib import Path

import pytest

from pipelines.summary_native.claim_support import SupportEvidence, check_claim_support


CASES = json.loads(
    (Path(__file__).parent / "fixtures/claim_support/stormgiants/cases.json").read_text()
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_storm_giants_reviewed_pairs(case):
    for expectation in ("bad", "good"):
        row = case[expectation]
        support = SupportEvidence(row["text"], row["target"], row["excerpt"], row["context"])
        issue = check_claim_support(row["text"], [support])
        if expectation == "bad":
            assert issue is not None, case["reason"]
            assert issue.target == row["target"]
            assert issue.assertion and issue.detail
        else:
            assert issue is None


@pytest.mark.parametrize(
    "claim,excerpt,context,aliases,accepted",
    [
        ("Mira strikes Jory.", "Jory strikes Mira.", "", {}, False),
        ("Jory was struck by Mira.", "Mira strikes Jory.", "", {}, True),
        ("Jory was struck by Mira.", "Jory strikes Mira.", "", {}, False),
        ("Jory escapes.", "Mira reports that Jory escapes.", "", {}, False),
        ("Mira says Jory escaped.", "Mira reports that Jory escapes.", "", {}, True),
        ("Mira is an envoy.", "Mira poses as an envoy.", "", {}, False),
        ("Mira is an envoy.", "Mira may be an envoy.", "", {}, False),
        ("Mira escapes.", "Mira escapes?", "", {}, False),
        ("Mira escapes.", "He escapes.", "Mira hit the guard. He escapes.", {}, False),
        ("Mira escapes.", "She escapes.", "Mira hits guards. She escapes.", {}, False),
        ("Mira escapes.", "She escapes.", 'Mira: "The guard hits me."\n\nShe escapes.', {}, False),
        ("Mira escapes.", "She escapes.", "Mira opens the gate and guards run. She escapes.", {}, False),
        ("Mira escapes.", "She escapes.", "Mira opens the gate. She escapes.", {}, True),
        ("Mira escapes.", "They escape.", "Mira freed the prisoners. They escape.", {}, False),
        (
            "Orsik says the Hand of Yartar were framed.",
            'Mira: "The Hand of Yartar? What about the guards?" Orsik: "They were framed."',
            "", {}, False,
        ),
        (
            "Mira opens the gate.", "Mira opens the gate.",
            "Borin doubts that\nMira opens the gate.", {}, False,
        ),
        (
            "Mira opens the gate.", "Mira opens the gate.",
            "- Borin doubts the rumor\n- Mira opens the gate.", {}, True,
        ),
        (
            "Mira opens the gate.", "Mira opens the gate.",
            "Borin doubts the rumor.\n\nMira opens the gate.", {}, True,
        ),
        ("Mira escapes.", "She escapes.", "Mira and Ren open the gate. She escapes.", {}, False),
        ("Mira strikes Jory.", "Red Fox strikes Jory.", "", {"Red Fox": "Mira"}, True),
        ("Mira hits Jory.", "Mira struck Jory.", "", {}, True),
        ("Mira hits Jory.", "struck Jory", "Mira struck Jory.", {}, True),
        ("Mira hits Jory.", "struck Jory", "Ren says that Mira struck Jory.", {}, False),
        ("Mira hits Jory.", "Ren opens the gate.", "Mira hits Jory. Ren opens the gate.", {}, False),
        ("Mira hits Jory and steals his ring.", "Mira struck Jory.", "", {}, False),
        ("Mira escaped.", "Mira escaped.", "Ren reported that Mira escaped.", {}, False),
        ("Mira frees two knights.", "Mira frees three knights and two guards.", "", {}, False),
        ("Mira frees two knights.", "Mira frees 2 knights.", "", {}, True),
        ("The party reached level 9.", "By dawn the party reaches 9th level.", "", {}, True),
        ("The party reached level 9.", "The party reached eighth level.", "", {}, False),
        ("Mira is alive.", "Mira is not alive.", "", {}, False),
        ("Mira opens the gate.", "Mira opens the gate only if Jory pays.", "", {}, False),
        ("Mira opens the gate.", "Jory says, \"Mira opens the gate.\"", "", {}, False),
        ("Mira opens the gate.", "Mira tried to open the gate.", "", {}, False),
        ("Mira opens the gate.", "Mira opens the gate.", "", {}, True),
        ("Mira opens the gate.", "Mira lies down and Ren opens the gate.", "", {}, False),
        ("Mira hits Jory.", "Mira hits Ren and Jory runs away.", "", {}, False),
        ("Ren opens the door.", "Mira opens the gate", "Mira opens the gate and Ren opens the door.", {}, False),
        ("Mira says Jory escaped.", "Mira: \"Jory escaped?\"", "", {}, False),
        ("The captain's pain and rage are too much.", "The captain — her pain and his rage are too much.", "", {}, False),
        ("Mira hits Jory and opens the gate.", "Mira struck Jory and opened the gate.", "", {}, True),
    ],
)
def test_bounded_comparison(claim, excerpt, context, aliases, accepted):
    evidence = SupportEvidence(claim, "001.01", excerpt, context or excerpt)
    assert (check_claim_support(claim, [evidence], aliases=aliases) is None) == accepted


def test_each_assertion_must_be_independently_supported():
    claim = "Mira hits Jory; Mira opens the gate."
    hits = SupportEvidence("Mira hits Jory", "001.01", "Mira hit Jory.", "Mira hit Jory.")
    gate = SupportEvidence("Mira opens the gate", "001.02", "Mira opened the gate.", "Mira opened the gate.")
    assert check_claim_support(claim, [hits, gate]) is None
    issue = check_claim_support(claim, [hits])
    assert issue is not None
    assert issue.assertion == "Mira opens the gate"


def test_explicit_offset_disambiguates_repeated_excerpts():
    claim = "She escapes."
    context = "Ren says she escapes.\nShe escapes."
    excerpt = claim.lower()
    ambiguous = SupportEvidence(claim, "001.01", excerpt, context.lower())
    assert check_claim_support(claim, [ambiguous]) is not None
    reviewed = SupportEvidence(claim, "001.01", excerpt, context.lower(), offset=context.rfind(claim))
    assert check_claim_support(claim, [reviewed]) is None


@pytest.mark.parametrize("claim, accepted", [
    ("Velkynvelve is a drow outpost.", True),
    ("Menzoberranzan is a drow outpost.", False),
    ("Velkynvelve is a drow capital.", False),
])
def test_local_heading_qualifies_fragment(claim, accepted):
    excerpt = "A drow outpost."
    context = "## Locations\n\n### Velkynvelve\n\n" + excerpt
    evidence = SupportEvidence(claim, "locations", excerpt, context)
    assert (check_claim_support(claim, [evidence]) is None) is accepted


@pytest.mark.parametrize(("body", "excerpt", "accepted"), [
    ("It attacks at dawn.", "It attacks at dawn.", False),
    ("It attacks at dawn.", "A chimera attacks at dawn.", False),
    ("It attacks at dawn.", "The hydra attacks at dawn.", True),
    ("Attacks at dawn.", "Attacks at dawn.", False),
    ("Attacks at dawn.", "The hydra attacks at dawn.", True),
    ("Its nest is at the gate.", "The hydra's nest is at the gate.", True),
])
def test_threat_heading_binds_an_implicit_actor(body, excerpt, accepted):
    from pipelines.summary_native import notes

    anchor = "001.01"
    raw = (
        f"## World\n- [THREAT] **The hydra** — {body} [ch 001 / {anchor}]\n"
        f'  @support {json.dumps(dict(assertion=excerpt if accepted else body, chapter=1, target=anchor, excerpt=excerpt))}'
    )
    chapter = notes.Chapter(1, Path("source.md"), f"## Scenes\n### {anchor} The scene\n\n{excerpt}\n", {anchor})
    checked = notes.check_chunk(raw, [chapter])
    assert bool(checked.kept("world")) is accepted
    if not accepted:
        assert checked.drops[0].reason.startswith("unsupported-claim")


@pytest.mark.parametrize(("body", "excerpt", "accepted"), [
    ("It collapses at dawn.", "It collapses at dawn.", False),
    ("It collapses at dawn.", "The north gate collapses at dawn.", True),
    ("Mira warns the magistrate.", "Mira warns the magistrate.", True),
])
def test_thread_heading_resolves_pronouns_but_preserves_explicit_actor(body, excerpt, accepted):
    from pipelines.summary_native import notes

    target = "001.01"
    raw = (
        f"## Threads\n- [ADVANCED] **The north gate** — {body} [ch 001 / {target}]\n"
        f'  @support {json.dumps(dict(assertion=excerpt if accepted else body, chapter=1, target=target, excerpt=excerpt))}'
    )
    chapter = notes.Chapter(1, Path("source.md"), f"## Scenes\n### {target} The scene\n\n{excerpt}\n", {target})
    checked = notes.check_chunk(raw, [chapter])
    assert bool(checked.kept("thread")) is accepted


@pytest.mark.parametrize(("subject", "accepted"), [("Signet ring", True), ("Silver crown", False)])
def test_world_item_can_be_the_object_of_a_preposition(subject, accepted):
    from pipelines.summary_native import notes

    excerpt = "Nobody could say what became of the signet ring."
    metadata = dict(assertion=excerpt, chapter=4, target="004.02", excerpt=excerpt)
    raw = (f"## World\n- [ITEM] **{subject}** — Nobody could say what became of it. [ch 004 / 004.02]\n"
           f"  @support {json.dumps(metadata)}")
    chapter = notes.Chapter(4, Path("source.md"), f"## Scenes\n### 004.02 The ring\n\n{excerpt}\n", {"004.02"})
    assert bool(notes.check_chunk(raw, [chapter]).kept("world")) is accepted


@pytest.mark.parametrize(("status", "excerpt", "source", "accepted"), [
    ("Alive", "Mira was alive.", "Mira was alive. Mira later died.", False),
    ("Alive", "Mira was alive.", "Mira was alive. She later died.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira died previously.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin killed Mira.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira might have died.", True),
    ("Alive", "Mira was alive.", "Mira was alive. A guard died.", True),
    ("Alive", "Mira was alive.", "Mira was alive.", True),
    ("Alive", "Mira was once alive.", "Mira was once alive.", False),
    ("Dead", "Mira was dead.", "Mira was dead. Mira returned to life.", False),
    ("Alive", "Mira was dead. Mira is alive.", "Mira was dead. Mira is alive.", True),
])
def test_current_status_must_use_the_last_attested_state(status, excerpt, source, accepted):
    from pipelines.summary_native import notes

    target = "001.01"
    assertion = f"Mira is {status.lower()}."
    raw = (
        f"## NPC Status\n- Mira | {status} | — | — [ch 001 / {target}]\n"
        f'  @support {json.dumps(dict(assertion=assertion, chapter=1, target=target, excerpt=excerpt))}'
    )
    chapter = notes.Chapter(1, Path("source.md"), f"## Scenes\n### {target} The scene\n\n{source}\n", {target})
    checked = notes.check_chunk(raw, [chapter])
    assert bool(checked.kept("status_row")) is accepted
