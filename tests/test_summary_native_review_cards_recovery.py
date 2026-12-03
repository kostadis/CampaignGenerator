"""Interruption, recovery, and reopening an old partially saved card review."""

from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from pipelines.summary_native import authority_apply
from pipelines.summary_native.authority import ledger_path, load_ledger
from pipelines.summary_native.review import cards, delegated, store
from tests.conftest_npc import sha_tree
from tests.test_summary_native_review_cards import RID, _cli, _events, _fresh_packet, noise_cards  # noqa: F401
from tests.test_summary_native_review_cards_concurrency import (
    _WAIT, _assert_ledger, _item_request, _prepare_confirmation, campaign, selected_review,  # noqa: F401
)


_CRASH_EXIT = 87


def _interrupt_command(root, args, failpoint):
    def crash_before_prepare(*args, **kwargs):
        os._exit(_CRASH_EXIT)

    real_write = authority_apply.atomic_write_bytes

    def write(path, data):
        real_write(path, data)
        if failpoint == "prefix" and path.parent == root / "docs" / "reviews" / RID / "events":
            os._exit(_CRASH_EXIT)
        if failpoint == "committed" and path.parent == root / "docs" / "authority" / "transactions":
            if json.loads(data)["state"] == "committed":
                os._exit(_CRASH_EXIT)

    if failpoint == "before-prepare":
        with patch.object(store, "_prepare_transaction_locked", crash_before_prepare):
            _cli(root, *args)
    else:
        with patch.object(authority_apply, "atomic_write_bytes", write):
            _cli(root, *args)


def _crash(root, args, failpoint):
    process = multiprocessing.get_context("fork").Process(
        target=_interrupt_command, args=(root, args, failpoint),
    )
    process.start()
    process.join(_WAIT)
    if process.is_alive():
        process.kill()
        process.join()
    assert process.exitcode == _CRASH_EXIT, f"did not reach {failpoint}: exit code {process.exitcode}"


def _docs_state(root):
    return sha_tree(root / "docs")


def _new_transaction(root, baseline):
    paths = set((root / "docs" / "authority" / "transactions").glob("*.json"))
    (path,) = paths - baseline
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_completed_confirmation(root, journal, plan, initial_revision):
    events = _events(root, RID)
    planned = {
        member["itemId"]: member["decision"]
        for card in plan["cards"]
        for member in card["members"]
        if member["category"] == "record"
    }
    assert len(events) == len(planned)
    for event in events:
        decision = planned[event["item_id"]]
        assert event["reviewer"] == "GM"
        for key in ("verdict", "disposition", "note"):
            assert event[key] == decision[key]
    assert {event["item_id"] for event in events} == set(planned)
    review = root / "docs" / "reviews" / RID
    receipts = [
        json.loads(path.read_text(encoding="utf-8"))["result"]
        for path in (review / "requests").glob("*.json")
    ]
    assert sorted(len(receipt["events"]) for receipt in receipts) == [20, 100]
    assert sorted(row["event_id"] for receipt in receipts for row in receipt["events"]) == sorted(
        row["event_id"] for row in events
    )
    _assert_ledger(root, initial_revision, 1, events)
    audit_targets = [
        Path(target["path"]) for target in journal["targets"]
        if Path(target["path"]).parent == root / "docs" / "authority" / "events"
    ]
    tip_path = authority_apply.ledger_tip_path(root)
    assert len(audit_targets) == 2 and tip_path in audit_targets
    tip = json.loads(tip_path.read_text(encoding="utf-8"))
    (audit_path,) = [path for path in audit_targets if path != tip_path]
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    assert audit["id"] == tip["event_id"]
    assert audit["after_sha256"] == tip["ledger_sha256"]
    for target in journal["targets"]:
        assert Path(target["path"]).read_bytes() == (root / target["after_snapshot"]).read_bytes()


def test_process_exits_before_preparation_leaves_zero_mutations(selected_review):
    root, _, _, args = selected_review
    before = _docs_state(root)
    _crash(root, args, "before-prepare")
    assert _docs_state(root) == before
    assert authority_apply.pending_transaction(root) is None


@pytest.mark.parametrize("failpoint", ["prefix", "committed"])
def test_recovery_completes_all_groups_and_is_idempotent(selected_review, failpoint):
    root, _, plan, args = selected_review
    initial_revision = load_ledger(root).revision
    baseline = set((root / "docs" / "authority" / "transactions").glob("*.json"))
    _crash(root, args, failpoint)
    journal = _new_transaction(root, baseline)

    if failpoint == "prefix":
        assert journal["state"] == "writing"
        assert len(_events(root, RID)) == 1
        rc, view = _cli(root, "review", "history", RID)
        assert rc != 0 and view["code"] == "AUTH_RECOVERY", view
        assert view["data"]["transaction_id"] == journal["id"]
        assert f"authority recover {journal['id']}" in view["data"]["recovery_command"]
    else:
        assert journal["state"] == "committed"
        _assert_completed_confirmation(root, journal, plan, initial_revision)
        before_recovery = _docs_state(root)

    rc, recovered = _cli(root, "authority", "recover", journal["id"])
    assert rc == 0 and recovered["data"]["state"] == "committed", recovered
    _assert_completed_confirmation(root, recovered["data"], plan, initial_revision)
    after_recovery = _docs_state(root)
    if failpoint == "committed":
        assert after_recovery == before_recovery

    rc, again = _cli(root, "authority", "recover", journal["id"])
    assert rc == 0 and again["data"] == recovered["data"], again
    rc, history = _cli(root, "review", "history", RID)
    assert rc == 0 and len(history["data"]["events"]) == 120, history
    rc, retry = _cli(root, *args)
    assert rc != 0 and retry["code"] == "REVIEW_CARDS_PLAN_CHANGED", retry
    assert retry["data"]["counts"]["noop"] == 120
    assert _docs_state(root) == after_recovery


def test_recovery_preserves_unexpected_pending_target_bytes(selected_review):
    root, _, _, args = selected_review
    _crash(root, args, "prefix")
    journal = authority_apply.pending_transaction(root)
    ledger = ledger_path(root)
    ledger.write_bytes(b"unexpected operator bytes\n")
    before = _docs_state(root)
    journal_rel = str(authority_apply.journal_path(root, journal["id"]).relative_to(root / "docs"))

    for _ in range(2):
        rc, refusal = _cli(root, "authority", "recover", journal["id"])
        assert rc != 0 and refusal["code"] == "AUTH_RECOVERY", refusal
        assert "AUTH_UNEXPECTED_RECOVERY_BYTES" in refusal["message"]
        assert refusal["data"]["transaction_id"] == journal["id"]
        assert refusal["data"]["state"] == "attention_required"
        assert authority_apply.pending_transaction(root)["state"] == "attention_required"
        after = _docs_state(root)
        assert {key: value for key, value in after.items() if key != journal_rel} == {
            key: value for key, value in before.items() if key != journal_rel
        }
        assert ledger.read_bytes() == b"unexpected operator bytes\n"


def test_reopen_historical_partial_save_preserves_later_supersession(noise_cards):
    root, items = noise_cards
    (root / "config" / "review.yaml").write_text("max_batch_decisions: 4\n", encoding="utf-8")
    packet = _fresh_packet(root)
    marks = {
        "noise-class:label": ("approve", "Routine labels"),
        "noise-class:idiom": ("approve", "Routine idioms"),
        "mixed": ("approve", "Accepted finding"),
    }
    original, original_args = _prepare_confirmation(root, marks, packet=packet)
    batches = cards.pack_batches([
        [member["decision"] for member in card["members"]] for card in original["cards"]
    ], 4)
    assert list(map(len, batches)) == [4, 1]
    # Produce the old on-disk format by committing only the first delegated request.
    (prefix,) = delegated.submit_decisions(
        root, RID, generation=original["generation"], reviewer="GM", decisions=batches[0],
        prefix=f"cards-{packet['packetId']}", batches=batches[:1],
    )
    rc, changed = _cli(root, *_item_request(root, items["idiom-1"], verdict="reject", expected=1))
    assert (rc, changed["code"]) == (0, "REVIEW_DECISIONS_SAVED"), changed
    before = {event["event_id"]: event for event in _events(root, RID)}
    assert set(before) == {event["event_id"] for event in prefix["events"] + changed["data"]["events"]}

    rc, stale = _cli(root, *original_args)
    assert rc != 0 and stale["code"] == "REVIEW_CARDS_PLAN_CHANGED", stale
    assert stale["data"]["counts"]["noop"] == 3
    assert stale["data"]["counts"]["supersede"] == 1

    # Explicitly leave the changed card unmarked in the new confirmation.
    del marks["noise-class:idiom"]
    fresh, args = _prepare_confirmation(root, marks, packet=packet, name="confirmed-remainder.json")
    assert fresh["counts"] == {"record": 1, "supersede": 0, "noop": 3, "unmarked": 1, "refused": 0}
    _crash(root, args, "committed")
    events = {event["event_id"]: event for event in _events(root, RID)}
    assert {event_id: events[event_id] for event_id in before} == before
    (added,) = set(events) - set(before)
    assert events[added]["item_id"] == "mixed"
    after_lost_response = _docs_state(root)

    rc, stale = _cli(root, *args)
    assert rc != 0 and stale["code"] == "REVIEW_CARDS_PLAN_CHANGED", stale
    replay, retry_args = _prepare_confirmation(root, marks, packet=packet, name="retry.json")
    assert replay["counts"] == {"record": 0, "supersede": 0, "noop": 4, "unmarked": 1, "refused": 0}
    rc, retried = _cli(root, *retry_args)
    assert (rc, retried["code"]) == (0, "REVIEW_CARDS_SAVED"), retried
    assert retried["data"]["saved"] == []
    assert _docs_state(root) == after_lost_response


@pytest.mark.parametrize("command", ["authority", "review"])
def test_recovery_retry_reports_pending_if_publication_fails_again(selected_review, monkeypatch, command):
    root, _, plan, args = selected_review
    initial_revision = load_ledger(root).revision
    _crash(root, args, "prefix")
    journal = authority_apply.pending_transaction(root)
    recovery_command = f"summary_native authority recover {journal['id']} --campaign-dir {root}"
    real_write = authority_apply.atomic_write_bytes
    review_events = root / "docs" / "reviews" / RID / "events"

    def fail_event_write(path, data):
        if path.parent == review_events:
            raise OSError("simulated publication failure")
        real_write(path, data)

    with monkeypatch.context() as fail:
        fail.setattr(authority_apply, "atomic_write_bytes", fail_event_write)
        rc, refusal = _cli(root, command, "recover", journal["id"])
        assert rc != 0 and refusal["code"] == "AUTH_RECOVERY", refusal
        assert refusal["data"] == {
            "transaction_id": journal["id"], "recovery_command": recovery_command, "state": "writing",
        }
        assert "simulated publication failure" in refusal["message"]
        assert len(_events(root, RID)) == 1

    rc, inspection = _cli(root, "authority", "list")
    assert rc != 0 and inspection["code"] == "AUTH_RECOVERY", inspection
    assert inspection["data"] == refusal["data"]

    rc, recovered = _cli(root, command, "recover", journal["id"])
    assert rc == 0 and recovered["data"]["state"] == "committed", recovered
    _assert_completed_confirmation(root, recovered["data"], plan, initial_revision)
