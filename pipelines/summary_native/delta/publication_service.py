"""Prepare, publish and recover an exact selection of reviewed NPC dossiers."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from campaignlib.util import atomic_write_bytes
from pipelines.summary_native import npc_authored, npc_compose, npc_publish, npc_slug, schema
from pipelines.summary_native.authority import AuthorityError, ReviewDecisionRecord, load_ledger
from pipelines.summary_native.authority_apply import authority_lock, require_no_pending_transaction
from pipelines.summary_native.review.store import ReviewStoreError, read_review_state

from . import associations, census, npc_baseline, npc_update, review_binding
from .errors import EXIT_OK, EXIT_RECOVERY, EXIT_REFUSAL, EXIT_STALE, DeltaRefusal
from .plan import DeltaPlan, load_plan, plans_dir
from .publication_attempt import (
    AttemptJournal,
    PublicationAttempt,
    PublicationRequest,
    RecoveryResult,
    build_manifest,
    manifest_path,
    recover_attempt,
)
from .publication_remote import PUBLISH_LOG_REL, PublicationRemote, PublicationRemoteError, PushRejected
from .records_io import write_json
from .transfer import verified_npc_review_identity


def _digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _json(data: dict) -> bytes:
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def _local_bytes(root: Path, path: str) -> bytes | None:
    file = root
    for part in Path(path).parts:
        if part in {"..", ".git", "/"}:
            raise DeltaRefusal(f"publication requires a safe campaign path: {path}")
        file /= part
        if file.is_symlink():
            raise DeltaRefusal(f"publication cannot use a symbolic link: {path}", EXIT_STALE)
    try:
        return file.read_bytes()
    except FileNotFoundError:
        return None


def _head(remote: PublicationRemote) -> str:
    head = remote.fetch_head()
    remote.verify_designation_at(head)
    return head


def _current_events(events: list[dict], item_ids: set[str]) -> dict[str, dict]:
    current = {}
    for event in events:
        if event.get("item_id") in item_ids and event.get("kind") != "rebind":
            current[event["item_id"]] = event
    return current


def _approval_digests(root: Path, plan: DeltaPlan, slugs: set[str]) -> dict[str, str]:
    binding = review_binding.load_binding(root, plan.plan_id, "npc", "publication")
    if binding is None or not binding.review_id:
        return {}
    try:
        _, items, events, _ = read_review_state(root, binding.review_id)
    except ReviewStoreError as exc:
        raise DeltaRefusal(f"cannot read NPC review {binding.review_id}: {exc}") from exc
    selected = {}
    for item in items:
        action = item.proposed_action
        if action.action == "signoff_npc_draft":
            slug = npc_slug.slug_for(action.details["npc"])
            if slug in slugs:
                selected[item.item_id] = (slug, item.review_digest)
    current = _current_events(events, set(selected))
    return {
        f"signoff:{slug}": _digest(_json({
            "review_id": binding.review_id, "item_id": item_id, "review_digest": digest, "event": current[item_id],
        }))
        for item_id, (slug, digest) in selected.items() if item_id in current
    }


def _preview(root: Path, plan: DeltaPlan, subjects: Iterable[str], remote: PublicationRemote,
             head: str, log: dict) -> dict:
    _, rows = npc_update._members_for(root, plan, subjects)
    graph = npc_update.load_graph(root, plan.plan_id)
    stems = [row["stem"] for row in rows]
    digests = npc_update.current_digests(root, plan.plan_id, graph, items=stems)
    approval_inputs = {
        node.key: digests.get(node) for stem in stems for node in graph.dependencies(stem)
        if node.kind not in {"draft", "evidence", "composition"} or node.key.startswith(f"{schema.AUTHORED_DIR}/")
    }
    review_inputs = [
        census.census_path(root, plan.plan_id),
        associations.store_path(root, plan.plan_id),
        *(npc_update.delta_dir(root, plan.plan_id) / f"{stem}.spans.json" for stem in stems),
    ]
    approval_inputs.update(
        (path.relative_to(root).as_posix(), _digest(_local_bytes(root, path.relative_to(root).as_posix())))
        for path in review_inputs
    )
    approval_inputs.update(_approval_digests(root, plan, {row["slug"] for row in rows}))
    return npc_update.publish_preview(
        root, plan, [row["subject"] for row in rows], published_log=log,
        read_target=lambda path: remote.read_at(head, path),
        destination=remote.destination.record(), approval_inputs=approval_inputs,
    )


class PublicationPreflightError(DeltaRefusal):
    def __init__(self, report: dict) -> None:
        self.report = report
        super().__init__("NPC publication preflight found mismatches", EXIT_STALE)


def preflight(root: Path, plan: DeltaPlan, subjects: Iterable[str]) -> dict:
    """Check the exact candidate and designated branch before independent GM sign-off."""
    root = root.resolve()
    remote = PublicationRemote.load(root)
    if plan.campaign_identity != remote.destination.campaign_id:
        raise DeltaRefusal("the plan has a different campaign identity from the publication destination")
    head = _head(remote)
    remote.verify_local_baseline(head)
    _, rows = npc_update._members_for(root, plan, subjects)
    with verified_npc_review_identity(root, remote, head):
        return _eligibility(root, plan, rows, remote, head, remote.baseline_at(head))


def _eligibility(root: Path, plan: DeltaPlan, rows: list[dict], remote: PublicationRemote, head: str, log: dict) -> dict:
    state = npc_update.load_state(root, plan.plan_id)
    rdir = npc_baseline.npc_root_for(root) / state["range"]
    graph = npc_update.load_graph(root, plan.plan_id)
    tracked_changes = set(_tracked_inputs(root, plan, graph, rows, remote, head))
    issues = {path: "authoritative input differs from the publication branch" for path in sorted(tracked_changes)}
    for row in npc_update.stale_correction_members(rows, log):
        issues[f"{schema.NPCS_DIR}/{row['slug']}.md"] = (
            f"{row['subject']}: published correction changed the baseline; draft and review this delta again"
        )
    verdicts, reviewed = {}, {}
    source_root = Path(plan.campaign_root) if plan.campaign_root is not None else root
    selected_sources = {Path(source.path).relative_to(source_root).as_posix(): source.sha256 for source in plan.sources}
    current = npc_update.current_digests(root, plan.plan_id, graph, items=[row["stem"] for row in rows])
    destination = remote.destination.record()
    for row in rows:
        subject, stem, slug = row["subject"], row["stem"], row["slug"]
        files = {
            group: rdir / group / f"{stem}.md" for group in ("draft", "evidence", "gm")
        }
        files["spans"] = npc_update.delta_dir(root, plan.plan_id) / f"{stem}.spans.json"
        captured = {group: _local_bytes(root, path.relative_to(root).as_posix()) for group, path in files.items()}
        for group, data in captured.items():
            if data is None:
                issues[files[group].relative_to(root).as_posix()] = f"{subject}: required {group} is missing"
        if any(data is None for data in captured.values()):
            continue

        authored = npc_compose.authored_path_for(root, subject)
        authored_rel = authored.relative_to(root).as_posix()
        authored_bytes = _local_bytes(root, authored_rel)
        expected = npc_compose.compose_text(
            subject, captured["draft"].decode(), npc_authored.parse_secrets(authored_bytes, authored, subject),
            authored_bytes,
        ).encode()
        if captured["gm"] != expected:
            issues[files["gm"].relative_to(root).as_posix()] = (
                f"{subject}: composition differs from the final draft or authored bytes"
            )
        sparse = npc_update.sparse_from_json(json.loads(captured["spans"]))
        verification = npc_update.verify_text(
            files["draft"].parent, stem, subject, list(sparse.spans), list(sparse.missing_scope),
            captured["evidence"].decode(), npc_authored.parse_manual(authored_bytes, authored, subject),
            persist=False, draft_text=captured["draft"].decode(),
        )
        verdicts[subject] = verification.verdict
        if verification.verdict != "pass":
            codes = ", ".join(sorted({finding.code for finding in verification.failures}))
            issues[files["draft"].relative_to(root).as_posix()] = f"{subject}: final verification failed ({codes})"
        sources = {**selected_sources, authored_rel: _digest(authored_bytes)}
        for node, digest in graph.dependencies(stem).items():
            if node.kind in {"association", "identity_ruling", "rule", "shared_source"}:
                sources[node.key] = current.get(node)
            if node.kind in {"shared_source", "evidence", "association"} and current.get(node) != digest:
                issues[node.key] = f"{subject}: evidence input changed after drafting"
        target = f"{schema.NPCS_DIR}/{slug}.md"
        reviewed[slug] = _digest(_json({
            "destination": destination,
            "target": target,
            "target_sha256": _digest(remote.read_at(head, target)),
            "log_entry_sha256": _digest(_json(log.get(slug))),
            "sources": sources,
            "artifacts": {group: _digest(data) for group, data in captured.items()},
        }))
    return {"plan_id": plan.plan_id, "destination": remote.destination.to_dict(), "revision": head,
            "eligible": not issues, "issues": issues, "affected_inputs": sorted(issues), "reviewed": reviewed,
            "verification": verdicts}


def store_preview(root: Path, plan: DeltaPlan, subjects: Iterable[str]) -> dict:
    root = root.resolve()
    remote = PublicationRemote.load(root)
    if plan.campaign_identity != remote.destination.campaign_id:
        raise DeltaRefusal("the plan has a different campaign identity from the publication destination")
    head = _head(remote)
    remote.verify_local_baseline(head)
    log = remote.baseline_at(head)
    with verified_npc_review_identity(root, remote, head):
        _, rows = npc_update._members_for(root, plan, subjects)
        report = _eligibility(root, plan, rows, remote, head, log)
        if not report["eligible"]:
            raise PublicationPreflightError(report)
        preview = _preview(root, plan, [row["subject"] for row in rows], remote, head, log)
    preview.update(destination=remote.destination.to_dict(),
                   baseline={"revision": head, "log_sha256": _digest(remote.read_at(head, PUBLISH_LOG_REL))})
    if npc_update.load_stored_preview(root, plan.plan_id) != preview:
        write_json(npc_update.preview_record_path(root, plan.plan_id), preview)
    return preview


def _result(status: str, request: PublicationRequest, destination: dict, *, reason: str | None = None,
            recovery: RecoveryResult | None = None, pending: bool = False, affected_inputs=(),
            intervening_receipt=None, member_reasons: dict[str, str] | None = None) -> dict:
    recovery = recovery or RecoveryResult(status)
    receipts = {member: json.loads(data) for member, data in recovery.receipt_bytes.items()}
    return {
        "plan_id": request.plan_id,
        "published": status == "confirmed",
        "publication_status": status,
        "destination": destination,
        "request_id": request.request_id,
        "remote_revision": recovery.remote_revision,
        "observed_head": recovery.observed_head,
        "receipt_refs": recovery.receipt_refs,
        "local_reconciliation_pending": pending,
        "affected_inputs": list(affected_inputs),
        "intervening_receipt": intervening_receipt,
        "reason": reason,
        "members": [
            {"subject": member, "slug": npc_slug.slug_for(member),
             "outcome": "published" if member in receipts else "held",
             "reason": (member_reasons or {}).get(member, reason), "receipt": receipts.get(member)}
            for member in request.members
        ],
        "exit_code": {"confirmed": EXIT_OK, "stale": EXIT_STALE, "unconfirmed": EXIT_RECOVERY}.get(status, EXIT_REFUSAL),
    }


def _match_selection(subjects: tuple[str, ...], members: Iterable[str]) -> bool:
    return {npc_slug.slug_for(name) for name in subjects} == {npc_slug.slug_for(name) for name in members}


def _stored_preview(root: Path, plan_id: str) -> dict | None:
    try:
        preview = npc_update.load_stored_preview(root, plan_id)
    except (OSError, ValueError) as exc:
        raise DeltaRefusal("the saved publication preview is unreadable; store it again", EXIT_STALE) from exc
    if preview is not None and not isinstance(preview, dict):
        raise DeltaRefusal("the saved publication preview is invalid; store it again", EXIT_STALE)
    return preview


def _request_from_preview(plan: DeltaPlan, subjects: tuple[str, ...], preview_sha: str,
                          preview: dict | None, remote: PublicationRemote) -> PublicationRequest:
    destination = remote.destination
    if not preview or preview.get("preview_sha256") != preview_sha or not preview.get("destination"):
        raise DeltaRefusal("the publication preview is stale or missing; store an exact preview again", EXIT_STALE)
    try:
        selected = tuple(row["subject"] for row in preview["members"])
    except (KeyError, TypeError) as exc:
        raise DeltaRefusal("the saved publication selection is invalid; store a preview again", EXIT_STALE) from exc
    if not _match_selection(subjects, selected):
        raise DeltaRefusal("the selected NPCs differ from the saved publication preview", EXIT_STALE)
    if preview["destination"] != destination.to_dict() or plan.campaign_identity != destination.campaign_id:
        raise DeltaRefusal("the publication preview names a different destination or campaign", EXIT_STALE)
    return PublicationRequest.create(
        destination.campaign_id, destination.remote_alias, destination.branch_ref, plan.plan_id,
        preview_sha, selected, endpoint_sha256=destination.endpoint_sha256,
        campaign_prefix=destination.campaign_prefix,
    )


def _intervening_receipt(remote: PublicationRemote, head: str, log: dict, subjects: tuple[str, ...]) -> dict | None:
    prefix = str(Path(manifest_path("0" * 64)).parent)
    for path in remote.list_paths(head, prefix):
        try:
            manifest = json.loads(remote.read_at(head, path))
            destination = remote.destination
            request = manifest["request"]
            if (
                request["campaign_id"] != destination.campaign_id
                or request.get("campaign_prefix", "") != destination.campaign_prefix
            ):
                continue
            refs = manifest["receipts"]
            for subject in subjects:
                entry = refs.get(subject)
                if entry is None:
                    continue
                raw = remote.read_at(head, entry["path"])
                if raw is None or _digest(raw) != entry["sha256"]:
                    continue
                receipt = json.loads(raw)
                if receipt.get("target_sha256") == log.get(npc_slug.slug_for(subject), {}).get("published_sha256"):
                    return {"request_id": manifest["request_id"], "receipt_ref": entry["path"], "subject": subject}
        except (KeyError, TypeError, ValueError, AttributeError, PublicationRemoteError):
            continue
    return None


def _tracked_inputs(root: Path, plan: DeltaPlan, graph, rows: list[dict], remote: PublicationRemote,
                    head: str) -> list[str]:
    source_root = Path(plan.campaign_root) if plan.campaign_root is not None else root
    sources = {Path(source.path).relative_to(source_root).as_posix(): source.sha256 for source in plan.sources}
    tracked = set(sources)
    for row in rows:
        for node in graph.dependencies(row["stem"]):
            if node.kind in {"shared_source", "identity_ruling", "rule"} or node.key.startswith(
                f"{schema.AUTHORED_DIR}/"
            ):
                tracked.add(node.key)
    changed = []
    for path in sorted(tracked):
        remote_bytes = remote.read_at(head, path)
        local_bytes = _local_bytes(root, path)
        if remote_bytes != local_bytes or (path in sources and _digest(remote_bytes) != sources[path]):
            changed.append(path)
    return changed


def _proof_bytes(root: Path, binding, slugs: set[str]) -> bytes:
    """Retain only the review items, decision events and ledger records for this selection."""
    if not binding.review_id:
        raise DeltaRefusal("the publication binding has no native review")
    manifest, items, events, _ = read_review_state(root, binding.review_id)
    selected = {decision.id for decision in binding.decisions if decision.member in slugs}
    current = _current_events(events, selected)
    ledger = load_ledger(root)
    approval_events = {event.get("event_id") for event in current.values()}
    accepted = [
        record.model_dump(mode="json") for record in ledger.records
        if isinstance(record, ReviewDecisionRecord) and record.status == "accepted"
        and record.review_id == binding.review_id and record.item_id in selected and record.event_id in approval_events
    ]
    if {record["item_id"] for record in accepted} != selected:
        raise DeltaRefusal("the exact selected review decisions must be present in the native authority ledger")
    return _json({
        "version": 1, "campaign_id": str(manifest.campaign_id), "review_id": binding.review_id,
        "plan_sha256": binding.plan_sha256, "rules_sha256": binding.rules_sha256,
        "members": {slug: binding.member_hashes[slug] for slug in sorted(slugs)},
        "items": [item.model_dump(mode="json") for item in items if item.item_id in selected],
        "decisions": list(current.values()), "authority_records": accepted,
    })


def _snapshot_evidence(root: Path, plan: DeltaPlan, state: dict, rows: list[dict]) -> dict[str, bytes]:
    directory = npc_baseline.npc_root_for(root) / state["range"]
    paths = {
        plans_dir(root) / f"{plan.plan_id}-r{plan.revision}.json",
    }
    for row in rows:
        stem = row["stem"]
        paths.update({
            directory / "draft" / f"{stem}.md",
            directory / "gm" / f"{stem}.md",
            directory / "evidence" / f"{stem}.md",
            npc_update.delta_dir(root, plan.plan_id) / f"{stem}.spans.json",
        })
    evidence = {}
    for path in sorted(paths):
        rel = path.relative_to(root).as_posix()
        data = _local_bytes(root, rel)
        if data is None:
            raise DeltaRefusal(f"required publication evidence is missing: {rel}", EXIT_STALE)
        evidence[rel] = data
    return evidence


def _verified_snapshot(root: Path, plan: DeltaPlan, state: dict, rows: list[dict], evidence: dict[str, bytes],
                       preview: dict, remote: PublicationRemote, head: str) -> tuple[dict, dict]:
    rdir = npc_baseline.npc_root_for(root) / state["range"]
    expected = {row["subject"]: row for row in preview["members"]}
    verdicts = {}
    bodies = {}
    for row in rows:
        subject, stem = row["subject"], row["stem"]
        draft, gm, pack = [
            evidence[(rdir / group / f"{stem}.md").relative_to(root).as_posix()]
            for group in ("draft", "gm", "evidence")
        ]
        for field, data in (("draft_sha256", draft), ("composition_sha256", gm), ("evidence_sha256", pack)):
            if expected[subject][field] != _digest(data):
                raise DeltaRefusal(f"{subject}: {field} changed while preparing publication", EXIT_STALE)
        spans_path = npc_update.delta_dir(root, plan.plan_id) / f"{stem}.spans.json"
        sparse = npc_update.sparse_from_json(json.loads(evidence[spans_path.relative_to(root).as_posix()]))
        authored = npc_compose.authored_path_for(root, subject)
        authored_path = authored.relative_to(root).as_posix()
        authored_bytes = remote.read_at(head, authored_path)
        if authored_bytes != _local_bytes(root, authored_path):
            raise DeltaRefusal(f"reviewed authored input differs from the publication branch: {authored_path}", EXIT_STALE)
        manual = npc_authored.parse_manual(authored_bytes, authored, subject)
        verification = npc_update.verify_text(
            rdir / "draft", stem, subject, list(sparse.spans), list(sparse.missing_scope),
            pack.decode(), manual, persist=False, draft_text=draft.decode(),
        )
        verdicts[subject] = verification.to_dict().get("verdict")
        bodies[subject] = npc_publish.reviewed_gm_body(gm)
    return verdicts, bodies


def _prepare(root: Path, plan: DeltaPlan, request: PublicationRequest, preview: dict,
             remote: PublicationRemote, head: str, now) -> tuple[dict[str, bytes], dict[str, str | None], bytes] | dict:
    destination = remote.destination.to_dict()
    log = remote.baseline_at(head)
    state, rows = npc_update._members_for(root, plan, request.members)
    current = _preview(root, plan, request.members, remote, head, log)
    if current["preview_sha256"] != request.preview_sha256:
        prior = {row["slug"]: row for row in preview["members"]}
        affected = [
            f"{row['subject']}: {field}" for row in current["members"]
            for field in ("draft_sha256", "composition_sha256", "evidence_sha256", "target_sha256", "log_entry_sha256")
            if row[field] != prior.get(row["slug"], {}).get(field)
        ]
        previous_inputs = preview.get("approval_inputs", {})
        current_inputs = current["approval_inputs"]
        affected.extend(
            path for path in sorted(set(previous_inputs) | set(current_inputs))
            if previous_inputs.get(path) != current_inputs.get(path)
        )
        return _result("stale", request, destination,
                       reason="the preview is stale; one or more reviewed publication inputs changed",
                       affected_inputs=affected or ["plan or publication destination"],
                       intervening_receipt=_intervening_receipt(remote, head, log, request.members))
    graph = npc_update.load_graph(root, plan.plan_id)
    eligibility = _eligibility(root, plan, rows, remote, head, log)
    if not eligibility["eligible"]:
        return _result("stale", request, destination, reason="NPC publication preflight found mismatches",
                       affected_inputs=eligibility["affected_inputs"])
    slugs = {row["slug"] for row in rows}
    evidence = _snapshot_evidence(root, plan, state, rows)
    verification, bodies = _verified_snapshot(root, plan, state, rows, evidence, preview, remote, head)
    binding = review_binding.require_fresh(
        root, plan, "npc", members=slugs, required=True, enforce_decisions=False, persist=False,
    )
    holds = review_binding.member_holds(binding, slugs)
    _, review_items, _, _ = read_review_state(root, binding.review_id)
    for review_item in review_items:
        action = review_item.proposed_action
        if action.action != "signoff_npc_draft":
            continue
        slug = npc_slug.slug_for(action.details["npc"])
        if slug in slugs and action.details.get("publication_sha256") != eligibility["reviewed"][slug]:
            holds[slug] = "the destination or exact reviewed publication inputs changed; run delta review handoff"
    items = npc_publish.plan_publish(
        root, npc_baseline.npc_root_for(root) / state["range"], names=request.members,
        source=npc_publish.SOURCE_SN,
        verification=verification,
        dependency_graph=graph, current_digests=npc_update.current_digests(
            root, plan.plan_id, graph, items=[row["stem"] for row in rows],
        ),
        published_log=log, read_target=lambda target: remote.read_at(head, target.relative_to(root).as_posix()),
        retired=npc_publish.parse_retired(remote.read_at(head, npc_publish.RETIRED_REL)),
    )
    held = {item.name: item.refusal or holds[item.slug] for item in items if item.refusal or item.slug in holds}
    if held:
        return _result("refused", request, destination, reason="the exact publication selection contains a held member",
                       member_reasons=held)
    if {item.name for item in items} != set(request.members):
        raise DeltaRefusal("the publication items no longer match the saved preview", EXIT_STALE)
    for item in items:
        if item.body != bodies[item.name] or item.draft_sha256 != next(
            row["draft_sha256"] for row in preview["members"] if row["subject"] == item.name
        ):
            raise DeltaRefusal(f"{item.name}: the reviewed output changed while preparing publication", EXIT_STALE)
    evidence_path = manifest_path(request.request_id).removesuffix(".json") + ".review.json"
    evidence[evidence_path] = _proof_bytes(root, binding, slugs)
    for path, data in evidence.items():
        if path != evidence_path and _local_bytes(root, path) != data:
            raise DeltaRefusal(f"publication evidence changed while preparing: {path}", EXIT_STALE)
    if _tracked_inputs(root, plan, graph, rows, remote, head):
        raise DeltaRefusal("reviewed authoritative inputs changed while preparing publication", EXIT_STALE)
    if _preview(root, plan, request.members, remote, head, log)["preview_sha256"] != request.preview_sha256:
        raise DeltaRefusal("publication inputs changed while preparing the candidate", EXIT_STALE)
    stamp = (now() if now is not None else datetime.now(timezone.utc)).isoformat(timespec="seconds")
    changes = {}
    receipts = {}
    for item in items:
        path = item.target.relative_to(root).as_posix()
        receipt_path = (npc_update.receipts_dir(root, plan.plan_id) / f"{item.slug}.json").relative_to(root).as_posix()
        target, entry, receipt = npc_publish.prepare_member_publication(item, stamp, log.get(item.slug))
        changes[path] = target
        log[item.slug] = entry
        changes[receipt_path] = receipt
        receipts[item.name] = (receipt_path, receipt)
    changes[PUBLISH_LOG_REL] = _json(log)
    preimages = {path: _digest(remote.read_at(head, path)) for path in changes}
    manifest = build_manifest(request, receipts, evidence=evidence)
    changes[manifest_path(request.request_id)] = manifest
    for path, data in evidence.items():
        previous = remote.read_at(head, path)
        if previous is not None and previous != data:
            raise DeltaRefusal(f"tracked publication evidence differs from reviewed bytes: {path}", EXIT_STALE)
        if previous is None:
            changes[path] = data
    return changes, preimages, manifest


def _reconcile(root: Path, attempt: PublicationAttempt, remote: PublicationRemote, observed_head: str) -> bool:
    """Apply confirmed output files only when every local preimage is still safe."""
    try:
        with authority_lock(root, exclusive=True, create=False):
            require_no_pending_transaction(root)
            staged = remote.staged_paths(attempt.preimages)
            changes = {}
            for path, preimage in attempt.preimages.items():
                content = remote.read_at(attempt.candidate_oid, path)
                local = _local_bytes(root, path)
                if content is None:
                    return False
                if observed_head != attempt.candidate_oid:
                    latest = remote.read_at(observed_head, path)
                    if latest != content:
                        if latest == local:
                            continue
                        return False
                if content != local:
                    if path in staged or _digest(local) != preimage:
                        return False
                    changes[path] = content
            for path, content in changes.items():
                if _digest(_local_bytes(root, path)) != attempt.preimages[path]:
                    return False
                atomic_write_bytes(root / path, content)
        return True
    except (OSError, AuthorityError, DeltaRefusal):
        return False


def _confirmed(root: Path, journal: AttemptJournal, attempt: PublicationAttempt, remote: PublicationRemote,
               recovery: RecoveryResult, *, reconcile: bool) -> dict:
    if attempt.status not in {"confirmed", "reconciled"}:
        attempt = journal.transition(attempt, "confirmed", remote_revision=recovery.remote_revision)
    if reconcile and attempt.status == "confirmed" and _reconcile(root, attempt, remote, recovery.observed_head):
        attempt = journal.transition(attempt, "reconciled")
    return _result("confirmed", attempt.request, remote.destination.to_dict(), recovery=recovery,
                   pending=attempt.status != "reconciled")


def _recover(root: Path, journal: AttemptJournal, attempt: PublicationAttempt, remote: PublicationRemote,
             *, reconcile: bool) -> tuple[RecoveryResult, dict | None]:
    result = recover_attempt(attempt, remote)
    destination = remote.destination.to_dict()
    if result.status == "confirmed":
        return result, _confirmed(root, journal, attempt, remote, result, reconcile=reconcile)
    if result.status == "unconfirmed":
        return result, _result("unconfirmed", attempt.request, destination, recovery=result,
                               reason="publication is unconfirmed; retry using the saved request ID")
    if result.status == "rejected":
        return result, _result("refused", attempt.request, destination, recovery=result,
                               reason="the designated publication branch rejected the write")
    return result, None


def _submit(root: Path, plan: DeltaPlan, request: PublicationRequest, preview: dict | None,
            remote: PublicationRemote, journal: AttemptJournal, *, now=None) -> dict:
    destination = remote.destination.to_dict()
    request_id = request.request_id
    attempt = journal.read(request_id)
    if attempt is None:
        head = _head(remote)
    else:
        lookup, resolved = _recover(root, journal, attempt, remote, reconcile=True)
        if resolved is not None:
            return resolved
        head = lookup.observed_head
        preview = _stored_preview(root, plan.plan_id)
    for _ in range(3):
        if not preview or preview.get("preview_sha256") != request.preview_sha256 or not preview.get("destination"):
            return _result("stale", request, destination, reason="the saved publication preview changed")
        rejected = None
        with authority_lock(root, exclusive=False, create=False):
            require_no_pending_transaction(root)
            with verified_npc_review_identity(root, remote, head):
                prepared = _prepare(root, plan, request, preview, remote, head, now)
            if isinstance(prepared, dict):
                return prepared
            changes, preimages, manifest = prepared
            if attempt is not None and attempt.status == "submitted" and attempt.expected_head == head:
                previous_evidence = json.loads(attempt.manifest_bytes).get("evidence")
                if previous_evidence != json.loads(manifest).get("evidence"):
                    return _result("stale", request, destination,
                                   reason="review proof changed before the original candidate could be retried",
                                   affected_inputs=["selected review proof"])
            if attempt is None or attempt.status != "submitted" or attempt.expected_head != head:
                if attempt is not None and attempt.status == "submitted":
                    attempt = journal.transition(attempt, "rejected")
                candidate = remote.create_candidate(
                    head, changes, allowed_paths=changes.keys(), message=f"Publish reviewed NPCs ({request_id})",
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
        lookup, resolved = _recover(root, journal, attempt, remote, reconcile=True)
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


def _guard_submission(root: Path, plan: DeltaPlan, request: PublicationRequest, preview: dict | None,
                      remote: PublicationRemote, journal: AttemptJournal, *, now=None) -> dict:
    try:
        return _submit(root, plan, request, preview, remote, journal, now=now)
    except (DeltaRefusal, AuthorityError, npc_publish.PublishRefusal, npc_authored.AuthoredError, OSError, ValueError) as exc:
        stale = isinstance(exc, DeltaRefusal) and exc.exit_code == EXIT_STALE
        return _result("stale" if stale else "refused", request, remote.destination.to_dict(), reason=str(exc),
                       affected_inputs=[str(exc)] if stale else [])


def confirm_publication(root: Path, plan: DeltaPlan, subjects: Iterable[str], preview_sha: str, *, now=None) -> dict:
    root = root.resolve()
    selected = tuple(subjects)
    remote = PublicationRemote.load(root)
    journal = AttemptJournal(root, campaign_id=remote.destination.campaign_id)
    prior = next(
        (entry for entry in journal.records() if entry.request.plan_id == plan.plan_id
         and entry.request.preview_sha256 == preview_sha and _match_selection(selected, entry.request.members)),
        None,
    )
    preview = None if prior else _stored_preview(root, plan.plan_id)
    request = prior.request if prior else _request_from_preview(plan, selected, preview_sha, preview, remote)
    with journal.lock(request.request_id):
        return _guard_submission(root, plan, request, preview, remote, journal, now=now)


def publication_status(root: Path, plan_id: str | None = None, request_id: str | None = None) -> dict:
    root = root.resolve()
    remote = PublicationRemote.load(root)
    journal = AttemptJournal(root, campaign_id=remote.destination.campaign_id)

    def status(record: PublicationAttempt) -> dict:
        with journal.lock(record.request.request_id):
            attempt = journal.read(record.request.request_id)
            from . import publication_correction

            if publication_correction.is_correction_request(attempt.request):
                recovery, resolved = publication_correction.recover(root, remote, journal, attempt, reconcile=False)
            else:
                recovery, resolved = _recover(root, journal, attempt, remote, reconcile=False)
            return resolved or _result(
                "unconfirmed", attempt.request, remote.destination.to_dict(), recovery=recovery,
                reason="publication may be retried using the saved request ID",
            )

    if request_id is not None:
        attempt = journal.read(request_id)
        if attempt is None or (plan_id is not None and attempt.request.plan_id != plan_id):
            raise DeltaRefusal(f"no NPC publication attempt for request {request_id}")
        return status(attempt)
    records = journal.records() if plan_id is not None else journal.pending()
    return {"requests": [status(record) for record in records
                         if plan_id is None or record.request.plan_id == plan_id], "exit_code": EXIT_OK}


def retry_publication(root: Path, request_id: str) -> dict:
    root = root.resolve()
    remote = PublicationRemote.load(root)
    journal = AttemptJournal(root, campaign_id=remote.destination.campaign_id)
    from . import publication_correction, publication_lineage

    peek = journal.read(request_id)
    if peek is not None and publication_correction.is_correction_request(peek.request):
        return publication_correction.retry(root, request_id)
    if peek is not None and publication_lineage.is_lineage_request(peek.request):  # rename or retire (spec 050)
        return publication_lineage.retry_lineage(root, request_id)  # takes the request lock itself
    with journal.lock(request_id):
        attempt = journal.read(request_id)
        if attempt is None:
            raise DeltaRefusal(f"no NPC publication attempt for request {request_id}")
        _, resolved = _recover(root, journal, attempt, remote, reconcile=True)
        if resolved is not None:
            return resolved
        plan_id = attempt.request.plan_id
        plan = load_plan(plans_dir(root), plan_id)
        return _guard_submission(root, plan, attempt.request, None, remote, journal)
