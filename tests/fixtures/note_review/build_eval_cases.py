"""One-off generator for the note-review evaluation cases (spec 060, FR-009, research R12).

The extraction check used to decide, by code, whether a note's wording matched its evidence. Spec 060
retires that comparison; the *judgement* it embodied moves to a reviewer model. This script preserves
every case the retired rules decided, as labelled evaluation data, BEFORE the tests that exercise them
are deleted.

It collects pytest items in-process from the four sources below, maps each item's parameters through
a per-test adapter into the evaluation-case schema (data-model.md, "Evaluation case"), adds the 14
Storm Giants rows (hand-checked in #641), and writes:

* ``pipelines/summary_native/data/note_review_eval.json``
* ``tests/fixtures/note_review/source_tests.json`` (pytest node id -> number of cases it produced)

Labels. ``label_source`` is ``derived`` for a case taken from a retired rule's accept or reject
(``expected`` == ``derived_expected``; a case the rule DROPPED is ``NOT SUPPORTED``, one it KEPT is
``SUPPORTED``), and ``storm_giants`` for the hand-checked rows. Derived cases are never part of the
bar (``in_bar: false``).

A case is emitted only when the reviewer can see what decided the old rule. Several tests differ only
in a source ``offset`` or in which of two identical-looking attachments carries which assertion; the
evaluation-case schema has no offset and no assertion, so such a pair would be two cases with identical
inputs and opposite labels. For each such pair only the KEPT variant is emitted and the DROPPED variant
is recorded with 0 cases in ``source_tests.json``. Tests that check only the structure of the
``@support`` attachment (orphans, malformed JSON, repeated headings) decide nothing about meaning and
are likewise recorded with 0 cases; their behaviour stays covered by ``tests/test_summary_native_notes.py``.

THIS SCRIPT CAN ONLY RUN BEFORE the old tests are deleted (T021): its sources are those tests, read
through pytest's collection API. It is kept as the record of how the cases were derived. Run it from
the repository root, with the worktree on ``PYTHONPATH``:

    PYTHONPATH=$PWD python tests/fixtures/note_review/build_eval_cases.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
OUT_CASES = ROOT / "pipelines/summary_native/data/note_review_eval.json"
OUT_SOURCES = ROOT / "tests/fixtures/note_review/source_tests.json"

SOURCES = [
    "tests/test_summary_native_claim_support.py",
    "tests/test_summary_native_quote_boundaries.py",
    "tests/test_summary_native_notes.py::TestClaimSupport",
    "tests/test_summary_native_routes.py::test_extract_launcher_exposes_cli_support_drops",
]
SUP, NOT = "SUPPORTED", "NOT SUPPORTED"


def verdict(accepted: bool) -> str:
    return SUP if accepted else NOT


def cite(chapter: int, target: str) -> str:
    return f"[ch {chapter:03d} / {target}]"


def scene(target: str, text: str, heading: str = "The scene") -> str:
    """A scene target as ``notes.target_text`` returns it: the ``###`` heading line, then the body."""
    return f"### {target} {heading}\n\n{text}"


def target(chapter: int, name: str, text: str) -> dict:
    return {"citation": cite(chapter, name), "text": text}


def bullet(body: str, chapter: int = 1, name: str = "001.01") -> str:
    return f"- {body} {cite(chapter, name)}"


def case(node: str, label: str, category: str, kind: str, text: str, targets: list[dict], excerpts: list[str],
         accepted: bool, *, tag=None, status=None, location=None, disposition=None, aliases=None) -> dict:
    return {
        "id": label,
        "category": category,
        "label_source": "derived",
        "source_test": node,
        "in_bar": False,
        "note": {"kind": kind, "text": text, "tag": tag, "status": status, "location": location,
                 "disposition": disposition},
        "targets": targets,
        "excerpts": excerpts,
        "aliases": dict(aliases or {}),
        "expected": verdict(accepted),
        "derived_expected": verdict(accepted),
    }


def event(node, label, category, claim, context, excerpt, accepted, *, aliases=None, chapter=1, name="001.01"):
    return case(node, label, category, "event", bullet(claim, chapter, name),
                [target(chapter, name, context)], [excerpt], accepted, aliases=aliases)


def status_row(node, label, status, excerpt, source, accepted, *, name="001.01", text=None, targets=None):
    return case(node, label, "vital_state", "status_row", bullet(f"Mira | {status} | — | —", 1, name),
                targets or [target(1, name, text if text is not None else scene(name, source))], [excerpt],
                accepted, status=status, location="—", disposition="—")


def thread(node, label, tag, sentence, context, accepted, *, excerpt=None, category="closure",
           chapter=1, name="001.01", title="Recover the crown"):
    return case(node, label, category, "thread", bullet(f"[{tag}] **{title}** — {sentence}", chapter, name),
                [target(chapter, name, context)], [excerpt if excerpt is not None else sentence], accepted, tag=tag)


# ── adapters: pytest item -> list of cases ──────────────────────────────────────────────────────────
# Each takes (node, label, params) and returns a list of cases (possibly empty, see the module docstring).

def a_storm_giants(node, label, p):
    row = p["case"]
    out = []
    for which, accepted in (("bad", False), ("good", True)):
        r = row[which]
        chapter = int(r["source"][:3])
        c = case(node, f"sg-{row['id']}-{which}", "storm_giants", "event", bullet(r["text"], chapter, r["target"]),
                 [target(chapter, r["target"], r["context"])], [r["excerpt"]], accepted)
        c.update(label_source="storm_giants", in_bar=True, derived_expected=None)
        out.append(c)
    return out


def a_bounded(node, label, p):
    claim, excerpt, context, aliases, accepted = (p[k] for k in ("claim", "excerpt", "context", "aliases", "accepted"))
    return [event(node, label, "paraphrase", claim, context or excerpt, excerpt, accepted, aliases=aliases)]


def a_each_assertion(node, label, p):
    claim = "Mira hits Jory; Mira opens the gate."
    both = case(node, f"{label}-both", "paraphrase", "event", bullet(claim + "", 1, "001.01").replace(
        " [ch 001 / 001.01]", " [ch 001 / 001.01; ch 001 / 001.02]"),
        [target(1, "001.01", "Mira hit Jory."), target(1, "001.02", "Mira opened the gate.")],
        ["Mira hit Jory.", "Mira opened the gate."], True)
    # The dropped variant (only the first assertion attached) shows the reviewer the same cited targets
    # and excerpts as a partly missing one; with the second excerpt absent the reviewer sees only half.
    half = case(node, f"{label}-first-only", "paraphrase", "event", bullet(claim, 1, "001.01").replace(
        " [ch 001 / 001.01]", " [ch 001 / 001.01; ch 001 / 001.02]"),
        [target(1, "001.01", "Mira hit Jory."), target(1, "001.02", "Mira opened the gate.")],
        ["Mira hit Jory."], False)
    return [both, half]


def a_offset_resolved(node, label, p):
    context = "Ren says she escapes.\nShe escapes."
    return [event(node, label, "paraphrase", "She escapes.", context.lower(), "she escapes.", True)]


def a_heading_fragment(node, label, p):
    excerpt = "A drow outpost."
    context = "## Locations\n\n### Velkynvelve\n\n" + excerpt
    return [event(node, label, "qualifier", p["claim"], context, excerpt, p["accepted"], name="locations")]


def a_threat_heading(node, label, p):
    body, excerpt, accepted = p["body"], p["excerpt"], p["accepted"]
    return [case(node, label, "actor", "world", bullet(f"[THREAT] **The hydra** — {body}"),
                 [target(1, "001.01", scene("001.01", excerpt))], [excerpt], accepted, tag="THREAT")]


def a_thread_heading(node, label, p):
    body, excerpt, accepted = p["body"], p["excerpt"], p["accepted"]
    return [case(node, label, "actor", "thread", bullet(f"[ADVANCED] **The north gate** — {body}"),
                 [target(1, "001.01", scene("001.01", excerpt))], [excerpt], accepted, tag="ADVANCED")]


def a_world_item(node, label, p):
    excerpt = "Nobody could say what became of the signet ring."
    return [case(node, label, "actor", "world",
                 bullet(f"[ITEM] **{p['subject']}** — Nobody could say what became of it.", 4, "004.02"),
                 [target(4, "004.02", scene("004.02", excerpt, "The ring"))], [excerpt], p["accepted"], tag="ITEM")]


def a_status(node, label, p):
    return [status_row(node, label, p["status"], p["excerpt"], p["source"], p["accepted"])]


def a_end_of_chunk(node, label, p):
    t = target(1, "001.01", scene("001.01", "Mira is alive.", "Opening"))
    return [
        case(node, f"{label}-event", "vital_state", "event", bullet("Mira is alive."), [t], ["Mira is alive."], True),
        status_row(node, f"{label}-status", "Alive", "Mira is alive.", None, False, targets=[t]),
    ]


def a_resurrection(node, label, p):
    alive = target(1, "001.01", scene("001.01", "Mira is alive.", "Opening"))
    dead = target(1, "001.02", scene("001.02", "Mira was dead.", "Ambush"))
    return [
        status_row(node, f"{label}-alive", "Alive", "Mira is alive.", None, True, targets=[alive]),
        status_row(node, f"{label}-dead", "Dead", "Mira was dead.", None, False, name="001.02", targets=[dead]),
    ]


def a_session_end(node, label, p):
    bodies = {
        "001.01": scene("001.01", "Mira is alive.", "Opening"),
        "moment": "## Memorable Moments\n\nMira is alive.",
        "npcs": "## NPCs\n\n### Mira\nMira is alive.",
    }
    out = [status_row(node, f"{label}-{name}", "Alive", "Mira is alive.", None, False, name=name,
                      targets=[target(1, name, text)]) for name, text in bodies.items()]
    out.append(status_row(node, f"{label}-end-dead", "Dead", "Mira is dead.", None, False, name="end",
                          targets=[target(1, "end", "## Session-End State\n\nMira is dead.")]))
    return out


def a_closure_tag(node, label, p):
    sentence = p["sentence"]
    return [thread(node, label, p["tag"], sentence, scene("001.01", sentence), p["accepted"])]


def a_closure_attach(node, label, p):
    tag = p["closure_tag"]
    opened = "The party learned of the missing crown."
    began = "The party began its search for the crown."
    closing = "The party recovered the crown." if tag == "RESOLVED" else "The party abandoned its search for the crown."
    return [
        thread(node, f"{label}-opened", "OPENED", opened, scene("001.01", opened, "Opening"), True),
        thread(node, f"{label}-unsupported-{tag.lower()}", tag, began, scene("002.01", began, "Search"), False,
               chapter=2, name="002.01"),
        thread(node, f"{label}-supported-{tag.lower()}", tag, closing, scene("002.01", closing, "Outcome"), True,
               chapter=2, name="002.01"),
    ]


def a_vital_quote(node, label, p):
    return [status_row(node, label, "Alive", "Mira was alive.", p["source"], p["accepted"])]


def a_closure_quote(node, label, p):
    return [thread(node, label, p["tag"], p["claim"], scene("001.01", p["context"]), p["accepted"],
                   excerpt=p["excerpt"], category="quote_boundary")]


def a_literal_narration(node, label, p):
    claim = "Ren opens the gate."
    return [event(node, label, "quote_boundary", claim, p["prefix"] + claim, claim, True)]


def a_checked_event_after_quote(node, label, p):
    assertion = ("Gai explains that the companions will be sold into the city as slaves "
                 "for the Arena, find the Tinfellows, and he will help orchestrate an escape.")
    context = scene("004.02", '"Gai has a plan." ' + assertion, "The plan")
    return [event(node, label, "quote_boundary", assertion, context, assertion, True, chapter=4, name="004.02")]


def a_dialogue_boundaries(node, label, p):
    return [event(node, label, "quote_boundary", p["claim"], p["context"], p["excerpt"], False)]


def a_dialogue_regressions(node, label, p):
    return [event(node, label, "quote_boundary", p["claim"], p["context"], p["excerpt"], p["accepted"])]


def a_repeated_quote(node, label, p):
    # offset 23 is the narrated repeat (kept); offsets 1 and None are the quoted one and an ambiguous
    # excerpt, whose reviewer-visible inputs are identical to it.
    if not p["accepted"]:
        return []
    claim = "Mira opens the gate."
    return [event(node, label, "quote_boundary", claim, '"Mira opens the gate." Mira opens the gate.', claim, True)]


def a_narrated_suffix(node, label, p):
    claim = "Mira is alive."
    context = '"Hold on!" Mira is alive. She dies.'
    t = [target(1, "001.01", context)]
    if p["current_state"]:
        return [case(node, label, "vital_state", "status_row", bullet("Mira | Alive | — | —"), t, [claim], False,
                     status="Alive", location="—", disposition="—")]
    return [event(node, label, "vital_state", claim, context, claim, True)]


def a_wider_excerpt(node, label, p):
    context = '"Hold on!" Mira opens the gate.'
    return [event(node, label, "quote_boundary", "Mira opens the gate.", context, context, True)]


def _chapter_event(node, label, bullet_text, kind, chapter_text, excerpt, accepted, *, name="002.01", **kw):
    return case(node, label, kw.pop("category", "paraphrase"), kind, bullet_text,
                [target(2, name, chapter_text)], [excerpt], accepted, **kw)


def a_support_separate(node, label, p):
    section, bul, assertion = p["section"], p["bullet"], p["assertion"]
    kinds = {"Events": "event", "Concluded": "concluded", "Threads": "thread", "Status": "status_row",
             "World": "world", "Party": "party"}
    kw = {}
    if section == "Threads":
        kw["tag"] = "RESOLVED"
    elif section == "Status":
        kw.update(status="Alive", location="—", disposition="—")
    elif section == "World":
        kw["tag"] = "LOCATION"
    elif "[LEVEL]" in bul:
        kw["tag"] = "LEVEL"
    return [_chapter_event(node, label, f"{bul} {cite(2, '002.01')}", kinds[section], scene("002.01", assertion + "."),
                           assertion, True, **kw)]


def a_compound(node, label, p):
    if p["swapped"]:  # same cited text and excerpts as the kept variant; only the assertions were swapped
        return []
    left, right = "Mira escaped.", "Borin opened the gate."
    return [case(node, label, "paraphrase", "event",
                 "- Mira escaped and Borin opened the gate. [ch 002 / 002.01; ch 002 / 002.02]",
                 [target(2, "002.01", scene("002.01", left)), target(2, "002.02", scene("002.02", right))],
                 [left, right], True)]


def a_multi_target(node, label, p):
    first, second = 'Mira says "Open the gate".', "Ellis lights the fire."
    return [case(node, label, "paraphrase", "event",
                 '- Mira says "Open the gate"; Ellis lights the fire. [ch 002 / 002.01; ch 002 / 002.02]',
                 [target(2, "002.01", scene("002.01", first)), target(2, "002.02", scene("002.02", second))],
                 ['Mira says "Open the gate"', "Ellis lights the fire"], True)]


def a_bound_subject(node, label, p):
    section, bul = p["section"], p["bullet"]
    source = "Ellis is a prisoner." if section == "World" else "Ellis believes the door is trapped."
    kw = {"tag": "NPC"} if section == "World" else {}
    return [_chapter_event(node, label, f"{bul} {cite(2, '002.01')}", section.lower(), scene("002.01", source),
                           source, False, category="actor", **kw)]


def a_alias(node, label, p):
    source = "Mira Swift opens the gate."
    t = scene("002.01", source)
    text = f"- The Keeper opens the gate. {cite(2, '002.01')}"
    return [
        case(node, f"{label}-no-alias", "actor", "event", text, [target(2, "002.01", t)], [source], False),
        case(node, f"{label}-alias", "actor", "event", text, [target(2, "002.01", t)], [source], True,
             aliases={"the keeper": "Mira Swift"}),
    ]


def a_routes(node, label, p):
    supported = "Sarith watches the party through the bars."
    unsupported = "Ilvara watches the party through the bars."
    return [
        _chapter_event(node, f"{label}-supported", f"- {supported} {cite(2, '002.01')}", "event", supported, supported,
                       True, category="actor"),
        _chapter_event(node, f"{label}-unsupported", f"- {unsupported} {cite(2, '002.01')}", "event", supported, supported,
                       False, category="actor"),
    ]


def none(node, label, p):
    return []  # structure of the @support attachment only; see the module docstring


ADAPTERS = {
    # test_summary_native_claim_support.py
    "test_storm_giants_reviewed_pairs": a_storm_giants,
    "test_bounded_comparison": a_bounded,
    "test_each_assertion_must_be_independently_supported": a_each_assertion,
    "test_explicit_offset_disambiguates_repeated_excerpts": a_offset_resolved,
    "test_local_heading_qualifies_fragment": a_heading_fragment,
    "test_threat_heading_binds_an_implicit_actor": a_threat_heading,
    "test_thread_heading_resolves_pronouns_but_preserves_explicit_actor": a_thread_heading,
    "test_world_item_can_be_the_object_of_a_preposition": a_world_item,
    "test_current_status_must_use_the_last_attested_state": a_status,
    "test_end_of_chunk_status_checks_later_admitted_scenes_without_affecting_events": a_end_of_chunk,
    "test_later_resurrection_supersedes_intermediate_death_across_scenes": a_resurrection,
    "test_session_end_and_later_chapter_supersede_earlier_status_rows": a_session_end,
    "test_thread_closure_tags_require_supported_closure": a_closure_tag,
    "test_unsupported_closure_tag_cannot_close_an_open_thread_through_attach": a_closure_attach,
    "test_vital_state_respects_quote_boundaries_from_734": a_vital_quote,
    "test_thread_closure_respects_quote_boundaries_from_734": a_closure_quote,
    # test_summary_native_quote_boundaries.py
    "test_literal_narration_after_dialogue_keeps_its_own_support": a_literal_narration,
    "test_checked_event_after_quoted_sentence_is_not_dropped": a_checked_event_after_quote,
    "test_dialogue_boundaries_do_not_admit_questions_or_remove_scope": a_dialogue_boundaries,
    "test_dialogue_boundary_review_regressions": a_dialogue_regressions,
    "test_repeated_quote_cannot_borrow_the_narration_offset": a_repeated_quote,
    "test_narrated_suffix_retains_position_for_later_pronoun_status": a_narrated_suffix,
    "test_wider_excerpt_can_support_narration_after_dialogue": a_wider_excerpt,
    # test_summary_native_notes.py::TestClaimSupport
    "test_support_is_separate_from_the_note": a_support_separate,
    "test_compound_note_requires_each_attachment_to_support_its_own_assertion": a_compound,
    "test_orphan_and_malformed_attachments_do_not_support_next_bullet": none,
    "test_excerpt_must_occur_at_its_cited_target": none,
    "test_repeated_excerpt_needs_position": none,
    "test_multi_target_note_and_dialogue": a_multi_target,
    "test_bad_dialogue_precedes_invalid_attachment": none,
    "test_labeled_assertion_remains_bound_to_its_subject": a_bound_subject,
    "test_admitted_alias_references_the_same_person": a_alias,
    "test_orphan_report_omits_unvalidated_excerpt": none,
    "test_citation_and_attachment_without_an_assertion_are_insufficient": none,
    "test_an_attachment_cannot_cross_a_repeated_heading": none,
    # test_summary_native_routes.py
    "test_extract_launcher_exposes_cli_support_drops": a_routes,
}


class Collector:
    def __init__(self):
        self.items = []

    def pytest_collection_modifyitems(self, items):
        self.items = list(items)


def collect() -> list:
    collector = Collector()
    code = pytest.main(["--collect-only", "-q", "-p", "no:cacheprovider", *SOURCES], plugins=[collector])
    if code not in (0, pytest.ExitCode.OK):
        raise SystemExit(f"collection failed with exit code {int(code)}")
    return collector.items


def main() -> None:
    items = collect()
    cases: list[dict] = []
    per_test: dict[str, int] = {}
    seen_ids: set[str] = set()
    counters: dict[str, int] = {}
    for item in items:
        name = item.originalname
        adapter = ADAPTERS.get(name)
        if adapter is None:
            raise SystemExit(f"no adapter for collected test {item.nodeid}")
        counters[name] = counters.get(name, 0) + 1
        label = f"{name.removeprefix('test_')[:48]}.{counters[name]:02d}"
        params = dict(item.callspec.params) if hasattr(item, "callspec") else {}
        made = adapter(item.nodeid, label, params)
        for c in made:
            if c["id"] in seen_ids:
                raise SystemExit(f"duplicate case id {c['id']}")
            seen_ids.add(c["id"])
        per_test[item.nodeid] = len(made)
        cases.extend(made)
    missing = set(ADAPTERS) - {i.originalname for i in items}
    if missing:
        raise SystemExit(f"adapters with no collected test: {sorted(missing)}")
    OUT_CASES.parent.mkdir(parents=True, exist_ok=True)
    OUT_CASES.write_text(json.dumps(cases, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    OUT_SOURCES.write_text(json.dumps(per_test, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    by_file: dict[str, int] = {}
    for node, n in per_test.items():
        key = node.split("::")[0] + ("::TestClaimSupport" if "::TestClaimSupport" in node else "")
        by_file[key] = by_file.get(key, 0) + n
    print(f"{len(cases)} cases from {len(per_test)} collected tests")
    for key, n in sorted(by_file.items()):
        print(f"  {key}: {n}")
    sg = sum(c["label_source"] == "storm_giants" for c in cases)
    print(f"  storm_giants rows (inside the first file's count): {sg}")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
