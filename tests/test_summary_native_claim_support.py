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
    # #705: coordinated narrated death + reported speech in either clause order,
    # while keeping reported/indirect speech deaths distinct from narrated deaths.
    ("Alive", "Mira was alive.", "Mira was alive. Mira died in the battle and Borin reported her death.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Borin reported the ambush and Mira died in the battle.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira was killed in the battle and Borin reported her death.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Borin reported that Mira died in the battle.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin reported that Mira fought and died.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin said Mira died and Jory fled.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin said Jory fled and Mira died.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin said Mira fought and Mira died.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin reported the ambush failed and Mira died.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin reported her death.", True),
    ("Alive", "Mira was alive.", "Mira was alive. Borin reported the ambush and the assassin killed Mira.", False),
    ("Dead", "Mira was dead.", "Mira was dead. Borin reported the ambush and the cleric revived Mira.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira died in the battle and Borin claimed her ring.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira died in the battle and Borin doubted the rumor.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Borin fled the ambush and Mira died in the battle.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Borin claimed the prize and Mira died in the battle.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira was dead in the crypt.", False),
    ("Dead", "Mira was dead.", "Mira was dead. Mira is alive at the temple.", False),
    ("Imprisoned", "Mira was imprisoned.", "Mira was imprisoned. Mira died.", False),
    ("Alive", "Mira was alive.", "Mira was alive. Mira died in the battle and Borin reported her death. Mira was revived.", True),
    ("Dead", "Mira was dead.", "Mira was dead. Borin reported the ambush and Mira was revived.", False),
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
    if not accepted:
        assert checked.drops[0].reason.startswith(f"unsupported-claim [ch 001 / {target}]")
        if "once alive" not in source:
            assert "a later observation changes this status" in checked.drops[0].reason


def test_end_of_chunk_status_checks_later_admitted_scenes_without_affecting_events():
    from pipelines.summary_native import notes

    text = (
        "## Scenes\n"
        "### 001.01 Opening\n\nMira is alive.\n\n"
        "### 001.02 Ambush\n\nMira died.\n"
    )
    chapter = notes.Chapter(1, Path("source.md"), text, {"001.01", "001.02"})
    raw = (
        "## Events\n"
        "- Mira is alive. [ch 001 / 001.01]\n"
        '  @support {"assertion":"Mira is alive.","chapter":1,"target":"001.01","excerpt":"Mira is alive."}\n'
        "## Concluded\n- (none)\n"
        "## Threads\n- (none)\n"
        "## NPC Status\n"
        "- Mira | Alive | — | — [ch 001 / 001.01]\n"
        '  @support {"assertion":"Mira is alive","chapter":1,"target":"001.01","excerpt":"Mira is alive."}\n'
        "## World\n- (none)\n"
        "## Party\n- (none)\n"
    )
    checked = notes.check_chunk(raw, [chapter])
    assert len(checked.kept("event")) == 1
    assert checked.kept("status_row") == []
    assert len(checked.drops) == 1
    assert checked.drops[0].reason.startswith("unsupported-claim [ch 001 / 001.02]")
    assert "a later observation changes this status" in checked.drops[0].reason


def test_later_resurrection_supersedes_intermediate_death_across_scenes():
    from pipelines.summary_native import notes

    text = (
        "## Scenes\n"
        "### 001.01 Opening\n\nMira is alive.\n\n"
        "### 001.02 Ambush\n\nMira was dead.\n\n"
        "### 001.03 Revival\n\nMira was revived.\n"
    )
    chapter = notes.Chapter(1, Path("source.md"), text, {"001.01", "001.02", "001.03"})
    raw_alive = (
        "## NPC Status\n"
        "- Mira | Alive | — | — [ch 001 / 001.01]\n"
        '  @support {"assertion":"Mira is alive","chapter":1,"target":"001.01","excerpt":"Mira is alive."}\n'
    )
    raw_dead = (
        "## NPC Status\n"
        "- Mira | Dead | — | — [ch 001 / 001.02]\n"
        '  @support {"assertion":"Mira is dead","chapter":1,"target":"001.02","excerpt":"Mira was dead."}\n'
    )
    kept_alive = notes.check_chunk(raw_alive, [chapter])
    assert len(kept_alive.kept("status_row")) == 1
    assert not kept_alive.drops

    dropped_dead = notes.check_chunk(raw_dead, [chapter])
    assert dropped_dead.kept("status_row") == []
    assert dropped_dead.drops[0].reason.startswith("unsupported-claim [ch 001 / 001.03]")
    assert "a later observation changes this status" in dropped_dead.drops[0].reason


def test_session_end_and_later_chapter_supersede_earlier_status_rows():
    from pipelines.summary_native import notes

    ch1 = notes.Chapter(
        1, Path("001.md"),
        (
            "## Scenes\n### 001.01 Opening\n\nMira is alive.\n\n"
            "## Memorable Moments\n\nMira is alive.\n\n"
            "## NPCs\n\n### Mira\nMira is alive.\n\n"
            "## Session-End State\n\nMira is dead.\n"
        ),
        {"001.01", "moment", "npcs", "end"},
    )
    for target in ("001.01", "moment", "npcs"):
        raw = (
            f"## NPC Status\n- Mira | Alive | — | — [ch 001 / {target}]\n"
            f'  @support {json.dumps(dict(assertion="Mira is alive", chapter=1, target=target, excerpt="Mira is alive."))}'
        )
        checked = notes.check_chunk(raw, [ch1])
        assert checked.kept("status_row") == [], target
        assert checked.drops[0].reason.startswith("unsupported-claim [ch 001 / end]"), target

    # Multi-chapter chunk: ch 2 revives Mira after ch 1 end had her dead.
    ch2 = notes.Chapter(2, Path("002.md"), "## Scenes\n### 002.01 Revival\n\nMira was revived.\n", {"002.01"})
    raw_dead = (
        "## NPC Status\n- Mira | Dead | — | — [ch 001 / end]\n"
        '  @support {"assertion":"Mira is dead","chapter":1,"target":"end","excerpt":"Mira is dead."}\n'
    )
    checked_multi = notes.check_chunk(raw_dead, [ch1, ch2])
    assert checked_multi.kept("status_row") == []
    assert checked_multi.drops[0].reason.startswith("unsupported-claim [ch 002 / 002.01]")


@pytest.mark.parametrize(("tag", "sentence", "accepted"), [
    ("OPENED", "The party began its search for the crown.", True),
    ("ADVANCED", "The party continued its search for the crown.", True),
    ("RESOLVED", "The party began its search for the crown.", False),
    ("ABANDONED", "The party began its search for the crown.", False),
    ("RESOLVED", "The party continued its search for the crown.", False),
    ("ABANDONED", "The party continued its search for the crown.", False),
    ("RESOLVED", "The party is still searching for the crown.", False),
    ("RESOLVED", "The party set out to find the crown.", False),
    ("RESOLVED", "The party planned to recover the crown.", False),
    ("RESOLVED", "The party learned of the missing crown.", False),
    ("RESOLVED", "The party accepted the quest for the crown.", False),
    ("RESOLVED", "The party arrived at the ruins.", False),
    ("RESOLVED", "The party did not recover the crown.", False),
    ("RESOLVED", "The party failed to recover the crown.", False),
    ("RESOLVED", "The party never found the crown.", False),
    ("RESOLVED", "The party might recover the crown.", False),
    ("RESOLVED", "The party abandoned the quest.", False),
    ("RESOLVED", "The party refused to abandon the quest.", False),
    ("RESOLVED", "The party began its search for the crown and did not recover it.", False),
    ("RESOLVED", "The party began its search for the crown and has not yet recovered it.", False),
    ("RESOLVED", "The party is still searching; the crown has not been recovered.", False),
    ("RESOLVED", "The party is still searching and hasn't found the crown.", False),
    ("RESOLVED", "The party began its search for the broken crown.", False),
    ("RESOLVED", "The party began its search for the captured prince.", False),
    ("RESOLVED", "The party returned to town to continue searching for the crown.", False),
    ("RESOLVED", "The party began its search and found no trace of the crown.", False),
    ("RESOLVED", "Borin claimed the party recovered the crown and returned home.", False),
    ("RESOLVED", "The party recovered the crown.", True),
    ("RESOLVED", "The party began its search for the crown and recovered it.", True),
    ("RESOLVED", "The seal is mended at the ridge.", True),
    ("ABANDONED", "The party recovered the crown.", False),
    ("ABANDONED", "The party abandoned its search for the crown.", True),
    ("ABANDONED", "The party gave up searching for the crown.", True),
    ("ABANDONED", "The party called off the hunt for the crown.", True),
    ("ABANDONED", "The party decided not to pursue the crown.", True),
    ("ABANDONED", "The party refused to abandon its search for the crown.", False),
    ("ABANDONED", "The party never abandoned its search for the crown.", False),
    ("ABANDONED", "The party has not abandoned its search for the crown.", False),
    ("ABANDONED", "The party never gave up searching for the crown.", False),
    ("ABANDONED", "The party didn't abandon its search for the crown.", False),
    ("ABANDONED", "The party refused to walk away from the quest.", False),
    ("ABANDONED", "The party planned to abandon its search for the crown.", False),
    ("ABANDONED", "The party might abandon its search for the crown.", False),
    ("ABANDONED", "The party refused to surrender and continued searching for the crown.", False),
    ("ABANDONED", "The party decided not to wait and began the search.", False),
    ("ABANDONED", "The party moved on to the next room to search for the crown.", False),
])
def test_thread_closure_tags_require_supported_closure(tag, sentence, accepted):
    from pipelines.summary_native import notes

    target = "001.01"
    raw = (
        f"## Threads\n- [{tag}] **Recover the crown** — {sentence} [ch 001 / {target}]\n"
        f'  @support {json.dumps(dict(assertion=sentence, chapter=1, target=target, excerpt=sentence))}'
    )
    chapter = notes.Chapter(1, Path("source.md"), f"## Scenes\n### {target} The scene\n\n{sentence}\n", {target})
    checked = notes.check_chunk(raw, [chapter])
    assert bool(checked.kept("thread")) is accepted
    if not accepted:
        assert checked.drops[0].reason.startswith("unsupported-claim")


@pytest.mark.parametrize("closure_tag", ["RESOLVED", "ABANDONED"])
def test_unsupported_closure_tag_cannot_close_an_open_thread_through_attach(closure_tag):
    from pipelines.summary_native import notes, thread_attach

    ch1 = notes.Chapter(
        1, Path("001.md"),
        "## Scenes\n### 001.01 Opening\n\nThe party learned of the missing crown.\n",
        {"001.01"},
    )
    ch2 = notes.Chapter(
        2, Path("002.md"),
        "## Scenes\n### 002.01 Search\n\nThe party began its search for the crown.\n",
        {"002.01"},
    )
    raw1 = (
        "## Threads\n- [OPENED] **Recover the crown** — The party learned of the missing crown. [ch 001 / 001.01]\n"
        '  @support {"assertion":"The party learned of the missing crown.","chapter":1,"target":"001.01","excerpt":"The party learned of the missing crown."}\n'
    )
    raw2 = (
        f"## Threads\n- [{closure_tag}] **Recover the crown** — The party began its search for the crown. [ch 002 / 002.01]\n"
        '  @support {"assertion":"The party began its search for the crown.","chapter":2,"target":"002.01","excerpt":"The party began its search for the crown."}\n'
    )
    cc1 = notes.check_chunk(raw1, [ch1])
    cc2 = notes.check_chunk(raw2, [ch2])
    assert len(cc1.kept("thread")) == 1
    assert cc2.kept("thread") == []
    assert cc2.drops and cc2.drops[0].reason.startswith("unsupported-claim")

    registry = {"version": 1, "threads": [{"id": "recover-crown", "title": "Recover the crown", "status": "open", "aliases": []}]}
    attached = thread_attach.attach([cc1, cc2], registry)
    assert attached.threads["recover-crown"].open is True
    assert [t.id for t in attached.open_threads] == ["recover-crown"]

    # Contrast: a genuinely supported closure note in ch 2 DOES close the thread.
    closing_sentence = (
        "The party recovered the crown." if closure_tag == "RESOLVED"
        else "The party abandoned its search for the crown."
    )
    ch2_closed = notes.Chapter(
        2, Path("002.md"),
        f"## Scenes\n### 002.01 Outcome\n\n{closing_sentence}\n",
        {"002.01"},
    )
    raw2_closed = (
        f"## Threads\n- [{closure_tag}] **Recover the crown** — {closing_sentence} [ch 002 / 002.01]\n"
        f'  @support {json.dumps(dict(assertion=closing_sentence, chapter=2, target="002.01", excerpt=closing_sentence))}\n'
    )
    cc2_closed = notes.check_chunk(raw2_closed, [ch2_closed])
    assert len(cc2_closed.kept("thread")) == 1
    attached_closed = thread_attach.attach([cc1, cc2_closed], registry)
    assert attached_closed.threads["recover-crown"].open is False


@pytest.mark.parametrize(("source", "accepted"), [
    ('Mira was alive. "Stay back!" Mira died in the battle.', False),
    ('Mira was alive. Borin said, "Stay back." Mira died in the battle.', False),
    ('Mira was alive. Mira died in the battle and Borin said, "She is gone."', False),
    ('Mira was alive. Borin said, "Mira died in the battle."', True),
    ('Mira was alive. If Borin shouts, "Go!" Mira dies.', True),
    ('Mira was alive. When Borin says "Go!" Mira dies.', True),
])
def test_vital_state_respects_quote_boundaries_from_734(source, accepted):
    from pipelines.summary_native import notes

    target = "001.01"
    raw = (
        f"## NPC Status\n- Mira | Alive | — | — [ch 001 / {target}]\n"
        f'  @support {json.dumps(dict(assertion="Mira is alive.", chapter=1, target=target, excerpt="Mira was alive."))}'
    )
    chapter = notes.Chapter(1, Path("source.md"), f"## Scenes\n### {target} The scene\n\n{source}\n", {target})
    checked = notes.check_chunk(raw, [chapter])
    assert bool(checked.kept("status_row")) is accepted


@pytest.mark.parametrize(("tag", "context", "claim", "excerpt", "accepted"), [
    ("RESOLVED", '"Hold on!" Mira opens the gate.', "Mira opens the gate.", "Mira opens the gate.", True),
    ("RESOLVED", 'Borin said, "Start here." The party recovered the crown.', "The party recovered the crown.", "The party recovered the crown.", True),
    ("RESOLVED", 'Borin said, "The party recovered the crown."', 'Borin said, "The party recovered the crown."', 'Borin said, "The party recovered the crown."', False),
    ("RESOLVED", '"The party recovered the crown."', '"The party recovered the crown."', '"The party recovered the crown."', False),
    ("RESOLVED", 'Borin said, "We recovered the crown." The party began its search.', "The party began its search.", "The party began its search.", False),
    ("ABANDONED", 'Borin said, "Wait." The party abandoned its search for the crown.', "The party abandoned its search for the crown.", "The party abandoned its search for the crown.", True),
    ("ABANDONED", 'Borin said, "We abandoned the search."', 'Borin said, "We abandoned the search."', 'Borin said, "We abandoned the search."', False),
])
def test_thread_closure_respects_quote_boundaries_from_734(tag, context, claim, excerpt, accepted):
    from pipelines.summary_native import notes

    target = "001.01"
    scene = f"### {target} The scene\n\n{context}\n"
    raw = (
        f"## Threads\n- [{tag}] **Recover the crown** — {claim} [ch 001 / {target}]\n"
        f'  @support {json.dumps(dict(assertion=claim, chapter=1, target=target, excerpt=excerpt, offset=scene.index(excerpt)))}'
    )
    chapter = notes.Chapter(1, Path("source.md"), f"## Scenes\n{scene}", {target})
    checked = notes.check_chunk(raw, [chapter])
    assert bool(checked.kept("thread")) is accepted
