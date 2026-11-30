"""Spec 050: the lineage plan, its validation and the lineage sign-off (T006, T011)."""

from __future__ import annotations

import json

import pytest

from _lineage_support import (
    DRAFT_OK, NEW_NAME, NEW_SLUG, OLD_NAME, OLD_SLUG, LineageWorld, now_lineage,
)
from pipelines.summary_native import npc_lineage, npc_publish
from pipelines.summary_native.npc_lineage import LineageRefusal


@pytest.fixture
def w(tmp_path):
    return LineageWorld(tmp_path)


def code_of(call) -> str:
    with pytest.raises(LineageRefusal) as exc:
        call()
    assert str(exc.value).startswith(exc.value.code + ":")
    return exc.value.code


# ── Plan shape ──────────────────────────────────────────────────────────────


def test_rename_plan_shape_and_deterministic_id(w):
    plan = w.plan_rename()
    record = json.loads((w.root / npc_lineage.plan_rel(plan.plan_id)).read_text())
    assert record["kind"] == "rename" and record["plan_id"] == plan.plan_id
    assert record["old"]["slug"] == OLD_SLUG and record["old"]["live_patched"] is False
    assert record["old"]["log_entry"] == w.log_entry(OLD_SLUG)
    assert record["new"]["slug"] == NEW_SLUG and record["new"]["name"] == NEW_NAME
    assert len(record["old"]["file_sha256"]) == 64 and len(record["new"]["draft_sha256"]) == 64
    again = npc_lineage.build_rename_plan(w.root, OLD_SLUG, NEW_NAME, w.rd, now=now_lineage)
    assert again.plan_id == plan.plan_id  # same inputs, same id


def test_live_patched_is_derived_and_recorded(tmp_path):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename()
    assert plan.old["live_patched"] is True
    assert plan.old["body_sha256"] != plan.old["log_entry"]["published_sha256"]


def test_retire_plan_shape(w):
    plan = w.plan_retire()
    assert plan.kind == "retire" and plan.new is None and plan.reason == "duplicate of another NPC"


def test_plan_edited_after_build_is_invalid(w):
    plan = w.plan_rename()
    path = w.root / npc_lineage.plan_rel(plan.plan_id)
    record = json.loads(path.read_text())
    record["old"]["live_patched"] = True
    path.write_text(json.dumps(record))
    assert code_of(lambda: npc_lineage.load_plan(w.root, plan.plan_id)) == npc_lineage.PLAN_INVALID


def test_plan_for_another_campaign_is_invalid(w):
    plan = w.plan_rename()
    ident = w.root / "docs/reviews/campaign.json"
    data = json.loads(ident.read_text())
    data["campaign_id"] = "11111111-1111-4111-8111-111111111111"
    ident.write_text(json.dumps(data))
    assert code_of(lambda: npc_lineage.load_plan(w.root, plan.plan_id)) == npc_lineage.PLAN_INVALID


def test_planning_writes_only_the_plan_file(w):
    before = w.snapshot("docs")
    plan = w.plan_rename()
    after = w.snapshot("docs")
    assert set(after) - set(before) == {npc_lineage.plan_rel(plan.plan_id)}
    assert {k: v for k, v in after.items() if k in before} == before


# ── Refusals (one per code, each byte-identical) ────────────────────────────


def test_not_published(w):
    before = w.snapshot("docs")
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, "nobody", NEW_NAME, w.rd)) == npc_lineage.NOT_PUBLISHED
    assert w.snapshot("docs") == before


def test_target_missing_names_the_inconsistency_and_keeps_the_entry(w):
    (w.npcs / f"{OLD_SLUG}.md").unlink()
    before = w.snapshot()
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, OLD_SLUG, NEW_NAME, w.rd)) == npc_lineage.TARGET_MISSING
    assert w.snapshot() == before and OLD_SLUG in w.log()


def test_target_without_header_is_foreign(w):
    (w.npcs / f"{OLD_SLUG}.md").write_text("# hand typed\n", encoding="utf-8")
    assert code_of(lambda: npc_lineage.build_retire_plan(w.root, OLD_SLUG, "x")) == npc_lineage.TARGET_FOREIGN


def test_old_slug_owned_by_a_handbuilt_dossier(w):
    w.handbuilt(OLD_SLUG)
    assert code_of(lambda: npc_lineage.build_retire_plan(w.root, OLD_SLUG, "x")) == npc_lineage.AUTHORED_SLUG


def test_new_slug_owned_by_a_handbuilt_dossier(w):
    w.handbuilt(NEW_SLUG)
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, OLD_SLUG, NEW_NAME, w.rd)) == npc_lineage.AUTHORED_SLUG


def test_log_entry_marked_handbuilt(w):
    log = w.log()
    log[OLD_SLUG]["source"] = "hand-built"
    (w.npcs / "summary_native/publish_log.json").write_text(json.dumps(log))
    assert code_of(lambda: npc_lineage.build_retire_plan(w.root, OLD_SLUG, "x")) == npc_lineage.HAND_BUILT


def test_same_slug_is_an_ordinary_republish(w):
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, OLD_SLUG, "KHALESSA  DRAGA", w.rd)) == npc_lineage.SAME_SLUG


def test_new_slug_already_published(tmp_path):
    w = LineageWorld(tmp_path, others=("Jimjar", NEW_NAME))
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, OLD_SLUG, NEW_NAME, w.rd)) == npc_lineage.TARGET_OCCUPIED


def test_new_name_collides_with_a_registry_npc(w):
    assert code_of(lambda: npc_lineage.build_rename_plan(
        w.root, OLD_SLUG, NEW_NAME, w.rd, registry_npcs=["Khelessa  Draga!"])) == npc_lineage.SLUG_COLLISION


def test_draft_not_ready(tmp_path):
    w = LineageWorld(tmp_path, new_draft=False)
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, OLD_SLUG, NEW_NAME, w.rd)) == npc_lineage.DRAFT_NOT_READY
    w.npc(NEW_NAME, verdict="fail")
    assert code_of(lambda: npc_lineage.build_rename_plan(w.root, OLD_SLUG, NEW_NAME, w.rd)) == npc_lineage.DRAFT_NOT_READY


def test_retire_needs_a_reason(w):
    assert code_of(lambda: npc_lineage.build_retire_plan(w.root, "jimjar", "  ")) == npc_lineage.RETIRE_NO_REASON


def test_retiring_the_last_npc_is_refused(tmp_path):
    w = LineageWorld(tmp_path, others=())
    assert code_of(lambda: npc_lineage.build_retire_plan(w.root, OLD_SLUG, "gone")) == npc_lineage.RETIRE_LAST_NPC


def test_missing_plan_and_malformed_id(w):
    assert code_of(lambda: npc_lineage.load_plan(w.root, "0" * 16)) == npc_lineage.PLAN_INVALID
    assert code_of(lambda: npc_lineage.load_plan(w.root, "../x")) == npc_lineage.PLAN_INVALID


def test_old_bytes_changed_after_planning(tmp_path):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename()
    w.live_patch(OLD_SLUG, "\nA second edit after the plan.\n")
    assert code_of(lambda: npc_lineage.validate(plan, npc_lineage.disk_reader(w.root))) == npc_lineage.OLD_BYTES_CHANGED


def test_live_patch_not_recorded_by_the_plan(w):
    plan = w.plan_rename()
    w.live_patch(OLD_SLUG)
    assert code_of(lambda: npc_lineage.validate(plan, npc_lineage.disk_reader(w.root))) == npc_lineage.LIVE_PATCH_UNRECORDED


def test_log_changed_after_planning(w):
    plan = w.plan_rename()
    log = w.log()
    log[OLD_SLUG]["published_at"] = "2030-01-01T00:00:00+00:00"
    (w.npcs / "summary_native/publish_log.json").write_text(json.dumps(log))
    assert code_of(lambda: npc_lineage.validate(plan, npc_lineage.disk_reader(w.root))) == npc_lineage.LOG_CHANGED


def test_reverting_a_live_patch_to_the_logged_bytes_is_accepted(tmp_path):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename()
    path = w.npcs / f"{OLD_SLUG}.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("\nLive-patched")], encoding="utf-8")
    npc_lineage.validate(plan, npc_lineage.disk_reader(w.root))  # logged digest matches again: FR-004


def test_change_set_for_a_rename_deletes_old_and_adds_new(w):
    plan = w.plan_rename()
    facts = npc_lineage.validate(plan, npc_lineage.disk_reader(w.root))
    item = npc_lineage.successor_item(w.root, plan, signoff_checker=DRAFT_OK)
    changes = npc_lineage.change_set(plan, facts["log"], "2026-11-30T09:30:00+00:00",
                                     observed_sha=facts["body_sha256"], item=item)
    assert changes[npc_lineage.npc_path(OLD_SLUG)] is None
    assert changes[npc_lineage.npc_path(NEW_SLUG)].startswith(b"<!-- published by summary_native")
    log = json.loads(changes[npc_lineage.LOG_REL])
    assert OLD_SLUG not in log and NEW_SLUG in log and "jimjar" in log
    sup = log[NEW_SLUG]["supersedes"]
    assert sup["slug"] == OLD_SLUG and sup["lineage_plan"] == plan.plan_id
    assert sup["published_sha256"] == w.log_entry(OLD_SLUG)["published_sha256"]
    assert sup["run"] == w.log_entry(OLD_SLUG)["run"] and sup["range"] == w.log_entry(OLD_SLUG)["range"]
    assert sup["supersedes"] is None
    assert npc_lineage.receipt_rel(plan.plan_id) in changes


def test_change_set_for_a_retire_has_no_successor(w):
    plan = w.plan_retire()
    facts = npc_lineage.validate(plan, npc_lineage.disk_reader(w.root))
    changes = npc_lineage.change_set(plan, facts["log"], "2026-11-30T09:30:00+00:00", observed_sha=facts["body_sha256"])
    assert set(changes) == {npc_lineage.npc_path("jimjar"), npc_lineage.LOG_REL, npc_lineage.receipt_rel(plan.plan_id),
                            npc_publish.RETIRED_REL}
    receipt = json.loads(changes[npc_lineage.receipt_rel(plan.plan_id)])
    assert receipt["successor"] is None and receipt["retired"]["reason"] == "duplicate of another NPC"
    assert receipt["retired"]["slug"] == "jimjar" and receipt["retired"]["run"] and receipt["retired"]["range"]


# ── Lineage sign-off (FR-003) ───────────────────────────────────────────────


def test_no_signoff_means_not_current(w):
    plan = w.plan_rename()
    assert npc_lineage.lineage_signoff_current(w.root, plan) is False
    with pytest.raises(LineageRefusal) as exc:
        npc_lineage.require_signoff(w.root, plan)
    assert exc.value.code == npc_lineage.NO_SIGNOFF


def test_signoff_is_bound_to_the_plan_and_the_old_file(w):
    plan = w.plan_rename()
    w.sign(plan)
    assert npc_lineage.lineage_signoff_current(w.root, plan) is True
    w.live_patch(OLD_SLUG)  # the old bytes moved: the signature no longer covers them
    assert npc_lineage.lineage_signoff_current(w.root, plan) is False


def test_a_signed_rename_does_not_sign_another_plan(w):
    first = w.plan_rename()
    w.sign(first)
    other = w.plan_retire()
    assert npc_lineage.lineage_signoff_current(w.root, other) is False


def test_signing_a_different_digest_is_refused(w):
    from pipelines.summary_native.review import lineage as review_lineage
    from pipelines.summary_native.review.store import ReviewStoreError

    plan = w.plan_rename()
    created = review_lineage.create_lineage_review(w.root, plan.plan_id)
    with pytest.raises(ReviewStoreError, match="REVIEW_NPC_SIGNOFF_STALE"):
        review_lineage.sign_lineage(w.root, created["review_id"], item_id=created["item_id"], plan_sha256="0" * 64)
    assert npc_lineage.lineage_signoff_current(w.root, plan) is False


def test_a_draft_signoff_record_cannot_satisfy_a_rename(w):
    """The rename action is distinct from ``signoff_npc_draft``: the ledger check reads the action."""
    plan = w.plan_rename()
    assert npc_lineage.SIGNOFF_ACTIONS["rename"] == "signoff_npc_rename"
    assert npc_lineage.lineage_signoff_current(w.root, plan) is False


def test_successor_item_requires_the_draft_signoff(w):
    plan = w.plan_rename()
    with pytest.raises(LineageRefusal) as exc:
        npc_lineage.successor_item(w.root, plan)  # the real draft sign-off check: none exists
    assert exc.value.code == npc_lineage.DRAFT_SIGNOFF_MISSING


def test_publish_log_helpers_unchanged_for_ordinary_entries(w):
    item = npc_publish.plan_publish(w.root, w.rd, names=[NEW_NAME], _signoff_checker=DRAFT_OK)[0]
    assert "supersedes" not in npc_publish.publication_entry(item, "t")
    assert npc_publish.publication_entry(item, "t", supersedes={"slug": "x"})["supersedes"] == {"slug": "x"}
