"""Spec 050 US1 / US3: rename and retire through the local authority journal (T014, T015, T017, T030)."""

from __future__ import annotations

import json

import pytest

from _lineage_support import (
    DRAFT_OK, NEW_NAME, NEW_SLUG, OLD_SLUG, LineageWorld, now_lineage,
)
from pipelines.summary_native import npc_lineage, npc_lineage_apply, npc_publish
from pipelines.summary_native.authority_apply import pending_transaction
from pipelines.summary_native.delta.publication_remote import _verify_baseline
from pipelines.summary_native.npc_lineage import LineageRefusal


def publish(w, plan):
    return npc_lineage_apply.apply_local(w.root, plan.plan_id, now=now_lineage, _draft_signoff_checker=DRAFT_OK)


def baseline_ok(w):
    read = npc_lineage.disk_reader(w.root)
    return _verify_baseline(read, "local")


def refused(w, plan, code):
    before = w.snapshot("docs")
    with pytest.raises(LineageRefusal) as exc:
        publish(w, plan)
    assert exc.value.code == code, str(exc.value)
    assert w.snapshot("docs") == before  # zero bytes changed (SC-003)
    return exc.value


# ── US1: rename ─────────────────────────────────────────────────────────────


def test_clean_rename_leaves_one_file_one_entry_with_supersedes(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    old_entry = w.log_entry(OLD_SLUG)
    w.sign(plan)
    out = publish(w, plan)
    assert not (w.npcs / f"{OLD_SLUG}.md").exists() and (w.npcs / f"{NEW_SLUG}.md").is_file()
    log = w.log()
    assert OLD_SLUG not in log and set(log) == {NEW_SLUG, "jimjar"}
    sup = log[NEW_SLUG]["supersedes"]
    assert (sup["slug"], sup["published_sha256"], sup["run"], sup["range"]) == (
        OLD_SLUG, old_entry["published_sha256"], old_entry["run"], old_entry["range"])
    assert out["kind"] == "rename" and out["successor"]["slug"] == NEW_SLUG
    receipt = json.loads((w.root / npc_lineage.receipt_rel(plan.plan_id)).read_text())
    assert receipt["retired"]["slug"] == OLD_SLUG and receipt["retired"]["run"] == old_entry["run"]
    assert set(baseline_ok(w)) == {NEW_SLUG, "jimjar"}
    assert pending_transaction(w.root) is None


def test_live_patched_old_with_recorded_bytes_succeeds_and_baseline_passes(tmp_path):
    w = LineageWorld(tmp_path, live_patch=True)
    with pytest.raises(Exception, match="does not match the log"):
        baseline_ok(w)  # the campaigns#846 deadlock, before the rename
    plan = w.plan_rename()
    assert plan.old["live_patched"] is True
    w.sign(plan)
    out = publish(w, plan)
    sup = w.log()[NEW_SLUG]["supersedes"]
    assert sup["observed_sha256"] == plan.old["body_sha256"] != sup["published_sha256"]
    assert out["retired"]["observed_sha256"] == plan.old["body_sha256"]
    assert OLD_SLUG not in baseline_ok(w)


def test_old_bytes_changed_after_planning_refuses_with_zero_changes(tmp_path):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename()
    w.sign(plan)
    w.live_patch(OLD_SLUG, "\nSomeone edited it again.\n")
    refused(w, plan, npc_lineage.OLD_BYTES_CHANGED)


def test_a_dossier_edited_after_the_plan_names_no_live_patch(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    w.live_patch(OLD_SLUG)
    refused(w, plan, npc_lineage.LIVE_PATCH_UNRECORDED)


def test_missing_lineage_signoff_refuses(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    refused(w, plan, npc_lineage.NO_SIGNOFF)


def test_a_draft_signoff_alone_does_not_authorize_the_rename(tmp_path):
    """The draft sign-off seam is satisfied (``DRAFT_OK``); the rename has none of its own."""
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    exc = refused(w, plan, npc_lineage.NO_SIGNOFF)
    assert "draft alone" in str(exc)


def test_missing_draft_signoff_refuses_a_signed_rename(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    before = w.snapshot("docs/npcs")
    with pytest.raises(LineageRefusal) as exc:
        npc_lineage_apply.apply_local(w.root, plan.plan_id, now=now_lineage)  # the real draft check
    assert exc.value.code == npc_lineage.DRAFT_SIGNOFF_MISSING
    assert w.snapshot("docs/npcs") == before


def test_the_draft_changing_after_planning_refuses(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    w.npc(NEW_NAME, secrets="A different secret.\n")  # recomposes the dossier from other authored bytes
    refused(w, plan, npc_lineage.DRAFT_NOT_READY)


def test_a_destination_refuses_the_local_command(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    (w.root / "config").mkdir()
    (w.root / npc_lineage.DESTINATION_REL).write_text("{}")
    refused(w, plan, npc_lineage.DESTINATION_CONFIGURED)


def test_a_pending_transaction_refuses(tmp_path, monkeypatch):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    monkeypatch.setattr(npc_lineage_apply, "require_no_pending_transaction",
                        lambda root: (_ for _ in ()).throw(
                            npc_lineage_apply.AuthorityError("AUTH_PENDING_TRANSACTION: recover", "AUTH_RECOVERY")))
    refused(w, plan, npc_lineage.PENDING_TRANSACTION)


def test_rerunning_a_committed_plan_is_a_no_op(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    publish(w, plan)
    after = w.snapshot("docs")
    again = publish(w, plan)
    assert again["already_applied"] is True and w.snapshot("docs") == after


def test_a_second_plan_for_the_same_old_slug_is_refused_once_it_is_gone(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    publish(w, plan)
    with pytest.raises(LineageRefusal) as exc:
        npc_lineage.build_retire_plan(w.root, OLD_SLUG, "again")
    assert exc.value.code == npc_lineage.NOT_PUBLISHED


def test_other_members_are_untouched(tmp_path):
    w = LineageWorld(tmp_path, others=("Jimjar", "Eldeth"))
    before = {p: w.snapshot()[p] for p in ("docs/npcs/jimjar.md", "docs/npcs/eldeth.md")}
    plan = w.plan_rename()
    w.sign(plan)
    publish(w, plan)
    after = w.snapshot()
    assert {p: after[p] for p in before} == before
    assert w.log()["jimjar"] == json.loads(json.dumps(w.log()["jimjar"]))


# ── US1: history is not flattened ───────────────────────────────────────────


def test_a_chain_a_to_b_to_c_nests_both_predecessors(tmp_path):
    w = LineageWorld(tmp_path)
    first = w.plan_rename()
    w.sign(first)
    publish(w, first)
    # B (khelessa-draga) is now the published one; rule a third spelling.
    w.npc("Kelessa Draga")
    second = npc_lineage.build_rename_plan(w.root, NEW_SLUG, "Kelessa Draga", w.rd, now=now_lineage)
    npc_lineage.write_plan(w.root, second)
    w.sign(second)
    publish(w, second)
    entry = w.log()["kelessa-draga"]
    assert entry["supersedes"]["slug"] == NEW_SLUG
    assert entry["supersedes"]["supersedes"]["slug"] == OLD_SLUG
    assert entry["supersedes"]["supersedes"]["supersedes"] is None
    assert [c["slug"] for c in npc_lineage.chain(entry)] == [NEW_SLUG, OLD_SLUG]
    assert set(baseline_ok(w)) == {"kelessa-draga", "jimjar"}


# ── US3: retire ─────────────────────────────────────────────────────────────


def test_retire_removes_file_and_entry_and_records_why(tmp_path):
    w = LineageWorld(tmp_path)
    old = w.log_entry("jimjar")
    plan = w.plan_retire()
    w.sign(plan)
    out = publish(w, plan)
    assert not (w.npcs / "jimjar.md").exists() and "jimjar" not in w.log()
    r = out["retired"]
    assert (r["slug"], r["published_sha256"], r["run"], r["range"], r["reason"]) == (
        "jimjar", old["published_sha256"], old["run"], old["range"], "duplicate of another NPC")
    assert out["successor"] is None
    assert set(baseline_ok(w)) == {OLD_SLUG}


def test_retire_without_signoff_refuses(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_retire()
    refused(w, plan, npc_lineage.NO_SIGNOFF)


def test_a_rename_signoff_does_not_authorize_a_retire(tmp_path):
    w = LineageWorld(tmp_path)
    rename = w.plan_rename()
    w.sign(rename)
    retire = w.plan_retire()
    refused(w, retire, npc_lineage.NO_SIGNOFF)


def test_retire_of_a_live_patched_dossier(tmp_path):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_retire(slug=OLD_SLUG, reason="not an NPC")
    w.sign(plan)
    publish(w, plan)
    assert OLD_SLUG not in w.log() and set(baseline_ok(w)) == {"jimjar"}


# ── FR-009: authored/ is never touched ──────────────────────────────────────


@pytest.mark.parametrize("operation", ["rename", "retire", "refused"])
def test_authored_tree_is_byte_and_mtime_identical(tmp_path, operation):
    from support.delta_faults import tree_snapshot

    w = LineageWorld(tmp_path, live_patch=True)
    w.handbuilt("eelrich-vane")
    before = tree_snapshot(w.root, "docs/npcs/authored")
    assert before
    if operation == "rename":
        plan = w.plan_rename()
        w.sign(plan)
        publish(w, plan)
    elif operation == "retire":
        plan = w.plan_retire()
        w.sign(plan)
        publish(w, plan)
    else:
        plan = w.plan_rename()
        with pytest.raises(LineageRefusal):
            publish(w, plan)  # unsigned
    assert tree_snapshot(w.root, "docs/npcs/authored") == before


def test_the_published_receipt_records_the_transaction(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    out = publish(w, plan)
    assert out["transaction_id"].startswith("tx-") and out["publication"] == "local"
    entry_item = npc_publish.read_publish_log(w.root, w.rd.parent)[NEW_SLUG]
    assert entry_item["supersedes"]["lineage_plan"] == plan.plan_id


# ── The npc-lineage command ─────────────────────────────────────────────────


def cli(capsys, *args):
    from pipelines.summary_native.cli import main

    code = main(["npc-lineage", *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli_rename_end_to_end(tmp_path, capsys, monkeypatch):
    w = LineageWorld(tmp_path, live_patch=True)
    monkeypatch.setattr(npc_publish, "signoff_freshness",
                        lambda *a, **k: npc_publish.SignoffFreshness(True))  # the draft sign-off exists
    base = ["--campaign-dir", str(w.root)]
    code, out, err = cli(capsys, "plan", "rename", *base, "--old", OLD_SLUG, "--name", NEW_NAME,
                         "--since", "2", "--until", "70", "--json")
    assert code == 0, err
    plan_id = json.loads(out)["plan_id"]
    code, out, _ = cli(capsys, "show", *base, "--plan", plan_id, "--json")
    shown = json.loads(out)
    assert shown["checks"]["lineage_signoff"].startswith("NPC_LINEAGE_NO_SIGNOFF")
    assert shown["checks"]["bytes_and_log"] == "ok" and shown["checks"]["draft_signoff"] == "ok"
    code, _, err = cli(capsys, "publish", *base, "--plan", plan_id)
    assert code == 1 and "NPC_LINEAGE_NO_SIGNOFF" in err
    assert cli(capsys, "review", *base, "--plan", plan_id)[0] == 0
    assert cli(capsys, "sign", *base, "--plan", plan_id)[0] == 0
    code, out, err = cli(capsys, "publish", *base, "--plan", plan_id, "--json")
    assert code == 0, err
    assert json.loads(out)["successor"]["slug"] == NEW_SLUG
    code, out, _ = cli(capsys, "status", *base, "--json")
    assert [c["slug"] for c in json.loads(out)["lineage"][NEW_SLUG]] == [OLD_SLUG]
    assert cli(capsys, "publish", *base, "--plan", plan_id)[0] == 0  # re-run: no-op


def test_cli_retire_needs_a_reason_and_reports_usage(tmp_path, capsys):
    w = LineageWorld(tmp_path)
    code, _, err = cli(capsys, "plan", "retire", "--campaign-dir", str(w.root), "--old", "jimjar")
    assert code == 2 and "NPC_RETIRE_NO_REASON" in err


def test_cli_stale_bytes_exit_code(tmp_path, capsys):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename()
    w.sign(plan)
    w.live_patch(OLD_SLUG, "\nanother edit\n")
    code, _, err = cli(capsys, "publish", "--campaign-dir", str(w.root), "--plan", plan.plan_id)
    assert code == 3 and "NPC_LINEAGE_OLD_BYTES_CHANGED" in err
