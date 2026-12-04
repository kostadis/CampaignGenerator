"""Process-level coverage for the campaign authority lock around card confirmation."""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import multiprocessing
from unittest.mock import patch

import pytest

from pipelines.summary_native import authority_apply
from pipelines.summary_native.authority import load_ledger
from pipelines.summary_native.review import cards
from tests.test_summary_native_review_cards import (
    RID, _cli, _create, _decide_cmd, _decisions, _events, _fresh_packet, _noise_item,
    campaign,  # noqa: F401
)


_WAIT = 15
COMPETING_ITEM = "idiom-119"
UNMARKED_ITEM = "unmarked"


def _item_request(root, item, *, verdict="approve", note="Competing GM", expected=0,
                  request_id="competing-edit"):
    path = root / f"{request_id}.json"
    path.write_text(json.dumps({
        "version": 1,
        "request_id": request_id,
        "review_generation": 1,
        "reviewer": "Other GM",
        "decisions": [{
            "item_id": item.item_id,
            "item_revision": item.revision,
            "review_digest": item.review_digest,
            "expected_decision_revision": expected,
            "verdict": verdict,
            "disposition": cards.DISPOSITION_FOR[(item.proposed_action.action, verdict)],
            "note": note,
        }],
    }), encoding="utf-8")
    return ("review", "decide", RID, "--decisions", str(path))


def _prepare_confirmation(root, marks, *, packet=None, name="decisions.json"):
    if packet is None:
        packet = _fresh_packet(root)
    path = _decisions(root, packet, marks, name=name)
    rc, env = _decide_cmd(root, RID, path)
    assert (rc, env["code"]) == (0, "REVIEW_CARDS_PLAN"), env
    plan = env["data"]
    args = ("review", "cards", "decide", RID, "--decisions", str(path), "--reviewer", "GM")
    return plan, (*args, "--write", "--plan-sha256", plan["planSha256"])


def _run_child(connection, root, args, *, pause_event, probe_lock):
    """Pause on the first published decision, or notify on a contended flock."""
    real_write = authority_apply.atomic_write_bytes
    real_flock = fcntl.flock
    paused = False
    reported_contention = False

    def write(path, data):
        nonlocal paused
        real_write(path, data)
        if pause_event and not paused and path.parent == root / "docs" / "reviews" / RID / "events":
            paused = True
            connection.send(("published", path.name))
            assert connection.poll(_WAIT) and connection.recv() == "continue"

    def flock(fd, operation):
        nonlocal reported_contention
        if probe_lock and not reported_contention and operation in (fcntl.LOCK_SH, fcntl.LOCK_EX):
            try:
                return real_flock(fd, operation | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                reported_contention = True
                connection.send(("contended", operation))
        return real_flock(fd, operation)

    with patch.object(authority_apply, "atomic_write_bytes", write), patch.object(fcntl, "flock", flock):
        connection.send(("result", _cli(root, *args)))


@contextlib.contextmanager
def _child_command(root, args, *, pause_event=False, probe_lock=False):
    context = multiprocessing.get_context("fork")
    parent, child = context.Pipe()
    process = context.Process(target=_run_child, args=(child, root, args), kwargs={
        "pause_event": pause_event, "probe_lock": probe_lock,
    })
    process.start()
    child.close()
    try:
        yield parent
        process.join(_WAIT)
        assert process.exitcode == 0, f"child exit code: {process.exitcode}"
    finally:
        if process.is_alive():
            process.kill()
            process.join()
        parent.close()


def _receive(connection, expected):
    assert connection.poll(_WAIT), f"child did not report {expected}"
    message, value = connection.recv()
    assert message == expected, (message, value)
    return value


@pytest.fixture
def selected_review(campaign):
    root, cid, summary_sha, _, sources = campaign
    items = {}
    for n in range(120):
        cls = "label" if n < 100 else "idiom"
        item = _noise_item(cid, f"{cls}-{n:03d}", cls, summary_sha=summary_sha)
        items[item.item_id] = item
    items[UNMARKED_ITEM] = _noise_item(cid, UNMARKED_ITEM, "synonym", summary_sha=summary_sha)
    _create(root, cid, RID, list(items.values()), sources)
    plan, args = _prepare_confirmation(root, {
        "noise-class:label": ("approve", "Routine labels"),
        "noise-class:idiom": ("approve", "Routine idioms"),
    })
    assert plan["counts"]["record"] == 120
    return root, items, plan, args


def _assert_ledger(root, initial_revision, increments, events):
    ledger = load_ledger(root)
    assert ledger.revision == initial_revision + increments
    assert {record.event_id for record in ledger.records} == {
        event["event_id"] for event in events if event["verdict"] == "approve"
    }
    authority_apply.validate_ledger_tip(root)


@pytest.mark.parametrize("item_id", [COMPETING_ITEM, UNMARKED_ITEM])
def test_per_item_writer_wins_before_card_reads_the_plan(selected_review, item_id):
    root, items, plan, card_args = selected_review
    item_args = _item_request(root, items[item_id])
    initial_revision = load_ledger(root).revision
    with _child_command(root, item_args, pause_event=True) as writer:
        _receive(writer, "published")
        with _child_command(root, card_args, probe_lock=True) as confirmation:
            _receive(confirmation, "contended")
            writer.send("continue")
            rc, item_result = _receive(writer, "result")
            assert (rc, item_result["code"]) == (0, "REVIEW_DECISIONS_SAVED"), item_result
            rc, card_result = _receive(confirmation, "result")

    events = _events(root, RID)
    if item_id == COMPETING_ITEM:
        assert rc != 0 and card_result["code"] == "REVIEW_CARDS_PLAN_CHANGED", card_result
        assert {event["event_id"] for event in events} == {
            item_result["data"]["events"][0]["event_id"]
        }
        _assert_ledger(root, initial_revision, 1, events)
    else:
        assert (rc, card_result["code"]) == (0, "REVIEW_CARDS_SAVED"), card_result
        assert card_result["data"]["planSha256"] == plan["planSha256"]
        assert {event["item_id"] for event in events} == set(items)
        assert len(events) == 121
        assert next(event for event in events if event["item_id"] == item_id)["reviewer"] == "Other GM"
        _assert_ledger(root, initial_revision, 2, events)


def test_card_confirmation_wins_before_competing_writer(selected_review):
    root, items, _, card_args = selected_review
    item_args = _item_request(root, items[COMPETING_ITEM])
    initial_revision = load_ledger(root).revision
    with _child_command(root, card_args, pause_event=True) as confirmation:
        _receive(confirmation, "published")
        with _child_command(root, item_args, probe_lock=True) as writer:
            _receive(writer, "contended")
            confirmation.send("continue")
            rc, result = _receive(confirmation, "result")
            assert (rc, result["code"]) == (0, "REVIEW_CARDS_SAVED"), result
            rc, refused = _receive(writer, "result")
            assert rc != 0 and refused["code"] == "REVIEW_STALE_DECISION", refused

    events = _events(root, RID)
    assert {event["item_id"] for event in events} == set(items) - {UNMARKED_ITEM}
    assert len(events) == 120 and {event["reviewer"] for event in events} == {"GM"}
    assert {event["event_id"] for event in events} == {
        event["event_id"] for batch in result["data"]["saved"] for event in batch["events"]
    }
    _assert_ledger(root, initial_revision, 1, events)

    # A new per-item request with the current revision may still supersede the card.
    args = _item_request(root, items[COMPETING_ITEM], expected=1, request_id="fresh-edit")
    rc, result = _cli(root, *args)
    assert (rc, result["code"]) == (0, "REVIEW_DECISIONS_SAVED"), result
    history = sorted((e for e in _events(root, RID) if e["item_id"] == COMPETING_ITEM),
                     key=lambda e: e["decision_revision"])
    assert [event["reviewer"] for event in history] == ["GM", "Other GM"]
    assert history[1]["supersedes_event"] == history[0]["event_id"]
    records = {record.event_id: record.status for record in load_ledger(root).records}
    assert [records[event["event_id"]] for event in history] == ["superseded", "accepted"]


@pytest.mark.parametrize("reader_args", [("review", "history", RID), ("authority", "list")])
def test_reader_waits_for_complete_card_confirmation(selected_review, reader_args):
    root, items, _, card_args = selected_review
    with _child_command(root, card_args, pause_event=True) as confirmation:
        _receive(confirmation, "published")
        assert len(list((root / "docs" / "reviews" / RID / "events").glob("*.json"))) == 1
        with _child_command(root, reader_args, probe_lock=True) as reader:
            _receive(reader, "contended")
            confirmation.send("continue")
            rc, result = _receive(confirmation, "result")
            assert (rc, result["code"]) == (0, "REVIEW_CARDS_SAVED"), result
            rc, observed = _receive(reader, "result")
            assert rc == 0, observed

    saved_ids = {event["event_id"] for batch in result["data"]["saved"] for event in batch["events"]}
    data = observed["data"]
    rows = data["events"] if reader_args[0] == "review" else data["records"]
    assert {row["event_id"] for row in rows} == saved_ids
    assert {row["item_id"] for row in rows} == set(items) - {UNMARKED_ITEM}
