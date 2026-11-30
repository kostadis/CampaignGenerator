"""Spec 050 US1-AS4 / SC-005: a fault at any step of the local transaction (T016, T032).

Decision Q2: roll forward. A fault before the journal exists changes no dossier, log or receipt; a fault
after it leaves a pending journal that every other publisher refuses until
``summary_native authority recover`` completes the operation. The operation therefore ends either fully
applied or untouched; recovery may complete a started operation, it never rolls back.
"""

from __future__ import annotations

import pytest

from _lineage_support import DRAFT_OK, LineageWorld, now_lineage
from pipelines.summary_native import npc_lineage, npc_lineage_apply, npc_publish
from pipelines.summary_native.authority import AuthorityError
from pipelines.summary_native.authority_apply import pending_transaction, recover_transaction
from support.delta_faults import InjectedFault, inject_lineage


def publish(w, plan):
    return npc_lineage_apply.apply_local(w.root, plan.plan_id, now=now_lineage, _draft_signoff_checker=DRAFT_OK)


def prepared(tmp_path, kind):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename() if kind == "rename" else w.plan_retire(slug="jimjar")
    w.sign(plan)
    return w, plan


def outcome(w, plan):
    """The dossiers, log and receipt by digest, with the (campaign-specific) plan id masked out."""
    import hashlib

    out = {}
    for path in sorted((w.root / "docs/npcs").rglob("*")):
        rel = path.relative_to(w.root).as_posix()
        if path.is_file() and rel != npc_lineage.plan_rel(plan.plan_id):
            data = path.read_bytes().replace(plan.plan_id.encode(), b"PLAN")
            out[rel.replace(plan.plan_id, "PLAN")] = hashlib.sha256(data).hexdigest()
    return out


def clean_outcome(tmp_path_factory, kind):
    w, plan = prepared(tmp_path_factory.mktemp(f"clean-{kind}"), kind)
    with inject_lineage("lineage_target_write", w.root, index=None) as counter:
        publish(w, plan)
    return outcome(w, plan), counter.count


@pytest.mark.parametrize("kind", ["rename", "retire"])
def test_fault_before_the_journal_leaves_the_campaign_untouched(tmp_path, kind):
    w, plan = prepared(tmp_path, kind)
    before = w.snapshot("docs/npcs")
    with inject_lineage("lineage_prepare", w.root):
        with pytest.raises(InjectedFault):
            publish(w, plan)
    assert w.snapshot("docs/npcs") == before
    assert pending_transaction(w.root) is None
    publish(w, plan)  # a retry is clean
    assert OLD_PRESENT(w, kind) is False


def OLD_PRESENT(w, kind):
    slug = "khalessa-draga" if kind == "rename" else "jimjar"
    return slug in w.log()


@pytest.mark.parametrize("kind", ["rename", "retire"])
def test_fault_at_every_target_write_is_recoverable_to_the_committed_outcome(tmp_path, tmp_path_factory, kind):
    expected, count = clean_outcome(tmp_path_factory, kind)
    assert count >= 3  # dossier(s), log, receipt
    for index in range(count):
        w, plan = prepared(tmp_path_factory.mktemp(f"{kind}-{index}"), kind)
        with inject_lineage("lineage_target_write", w.root, index=index):
            with pytest.raises(InjectedFault):
                publish(w, plan)
        pending = pending_transaction(w.root)
        assert pending is not None, f"fault {index}: a journal must be pending"
        # every other publisher refuses while it is pending
        with pytest.raises(AuthorityError, match="AUTH_PENDING_TRANSACTION"):
            npc_publish.publish(w.root, w.rd, names=["Jimjar"], now=now_lineage, _signoff_checker=None)
        # and a re-run of the plan refuses with the lineage code
        with pytest.raises(npc_lineage.LineageRefusal) as exc:
            publish(w, plan)
        assert exc.value.code == npc_lineage.PENDING_TRANSACTION
        recover_transaction(w.root, pending["id"])
        assert pending_transaction(w.root) is None
        assert outcome(w, plan) == expected, f"fault {index}: recovery must reach the committed outcome"
