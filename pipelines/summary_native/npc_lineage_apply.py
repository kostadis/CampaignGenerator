"""Apply a signed lineage plan to the local campaign through the authority journal (spec 050).

Deterministic, no model. ``npc_lineage.change_set`` computes the exact ``{path: bytes | None}``; this
module turns it into one ``authority_apply`` v2 transaction (create / delete / replace targets whose
before-states are re-checked at preparation) and drives it to commit. The journal is the atomicity:

* a failure BEFORE the journal is saved changes no dossier, log or receipt;
* a failure AFTER it leaves a pending journal, every other publisher refuses until it is recovered,
  and ``summary_native authority recover <id>`` completes the operation. Recovery rolls forward; it
  never rolls back (an interrupted rename ends fully applied, or is untouched).

``apply_changes`` is also the local half of the remote path: after the destination confirms, the same
change set is applied here.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from pipelines.summary_native import npc_lineage, npc_publish
from pipelines.summary_native.authority import AuthorityError
from pipelines.summary_native.authority_apply import (
    TransactionTarget,
    _prepare_transaction_locked,
    authority_lock,
    recover_transaction,
    require_no_pending_transaction,
)
from pipelines.summary_native.npc_lineage import LineagePlan, LineageRefusal


def destination_configured(root: Path) -> bool:
    return (Path(root) / npc_lineage.DESTINATION_REL).is_file()


def _no_pending(root: Path) -> None:
    try:
        require_no_pending_transaction(root)
    except AuthorityError as exc:
        raise LineageRefusal(npc_lineage.PENDING_TRANSACTION, str(exc)) from exc


def _targets(root: Path, changes: Mapping[str, bytes | None]) -> list[TransactionTarget]:
    """Map each wanted state onto the transition from what is on disk now; a path already there is skipped."""
    targets: list[TransactionTarget] = []
    for rel, after in sorted(changes.items()):
        path = root / rel
        before = path.read_bytes() if path.is_file() else None
        if before == after:
            continue
        if after is None:
            targets.append(TransactionTarget.delete(path, before))
        elif before is None:
            targets.append(TransactionTarget.create(path, after))
        else:
            targets.append(TransactionTarget.replace(path, before, after))
    return targets


def apply_changes(root: Path, changes: Mapping[str, bytes | None], *, proposal_id: str, proposal_sha256: str) -> dict | None:
    """Journal and commit ``changes``. The caller holds the exclusive campaign lock."""
    root = Path(root).resolve()
    targets = _targets(root, changes)
    if not targets:
        return None
    journal = _prepare_transaction_locked(root, proposal_id=proposal_id, proposal_sha256=proposal_sha256, targets=targets)
    return recover_transaction(root, journal["id"], _already_locked=True)


def applied_receipt(root: Path, plan: LineagePlan) -> dict | None:
    path = Path(root) / npc_lineage.receipt_rel(plan.plan_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def apply_local(root: Path, plan_id: str, *, now: Callable[[], datetime] | None = None,
                _draft_signoff_checker=None) -> dict:
    """Publish a signed plan. Refuses, writing nothing, on any failed check."""
    root = Path(root).resolve()
    plan = npc_lineage.load_plan(root, plan_id)
    if destination_configured(root):
        raise LineageRefusal(
            npc_lineage.DESTINATION_CONFIGURED,
            "this campaign has a publication destination; publish through "
            f"`npc-publish --lineage-plan {plan.plan_id}` so the destination and the campaign stay one",
        )
    with authority_lock(root, exclusive=True):
        _no_pending(root)
        done = applied_receipt(root, plan)
        if done is not None and plan.old_slug not in npc_lineage.parse_log(npc_lineage.disk_reader(root)):
            return {**done, "already_applied": True}
        read = npc_lineage.disk_reader(root)
        facts = npc_lineage.validate(plan, read)
        npc_lineage.require_signoff(root, plan)
        item = None
        if plan.kind == npc_lineage.KIND_RENAME:
            item = npc_lineage.successor_item(root, plan, signoff_checker=_draft_signoff_checker)
        stamp = (now() if now else datetime.now(timezone.utc)).isoformat(timespec="seconds")
        changes = npc_lineage.change_set(
            plan, facts["log"], stamp, observed_sha=facts["body_sha256"], item=item,
            retired=npc_publish.parse_retired(read(npc_publish.RETIRED_REL)),
            transaction={"publication": "local"},
        )
        journal = apply_changes(
            root, changes, proposal_id=f"npc-lineage-{plan.plan_id}", proposal_sha256=npc_lineage.plan_sha256(plan),
        )
    return {**npc_lineage_receipt(root, plan), "transaction_id": (journal or {}).get("id")}


def npc_lineage_receipt(root: Path, plan: LineagePlan) -> dict:
    return applied_receipt(root, plan) or {}
