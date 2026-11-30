"""Rename or retire a published NPC dossier through the remote publication destination (spec 050, US2).

Deterministic, no model. The same ``npc_lineage.change_set`` the local applier journals is committed here
as ONE Git candidate (new dossier created, old dossier deleted, publish log replaced, lineage receipt and
request manifest created) and pushed with the existing ``--force-with-lease`` fast-forward, so the
destination sees all of it or none of it. Attempts, confirmation and recovery reuse
``publication_attempt``; the only new step is the local reconciliation, which applies the confirmed
change set through the local authority journal (``npc_lineage_apply.apply_changes``).

Two steps, like every publication here: ``preview_lineage`` stores an exact preview, ``confirm_lineage``
publishes it. The preview binds the plan file, the old dossier's bytes (as the plan recorded them), the
remote publish log and the destination; any of them moving makes the preview stale.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from campaignlib.util import atomic_write_text
from pipelines.summary_native import npc_lineage, npc_lineage_apply, npc_publish
from pipelines.summary_native.authority import AuthorityError
from pipelines.summary_native.authority_apply import authority_lock, require_no_pending_transaction

from .errors import EXIT_STALE, DeltaRefusal
from .publication_attempt import (
    AttemptJournal, PublicationAttempt, PublicationRequest, RecoveryResult, build_manifest, manifest_path,
    recover_attempt,
)
from .publication_remote import (
    PUBLISH_LOG_REL, PublicationRemote, PublicationRemoteError, PushRejected, exempt_for,
)
from .publication_service import _result

REQUEST_PREFIX = "lineage-"
PREVIEWS_REL = f"{npc_lineage.LINEAGE_REL}/previews"


def _digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def is_lineage_request(request: PublicationRequest) -> bool:
    return request.plan_id.startswith(REQUEST_PREFIX)


def preview_path(root: Path, plan_id: str) -> Path:
    return Path(root) / PREVIEWS_REL / f"{plan_id}.json"


def _head(remote: PublicationRemote) -> str:
    head = remote.fetch_head()
    remote.verify_designation_at(head)
    return head


# ── The exact change, computed from the destination's bytes ─────────────────


def _checked(root: Path, plan: npc_lineage.LineagePlan, remote: PublicationRemote, head: str) -> tuple[dict, object]:
    """Every pre-write check, against the destination's bytes at ``head``. Returns ``(facts, successor item)``."""
    if plan.campaign_id is not None and plan.campaign_id != remote.destination.campaign_id:
        raise DeltaRefusal(f"{npc_lineage.PLAN_INVALID}: the plan was built for a different campaign than the destination")
    exempt = exempt_for(plan)
    remote.verify_local_baseline(head, lineage_exempt=exempt)
    facts = npc_lineage.validate(plan, lambda path: remote.read_at(head, path))
    npc_lineage.require_signoff(root, plan)
    item = None
    if plan.kind == npc_lineage.KIND_RENAME:
        resolved = Path(root).resolve()
        item = npc_lineage.successor_item(
            root, plan, published_log=facts["log"],
            read_target=lambda target: remote.read_at(head, Path(target).relative_to(resolved).as_posix()),
        )
    return facts, item


def _preview(root: Path, plan: npc_lineage.LineagePlan, remote: PublicationRemote, head: str) -> dict:
    facts, item = _checked(root, plan, remote, head)
    record = {
        "version": 1, "plan_id": plan.plan_id, "kind": plan.kind, "plan_sha256": npc_lineage.plan_sha256(plan),
        "member": plan.member, "reason": plan.reason,
        "old": {"slug": plan.old_slug, "file_sha256": facts["file_sha256"], "body_sha256": facts["body_sha256"],
                "live_patched": plan.old["live_patched"]},
        "new": ({"slug": plan.new_slug, "name": plan.new["name"], "draft_sha256": item.draft_sha256,
                 "body_sha256": npc_publish.sha256_text(item.body)} if item is not None else None),
        "log_sha256": _digest(remote.read_at(head, PUBLISH_LOG_REL)),
        "destination": remote.destination.record(),
    }
    return {**record, "preview_sha256": _digest(npc_lineage._canonical(record))}


def preview_lineage(root: Path, plan_id: str) -> dict:
    """Validate against the destination and store the exact preview (writes only the preview file)."""
    root = Path(root).resolve()
    plan = npc_lineage.load_plan(root, plan_id)
    remote = PublicationRemote.load(root)
    head = _head(remote)
    preview = _preview(root, plan, remote, head)
    preview = {**preview, "destination": remote.destination.to_dict(), "baseline": {"revision": head}}
    path = preview_path(root, plan.plan_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, npc_lineage._canonical(preview).decode("utf-8"))
    return preview


def _stored(root: Path, plan_id: str) -> dict | None:
    try:
        data = json.loads(preview_path(root, plan_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ── Preparing and recovering a candidate ────────────────────────────────────


def _prepare(root, plan, request, remote, head, now):
    """``(changes, preimages, manifest)``, or a result dict when the preview is stale."""
    current = _preview(root, plan, remote, head)
    if current["preview_sha256"] != request.preview_sha256:
        return _result("stale", request, remote.destination.to_dict(),
                       reason="the preview is stale; the plan, the old dossier, the publish log or the destination changed",
                       affected_inputs=["lineage preview"])
    facts, item = _checked(root, plan, remote, head)
    stamp = (now() if now is not None else datetime.now(timezone.utc)).isoformat(timespec="seconds")
    changes = npc_lineage.change_set(
        plan, facts["log"], stamp, observed_sha=facts["body_sha256"], item=item,
        retired=npc_publish.parse_retired(remote.read_at(head, npc_publish.RETIRED_REL)),
        transaction={"publication": "remote", "publication_request_id": request.request_id},
    )
    receipt_path = npc_lineage.receipt_rel(plan.plan_id)
    manifest = build_manifest(request, {plan.member: (receipt_path, changes[receipt_path])})
    changes[manifest_path(request.request_id)] = manifest
    preimages = {path: _digest(remote.read_at(head, path)) for path in changes}
    return changes, preimages, manifest


def _reconcile(root: Path, attempt: PublicationAttempt, remote: PublicationRemote, plan_id: str) -> bool:
    """Apply the confirmed change set locally, only when every local preimage is still what the plan saw."""
    try:
        with authority_lock(root, exclusive=True, create=False):
            require_no_pending_transaction(root)
            changes: dict[str, bytes | None] = {}
            for path, preimage in attempt.preimages.items():
                content = remote.read_at(attempt.candidate_oid, path)
                local = (root / path).read_bytes() if (root / path).is_file() else None
                if local == content:
                    continue
                if _digest(local) != preimage:
                    return False
                changes[path] = content
            npc_lineage_apply.apply_changes(
                root, changes, proposal_id=f"npc-lineage-remote-{plan_id}",
                proposal_sha256=attempt.request.preview_sha256,
            )
        return True
    except (OSError, AuthorityError, DeltaRefusal):
        return False


def _confirmed(root, journal, attempt, remote, recovery, plan_id, *, reconcile: bool) -> dict:
    if attempt.status not in {"confirmed", "reconciled"}:
        attempt = journal.transition(attempt, "confirmed", remote_revision=recovery.remote_revision)
    if reconcile and attempt.status == "confirmed" and _reconcile(root, attempt, remote, plan_id):
        attempt = journal.transition(attempt, "reconciled")
    return _result("confirmed", attempt.request, remote.destination.to_dict(), recovery=recovery,
                   pending=attempt.status != "reconciled")


def _recover(root, journal, attempt, remote, plan_id, *, reconcile: bool) -> tuple[RecoveryResult, dict | None]:
    result = recover_attempt(attempt, remote)
    destination = remote.destination.to_dict()
    if result.status == "confirmed":
        return result, _confirmed(root, journal, attempt, remote, result, plan_id, reconcile=reconcile)
    if result.status == "unconfirmed":
        return result, _result("unconfirmed", attempt.request, destination, recovery=result,
                               reason="publication is unconfirmed; retry using the saved request ID")
    if result.status == "rejected":
        return result, _result("refused", attempt.request, destination, recovery=result,
                               reason="the designated publication branch rejected the write")
    return result, None


def _submit(root, plan, request, remote, journal, *, now=None) -> dict:
    destination = remote.destination.to_dict()
    attempt = journal.read(request.request_id)
    if attempt is None:
        head = _head(remote)
    else:
        lookup, resolved = _recover(root, journal, attempt, remote, plan.plan_id, reconcile=True)
        if resolved is not None:
            return resolved
        head = lookup.observed_head
    for _ in range(3):
        rejected = None
        with authority_lock(root, exclusive=False, create=False):
            require_no_pending_transaction(root)
            if attempt is None or attempt.status != "submitted" or attempt.expected_head != head:
                prepared = _prepare(root, plan, request, remote, head, now)
                if isinstance(prepared, dict):
                    return prepared
                changes, preimages, manifest = prepared
                if attempt is not None and attempt.status == "submitted":
                    attempt = journal.transition(attempt, "rejected")
                candidate = remote.create_candidate(
                    head, changes, allowed_paths=changes.keys(),
                    message=f"Rename or retire a published NPC ({request.request_id})",
                )
                attempt = journal.prepare(request, head, candidate, manifest, preimages)
                attempt = journal.transition(attempt, "submitted")
            try:
                remote.push_candidate(attempt.expected_head, attempt.candidate_oid)
            except PushRejected as exc:
                rejected = exc
                attempt = journal.transition(attempt, "rejected")
            except PublicationRemoteError:
                return _result("unconfirmed", request, destination,
                               reason="publication delivery is unconfirmed; retry using the saved request ID")
        lookup, resolved = _recover(root, journal, attempt, remote, plan.plan_id, reconcile=True)
        if rejected is not None and rejected.reason != "stale" and lookup.status not in {"confirmed", "retryable"}:
            return _result("refused", request, destination, reason=rejected.message)
        if resolved is not None:
            return resolved
        if rejected is None:
            return _result("unconfirmed", request, destination,
                           reason="the candidate has yet to be confirmed on the publication branch")
        head = lookup.observed_head
    return _result("stale", request, destination, reason="the publication branch kept advancing; retry after revalidation",
                   affected_inputs=["publication branch head"])


def _guarded(root, plan, request, remote, journal, *, now=None) -> dict:
    try:
        return _submit(root, plan, request, remote, journal, now=now)
    except (DeltaRefusal, AuthorityError, npc_publish.PublishRefusal, OSError, ValueError) as exc:
        stale = isinstance(exc, DeltaRefusal) and exc.exit_code == EXIT_STALE
        return _result("stale" if stale else "refused", request, remote.destination.to_dict(), reason=str(exc),
                       affected_inputs=[str(exc)] if stale else [])


def confirm_lineage(root: Path, plan_id: str, preview_sha: str, *, now=None) -> dict:
    root = Path(root).resolve()
    plan = npc_lineage.load_plan(root, plan_id)
    remote = PublicationRemote.load(root)
    stored = _stored(root, plan.plan_id)
    if not stored or stored.get("preview_sha256") != preview_sha:
        raise DeltaRefusal("the lineage preview is stale or missing; store an exact preview again", EXIT_STALE)
    destination = remote.destination
    request = PublicationRequest.create(
        destination.campaign_id, destination.remote_alias, destination.branch_ref, f"{REQUEST_PREFIX}{plan.plan_id}",
        preview_sha, (plan.member,), endpoint_sha256=destination.endpoint_sha256,
        campaign_prefix=destination.campaign_prefix,
    )
    journal = AttemptJournal(root, campaign_id=destination.campaign_id)
    with journal.lock(request.request_id):
        return _guarded(root, plan, request, remote, journal, now=now)


def retry_lineage(root: Path, request_id: str) -> dict:
    """Recover a saved lineage request: confirm it, finish local reconciliation, or resubmit its candidate."""
    root = Path(root).resolve()
    remote = PublicationRemote.load(root)
    journal = AttemptJournal(root, campaign_id=remote.destination.campaign_id)
    with journal.lock(request_id):
        attempt = journal.read(request_id)
        if attempt is None or not is_lineage_request(attempt.request):
            raise DeltaRefusal(f"no NPC lineage publication attempt for request {request_id}")
        plan = npc_lineage.load_plan(root, attempt.request.plan_id.removeprefix(REQUEST_PREFIX))
        _, resolved = _recover(root, journal, attempt, remote, plan.plan_id, reconcile=True)
        if resolved is not None:
            return resolved
        return _guarded(root, plan, attempt.request, remote, journal)
