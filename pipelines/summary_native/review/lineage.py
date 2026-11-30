"""The GM's sign-off on an NPC rename or retirement plan (spec 050, FR-003).

One review item per plan, action ``signoff_npc_rename`` | ``signoff_npc_retire``, bound to the exact plan
file and the exact old dossier bytes. It is recorded as the same ``document_signoff`` authority record a
draft sign-off uses, but a draft sign-off can never satisfy it: ``npc_lineage.lineage_signoff_current``
reads the action, the plan id and both digests.

No model call. Creating the item reads two files and writes only through ``create_review`` /
``save_decisions``.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pipelines.summary_native import npc_lineage
from pipelines.summary_native.review.models import (
    ReviewItem, ReviewManifest, SourceCustodyGeneration, SubjectReference,
)
from pipelines.summary_native.review.store import (
    ReviewStoreError, create_review, load_campaign_identity, read_snapshot, save_decisions,
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lineage_signoff_item(campaign_id, review_id: str, plan: npc_lineage.LineagePlan, plan_bytes: bytes,
                         old_bytes: bytes) -> ReviewItem:
    action = npc_lineage.SIGNOFF_ACTIONS[plan.kind]
    plan_path, old_path = npc_lineage.plan_rel(plan.plan_id), npc_lineage.npc_path(plan.old_slug)
    plan_digest, old_digest = _sha(plan_bytes), _sha(old_bytes)
    plan_source, old_source = f"plan-{plan_digest[:16]}", f"oldtarget-{old_digest[:16]}"
    if plan.kind == npc_lineage.KIND_RENAME:
        claim = f"Approve renaming {plan.old_slug} to {plan.new_slug} and retiring {plan.old_slug}."
    else:
        claim = f"Approve retiring {plan.old_slug} with no successor: {plan.reason}"
    excerpt = claim
    item_id = f"npc-lineage-{plan.plan_id}"
    details = {
        "plan_id": plan.plan_id, "plan_sha256": plan_digest, "kind": plan.kind,
        "old_slug": plan.old_slug, "new_slug": plan.new_slug, "reason": plan.reason,
        "old_file_sha256": plan.old["file_sha256"], "live_patched": plan.old["live_patched"],
    }
    return ReviewItem(
        item_id=item_id, revision=1, campaign_id=campaign_id, review_id=review_id, domain="npc_finding",
        subject_ref=SubjectReference(subject_id=uuid.uuid5(campaign_id, f"npc-lineage:{plan.old_slug}"), kind="entity"),
        occurrence_id=uuid.uuid5(campaign_id, f"npc-lineage-signoff:{plan.plan_id}"),
        locator={"source_path": plan_path, "anchor": "whole-plan"},
        claim_text=claim,
        evidence=({"source_id": plan_source, "source_path": plan_path, "anchor": "whole-plan",
                   "exact_excerpt": excerpt, "selected_span_sha256": _sha(excerpt.encode()),
                   "citation_resolved": True},),
        diagnostics=({"diagnostic_id": f"npc-lineage-signoff-{plan.plan_id[:12]}",
                      "legacy_code": "npc-lineage-signoff-required",
                      "message": "Independent exact-plan approval is required before the dossier is renamed or retired.",
                      "blocking": False,
                      "details": {"live_patched": plan.old["live_patched"]}},),
        categories={"citation_non_entailment"}, severity="needs_judgment", assignment_basis="gm_confirmed",
        rationale="A rename or retirement deletes a published dossier; it needs its own exact-bytes GM signature.",
        proposed_action={"action": action, "details": details},
        scope={"kind": "document", "value": plan_path},
        rule_versions=({"rule_id": "npc-lineage-signoff", "version": "1"},),
        input_bindings=(
            {"source_id": plan_source, "path": plan_path, "custody_sha256": plan_digest, "semantic_sha256": plan_digest},
            {"source_id": old_source, "path": old_path, "custody_sha256": old_digest, "semantic_sha256": old_digest},
        ),
    )


def create_lineage_review(root: Path, plan_id: str) -> dict:
    """Create the review carrying the plan's sign-off item (idempotent per plan id)."""
    root = Path(root).resolve()
    plan = npc_lineage.load_plan(root, plan_id)
    plan_bytes = (root / npc_lineage.plan_rel(plan.plan_id)).read_bytes()
    old_path = root / npc_lineage.npc_path(plan.old_slug)
    if not old_path.is_file():
        raise npc_lineage.LineageRefusal(npc_lineage.TARGET_MISSING, f"{npc_lineage.npc_path(plan.old_slug)} is missing")
    old_bytes = old_path.read_bytes()
    if hashlib.sha256(old_bytes).hexdigest() != plan.old["file_sha256"]:
        # a plan whose old bytes already moved cannot be signed; the GM builds a new one
        npc_lineage.check_old_target(plan, npc_lineage.disk_reader(root))
    identity = load_campaign_identity(root)
    review_id = f"npc-lineage-{plan.plan_id}"
    item = lineage_signoff_item(identity.campaign_id, review_id, plan, plan_bytes, old_bytes)
    now = datetime.now(timezone.utc)
    sources = [
        {"source_id": b.source_id, "path": b.path, "sha256": b.custody_sha256,
         "size": len(plan_bytes) if b.path == npc_lineage.plan_rel(plan.plan_id) else len(old_bytes)}
        for b in item.input_bindings
    ]
    custody = SourceCustodyGeneration(
        campaign_id=identity.campaign_id, review_id=review_id, generation=1, recorded_at=now, sources=tuple(sources),
    )
    manifest = ReviewManifest(
        campaign_id=identity.campaign_id, review_id=review_id, kind="npc_verification", generation=1,
        created_at=now, created_by="local-cli", selection=({"kind": "subject", "id": item.item_id},),
        items=({"campaign_id": identity.campaign_id, "review_id": review_id, "item_id": item.item_id,
                "revision": item.revision, "review_digest": item.review_digest},),
        source_manifest={"campaign_id": identity.campaign_id, "review_id": review_id, "generation": 1,
                         "digest": custody.custody_digest},
        rule_versions=({"rule_id": "npc-lineage-signoff", "version": "1"},),
    )
    created = create_review(root, manifest, custody, [item])
    return {**created, "item_id": item.item_id, "plan_id": plan.plan_id}


def sign_lineage(root: Path, review_id: str, *, item_id: str, plan_sha256: str,
                 expected_decision_revision: int = 0, reviewer: str = "GM") -> dict:
    """Approve exactly this plan's bytes; refuses when the digest differs from the reviewed plan."""
    root = Path(root).resolve()
    manifest, _custody, items = read_snapshot(root, review_id)
    item = next((v for v in items if v.item_id == item_id), None)
    if item is None or item.proposed_action.action not in npc_lineage.SIGNOFF_ACTIONS.values():
        raise ReviewStoreError("REVIEW_NPC_SIGNOFF_ITEM: exact NPC lineage signoff item is missing", "REVIEW_NPC_SIGNOFF_ITEM")
    if item.proposed_action.details.get("plan_sha256") != plan_sha256:
        raise ReviewStoreError("REVIEW_NPC_SIGNOFF_STALE: requested digest differs from the reviewed plan", "REVIEW_NPC_SIGNOFF_STALE")
    return save_decisions(root, review_id, {
        "version": 1, "request_id": f"npc-lineage-signoff-{item_id}-{expected_decision_revision}",
        "review_generation": manifest.generation, "reviewer": reviewer,
        "decisions": [{
            "item_id": item.item_id, "item_revision": item.revision, "review_digest": item.review_digest,
            "expected_decision_revision": expected_decision_revision, "verdict": "approve",
            "disposition": "document_signoff", "note": "Approved the exact NPC lineage plan bytes.",
        }],
    })
