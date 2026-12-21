"""Preview and commit one exact, chapter-independent NPC correction batch."""
from __future__ import annotations

import difflib
import json
from datetime import datetime, timezone
from pathlib import Path

from pipelines.summary_native import npc_authored, npc_lineage_apply, npc_publish
from pipelines.summary_native import npc_correction as correction
from pipelines.summary_native.authority import AuthorityError
from pipelines.summary_native.authority_apply import authority_lock, require_no_pending_transaction
from pipelines.summary_native.review.store import _reject_symlinks

from .correction_custody import CorrectionCustody
from .errors import EXIT_STALE, DeltaRefusal
from .publication_attempt import AttemptJournal, PublicationRequest, build_manifest, manifest_path, recover_attempt
from .publication_remote import PUBLISH_LOG_REL, PublicationRemote, PublicationRemoteError, PushRejected
from .publication_service import _result
from .records_io import read_json, write_json

REQUEST_PREFIX = "correction-"


def _json(record: dict) -> bytes:
    return (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def _digest(data: bytes | None) -> str | None:
    return correction.sha(data) if data is not None else None


class PreflightError(DeltaRefusal):
    def __init__(self, issues: dict[str, str]):
        self.issues = issues
        super().__init__("; ".join(f"{slug}: {reason}" for slug, reason in issues.items()))


def _cause(kind: str, reference: str) -> dict[str, str]:
    if kind not in {"summary", "gm-ruling"} or not reference.strip():
        raise DeltaRefusal("give a summary or GM ruling and its reference")
    return {"kind": kind, "reference": reference.strip()}


def _head(remote: PublicationRemote) -> str:
    head = remote.fetch_head()
    remote.verify_designation_at(head)
    return head


def _checked(root, members, remote, head, *, preparing=False):
    remote.verify_local_baseline(head)
    log = remote.baseline_at(head)
    retired = npc_publish.parse_retired(remote.read_at(head, npc_publish.RETIRED_REL))
    probe = CorrectionCustody(root, remote, head, preparing=preparing)
    prepared, issues = [], {}
    for member in members:
        try:
            prepared.append(correction.prepare_member(
                root, member, log, lambda path: remote.read_at(head, path), probe, retired,
            ))
        except (DeltaRefusal, AuthorityError, npc_authored.AuthoredError, npc_publish.PublishRefusal, OSError, ValueError) as exc:
            issues[member.slug] = str(exc)
    if issues:
        raise PreflightError(issues)
    if preparing:
        probe.save()
    return prepared


def prepare_custody(root: Path, values) -> dict:
    root = root.resolve()
    remote = PublicationRemote.load(root)
    with authority_lock(root, exclusive=False, create=False):
        require_no_pending_transaction(root)
        prepared = _checked(root, correction.selection(values), remote, _head(remote), preparing=True)
    return {"members": [item.facts() for item in prepared], "custody_prepared": True}


def _preview_record(cause, prepared, remote, head) -> dict:
    members = []
    for item in prepared:
        diff = "".join(difflib.unified_diff(
            item.old.decode().splitlines(keepends=True), item.rendered.decode().splitlines(keepends=True),
            fromfile=item.target, tofile=item.member.draft,
        ))
        members.append(dict(item.facts(), diff=diff))
    record = {"version": 1, "cause": cause, "members": members,
              "destination": remote.destination.to_dict(), "head": head,
              "destination_identity": remote.destination.record(),
              "log_sha256": _digest(remote.read_at(head, PUBLISH_LOG_REL))}
    return dict(record, preview_sha256=correction.sha(_json(record)))


def _preview_path(root: Path, digest: str) -> Path:
    root = root.resolve()
    path = root / correction.CORRECTIONS / "previews" / f"{correction.require_sha(digest)}.json"
    return _reject_symlinks(root, path)


def preview(root: Path, values, kind: str, reference: str, *, persist=True) -> dict:
    root = root.resolve()
    members = correction.selection(values)
    cause = _cause(kind, reference)
    remote = PublicationRemote.load(root)
    with authority_lock(root, exclusive=False, create=False):
        require_no_pending_transaction(root)
        head = _head(remote)
        record = _preview_record(cause, _checked(root, members, remote, head), remote, head)
        if persist:
            write_json(_preview_path(root, record["preview_sha256"]), record)
    return record


def show(root: Path, digest: str) -> dict:
    try:
        record = read_json(_preview_path(root, digest))
    except (OSError, ValueError) as exc:
        raise DeltaRefusal("the correction preview is missing or invalid; make a new preview", EXIT_STALE) from exc
    if not isinstance(record, dict) or record.get("preview_sha256") != digest or correction.sha(
        _json({key: value for key, value in record.items() if key != "preview_sha256"})
    ) != digest:
        raise DeltaRefusal("the saved correction preview changed; make a new preview", EXIT_STALE)
    return record


def is_correction_request(request: PublicationRequest) -> bool:
    return request.plan_id.startswith(REQUEST_PREFIX)


def _request(remote, record):
    dest = remote.destination
    digest = record["preview_sha256"]
    return PublicationRequest.create(
        dest.campaign_id, dest.remote_alias, dest.branch_ref, f"{REQUEST_PREFIX}{digest}", digest,
        (member["slug"] for member in record["members"]), endpoint_sha256=dest.endpoint_sha256,
        campaign_prefix=dest.campaign_prefix,
    )


def _changes(remote, head, request, record, prepared):
    log = remote.baseline_at(head)
    changes, receipts = {}, {}
    stamp = datetime.now(timezone.utc).isoformat()
    for item in prepared:
        slug = item.member.slug
        base = f"{correction.CORRECTIONS}/receipts/{request.request_id}/{slug}"
        receipt_path = base + "/receipt.json"
        artifacts = {}
        for kind, data in item.artifacts.items():
            path = f"{base}/{kind}.md"
            artifacts[kind] = {"path": path, "sha256": correction.sha(data)}
            changes[path] = data
        entry = dict(item.entry, published_at=stamp, correction_head=receipt_path,
                     correction_artifacts=artifacts)
        changes[item.target] = item.rendered
        log[slug] = entry
        receipt = {"version": 1, "kind": "correction", "slug": slug, "cause": record["cause"],
                   "publication_request_id": request.request_id, "previous": item.previous,
                   "target": item.target, "target_sha256": correction.sha(item.rendered),
                   "publication": entry, "approval": item.approval, "artifacts": artifacts}
        changes[receipt_path] = _json(receipt)
        receipts[slug] = (receipt_path, changes[receipt_path])
    changes[PUBLISH_LOG_REL] = _json(log)
    manifest = build_manifest(request, receipts)
    changes[manifest_path(request.request_id)] = manifest
    preimages = {path: _digest(remote.read_at(head, path)) for path in changes}
    if any(digest is not None for path, digest in preimages.items() if path.startswith(correction.CORRECTIONS + "/")):
        raise DeltaRefusal("correction receipt or retained artifacts already exist")
    return changes, preimages, manifest


def _reconcile(root, remote, attempt, outcome):
    try:
        with authority_lock(root, exclusive=True, create=False):
            require_no_pending_transaction(root)
            changes = {}
            for path, preimage in attempt.preimages.items():
                content = remote.read_at(attempt.candidate_oid, path)
                if remote.read_at(outcome.observed_head, path) != content:
                    return False
                local = correction.load_file(root, path) if (root / path).exists() else None
                if local != content:
                    if _digest(local) != preimage:
                        return False
                    changes[path] = content
            npc_lineage_apply.apply_changes(root, changes, proposal_id=attempt.request.plan_id,
                                           proposal_sha256=attempt.request.preview_sha256)
    except (OSError, AuthorityError, DeltaRefusal, ValueError):
        return False
    return True


def recover(root, remote, journal, attempt, *, reconcile: bool):
    outcome = recover_attempt(attempt, remote)
    if outcome.status != "confirmed":
        return outcome, None
    if attempt.status not in {"confirmed", "reconciled"}:
        attempt = journal.transition(attempt, "confirmed", remote_revision=outcome.remote_revision)
    if reconcile and attempt.status != "reconciled" and _reconcile(root, remote, attempt, outcome):
        attempt = journal.transition(attempt, "reconciled")
    return outcome, _result("confirmed", attempt.request, remote.destination.to_dict(),
                            recovery=outcome, pending=attempt.status != "reconciled")


def _submit(root, remote, journal, request, record, attempt):
    destination = remote.destination.to_dict()
    if attempt is not None:
        outcome, result = recover(root, remote, journal, attempt, reconcile=True)
        if result is not None:
            return result
        if outcome.status != "retryable":
            status = "refused" if outcome.status == "rejected" else "unconfirmed"
            return _result(status, request, destination, recovery=outcome,
                           reason="publication delivery is unresolved; check the saved request")
    with authority_lock(root, exclusive=False, create=False):
        require_no_pending_transaction(root)
        head = _head(remote)
        if record["head"] != head or record["destination_identity"] != remote.destination.record():
            return _result("stale", request, destination, reason="publication destination or head changed; preview again")
        members = correction.selection(f'{row["slug"]}={row["draft"]}' for row in record["members"])
        try:
            prepared = _checked(root, members, remote, head)
        except PreflightError as exc:
            return _result("stale", request, destination, reason=str(exc), member_reasons=exc.issues)
        if _preview_record(record["cause"], prepared, remote, head) != record:
            return _result("stale", request, destination, reason="correction inputs changed; preview again")
        if attempt is None:
            changes, preimages, manifest = _changes(remote, head, request, record, prepared)
            candidate = remote.create_candidate(head, changes, allowed_paths=changes.keys(),
                                                message=f"Publish NPC dossier corrections ({request.request_id})")
            attempt = journal.prepare(request, head, candidate, manifest, preimages)
        if attempt.status == "prepared":
            attempt = journal.transition(attempt, "submitted")
        try:
            remote.push_candidate(attempt.expected_head, attempt.candidate_oid)
        except PushRejected as exc:
            # The other copy of this exact candidate may already have been accepted.
            rejection = exc
        except PublicationRemoteError:
            return _result("unconfirmed", request, destination, reason="check delivery with the saved request ID")
        else:
            rejection = None
    outcome, result = recover(root, remote, journal, attempt, reconcile=True)
    if result is not None:
        return result
    if rejection is not None and outcome.status == "retryable":
        journal.transition(attempt, "rejected")
        return _result("stale" if rejection.reason == "stale" else "refused", request, destination,
                       reason=rejection.message, recovery=outcome)
    return _result("unconfirmed", request, destination, recovery=outcome,
                   reason="check delivery with the saved request ID")


def confirm(root: Path, digest: str) -> dict:
    root = root.resolve()
    record = show(root, digest)
    remote = PublicationRemote.load(root)
    request = _request(remote, record)
    journal = AttemptJournal(root, campaign_id=remote.destination.campaign_id)
    with journal.lock(request.request_id):
        return _submit(root, remote, journal, request, record, journal.read(request.request_id))


def retry(root: Path, request_id: str) -> dict:
    root = root.resolve()
    remote = PublicationRemote.load(root)
    journal = AttemptJournal(root, campaign_id=remote.destination.campaign_id)
    with journal.lock(request_id):
        attempt = journal.read(request_id)
        if attempt is None or not is_correction_request(attempt.request):
            raise DeltaRefusal(f"no NPC correction request {request_id}")
        _, result = recover(root, remote, journal, attempt, reconcile=True)
        if result is not None:
            return result
        return _submit(root, remote, journal, attempt.request, show(root, attempt.request.preview_sha256), attempt)
