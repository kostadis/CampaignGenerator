"""Campaign-local durable storage for review manifests and immutable records."""
from __future__ import annotations

import re
import uuid
import contextlib
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from pydantic import ValidationError

from pipelines.summary_native import noise, npc_check, npc_verify, schema
from pipelines.summary_native.authority import AuthorityError, load_ledger, sha256_bytes
from pipelines.summary_native.authority_apply import (
    TransactionTarget,
    _load_journal,
    _prepare_transaction_locked,
    authority_lock,
    recover_transaction,
    pending_transaction,
    require_no_pending_transaction,
    transaction_recovery_error,
    validate_ledger_tip,
    ledger_tip_path,
    _json_bytes,
    _tip_bytes,
    authority_dir,
)
from pipelines.summary_native.authority import AuthorityLedger, ReviewArtifactRef, ReviewDecisionRecord, ledger_bytes, ledger_path
from pipelines.summary_native.review.decision_state import current_decision, index_events
from pipelines.summary_native.review import custody as review_custody
from pipelines.summary_native.review.models import (
    ReviewItem,
    ReviewKind,
    ReviewManifest,
    SourceCustodyGeneration,
    canonical_bytes,
    model_from_json,
    parse_json_strict,
    DecisionEvent,
    _opaque_id,
)


_CODE_PREFIX = re.compile(r"([A-Z][A-Z0-9_]+):")


class ReviewStoreError(ValueError):
    """A safe, actionable refusal at the review storage boundary."""

    def __init__(self, message: str, code: str | None = None, *, detail: dict | None = None):
        super().__init__(message)
        # Optional JSON-safe payload for a refusal that can say more than one line
        # (spec 042: REVIEW_STALE_CUSTODY names files, items and NPCs). Built only by
        # review/custody.py; ``None`` for every other refusal.
        self.detail = detail
        # Most refusals spell their code as the message prefix
        # ("REVIEW_INVALID_BATCH: ...").  Without an explicit code that prefix
        # is the code, so callers and HTTP adapters see the real refusal class.
        if code is None:
            prefix = _CODE_PREFIX.match(message)
            code = prefix.group(1) if prefix else "REVIEW_INVALID"
        self.code = code


@dataclass(frozen=True)
class CampaignReviewIdentity:
    version: int
    campaign_id: uuid.UUID
    canonical_root: str

    def bytes(self) -> bytes:
        return canonical_bytes(
            {"version": self.version, "campaign_id": self.campaign_id, "canonical_root": self.canonical_root}
        )


def review_root(campaign_dir: Path) -> Path:
    return Path(campaign_dir).resolve() / "docs" / "reviews"


def _occurrence_context(text: str, excerpt: str) -> str | None:
    """Bind an exact occurrence to its heading ancestry and containing paragraph."""
    if not excerpt or text.count(excerpt) != 1:
        return None
    start = text.index(excerpt)
    before = text[:start]
    headings: dict[int, str] = {}
    for line in before.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            headings = {depth: value for depth, value in headings.items() if depth < level}
            headings[level] = stripped.strip()
    paragraph_start = before.rfind("\n\n") + 2
    after_end = start + len(excerpt)
    paragraph_stop = text.find("\n\n", after_end)
    if paragraph_stop < 0:
        paragraph_stop = len(text)
    paragraph = text[paragraph_start:paragraph_stop].strip()
    return sha256_bytes(canonical_bytes({
        "heading_ancestry": [headings[level] for level in sorted(headings)],
        "paragraph": paragraph,
        "excerpt": excerpt,
    }))


def _item_contexts(root: Path, items: Iterable[ReviewItem]) -> dict:
    contexts: dict[str, dict[str, str]] = {}
    for item in items:
        per_source: dict[str, str] = {}
        for binding in item.input_bindings:
            try:
                text = _reject_symlinks(root, root / binding.path).read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            excerpts = [
                evidence.exact_excerpt for evidence in item.evidence
                if evidence.source_id == binding.source_id and evidence.exact_excerpt
            ]
            if item.locator.source_path == binding.path and item.claim_text:
                excerpts.append(item.claim_text)
            digests = [_occurrence_context(text, excerpt) for excerpt in excerpts]
            if digests and all(digests):
                if item.locator.source_path == binding.path:
                    cited_scenes = {
                        scene for diagnostic in item.diagnostics
                        if diagnostic.legacy_code in npc_verify.CLAIM_CODES
                        for scene in diagnostic.details.get("cited_scenes", ())
                    }
                    if cited_scenes:
                        start, lines = npc_check.parse_sections(text).get(schema.MAP_SECTIONS[0], (0, []))
                        history = [
                            bullet.text for bullet in npc_check.bullets(lines, start)
                            if any(noise.scene_name(target) in cited_scenes
                                   for _, target in npc_check.citation_parts(bullet.text))
                        ]
                        digests.append(sha256_bytes(canonical_bytes(history)))
                per_source[binding.source_id] = sha256_bytes(canonical_bytes(digests))
        contexts[item.item_id] = per_source
    return contexts


def _reject_symlinks(root: Path, path: Path) -> Path:
    root = root.resolve()
    candidate = Path(path)
    absolute = candidate if candidate.is_absolute() else root / candidate
    try:
        absolute.relative_to(root)
    except ValueError as exc:
        raise ReviewStoreError(f"REVIEW_PATH: path outside campaign root: {path}") from exc
    cursor = root
    for part in absolute.relative_to(root).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ReviewStoreError(f"REVIEW_PATH: symlink is not allowed: {cursor}")
    return absolute


def _identity_path(root: Path) -> Path:
    return review_root(root) / "campaign.json"


def initialize_campaign(campaign_dir: Path) -> CampaignReviewIdentity:
    """Deliberately initialize review storage; never migrate authority implicitly."""
    root = Path(campaign_dir).resolve()
    path = _identity_path(root)
    migrate = f"summary_native review migrate --campaign-dir {root} --dry-run --json"
    # Refuse before locking: the lock would create docs/authority on a campaign
    # that has no authority to review against.
    if not (root / "docs" / "authority.yaml").is_file():
        raise ReviewStoreError("REVIEW_AUTHORITY_REQUIRED: initialize authority before review storage")
    with authority_lock(root, exclusive=True):
        require_no_pending_transaction(root)
        if not (root / "docs" / "authority.yaml").is_file():
            raise ReviewStoreError("REVIEW_AUTHORITY_REQUIRED: initialize authority before review storage")
        try:
            ledger = load_ledger(root)
            validate_ledger_tip(root)
        except AuthorityError as exc:
            raise ReviewStoreError(
                f"REVIEW_AUTHORITY_MIGRATION_REQUIRED: the authority ledger must validate before review init ({exc})",
                "REVIEW_AUTHORITY_MIGRATION_REQUIRED",
            ) from exc
        if ledger.version != 2:
            raise ReviewStoreError(
                f"REVIEW_AUTHORITY_MIGRATION_REQUIRED: run `{migrate}` before review init",
                "REVIEW_AUTHORITY_MIGRATION_REQUIRED",
            )
        if path.exists():
            identity = load_campaign_identity(root)
            return identity
        _reject_symlinks(root, path)
        identity = CampaignReviewIdentity(1, uuid.uuid4(), str(root))
        journal = _prepare_transaction_locked(
            root,
            proposal_id=f"review-init-{identity.campaign_id.hex}",
            proposal_sha256=sha256_bytes(identity.bytes()),
            targets=[TransactionTarget.create(path, identity.bytes())],
        )
        recover_transaction(root, journal["id"], _already_locked=True)
        return identity


def load_campaign_identity(campaign_dir: Path) -> CampaignReviewIdentity:
    root = Path(campaign_dir).resolve()
    path = _reject_symlinks(root, _identity_path(root))
    try:
        raw = parse_json_strict(path.read_bytes())
        if (
            not isinstance(raw, dict)
            or set(raw) != {"version", "campaign_id", "canonical_root"}
            or type(raw["version"]) is not int
            or raw["version"] != 1
        ):
            raise ValueError("unsupported or unknown identity fields")
        identity = CampaignReviewIdentity(1, uuid.UUID(raw["campaign_id"]), raw["canonical_root"])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ReviewStoreError("REVIEW_NOT_INITIALIZED: run review init") from exc
    if identity.canonical_root != str(root):
        # Transferred reviews retain their original campaign identity. The
        # designated NPC publication branch can prove the same identity and
        # baseline when the original checkout is offline.
        from pipelines.summary_native.delta.errors import DeltaRefusal
        from pipelines.summary_native.delta.transfer import npc_review_identity

        try:
            cid = npc_review_identity(root)
            if cid != str(identity.campaign_id):
                raise ValueError("transfer identity mismatch")
        except (DeltaRefusal, OSError, ValueError, KeyError, TypeError) as exc:
            raise ReviewStoreError(
                f"REVIEW_CAMPAIGN_MOVED: deliberate verified rebind is required ({exc})"
            ) from exc
    return identity


def _review_dir(root: Path, review_id: str) -> Path:
    if not review_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in review_id):
        raise ReviewStoreError("REVIEW_ID: invalid opaque review id")
    return _reject_symlinks(root, review_root(root) / review_id)


def create_review(
    campaign_dir: Path,
    manifest: ReviewManifest,
    custody: SourceCustodyGeneration,
    items: Iterable[ReviewItem],
) -> dict:
    root = Path(campaign_dir).resolve()
    identity = load_campaign_identity(root)
    materialized = tuple(items)
    if manifest.campaign_id != identity.campaign_id or custody.campaign_id != identity.campaign_id:
        raise ReviewStoreError("REVIEW_CAMPAIGN_MISMATCH: records belong to another campaign")
    if (
        custody.review_id != manifest.review_id
        or custody.generation != manifest.source_manifest.generation
        or custody.custody_digest != manifest.source_manifest.digest
    ):
        raise ReviewStoreError("REVIEW_CUSTODY_MISMATCH: source generation does not match manifest")
    expected_domain = {
        ReviewKind.NPC_VERIFICATION: "npc_finding",
        ReviewKind.DUPLICATE_IDENTITY: "duplicate_identity",
        ReviewKind.GROUNDING_DOCUMENTS: "grounding_document",
    }[manifest.kind]
    by_id = {item.item_id: item for item in materialized}
    if len(by_id) != len(materialized):
        raise ReviewStoreError("REVIEW_DUPLICATE_ITEM: duplicate item id")
    for ref in manifest.items:
        item = by_id.get(ref.item_id)
        if item is None or item.revision != ref.revision or item.review_digest != ref.review_digest:
            raise ReviewStoreError(f"REVIEW_ITEM_MISMATCH: {ref.item_id}")
        if item.review_id != manifest.review_id or item.domain.value != expected_domain:
            raise ReviewStoreError(f"REVIEW_DOMAIN_MISMATCH: {ref.item_id}")
        if item.campaign_id != identity.campaign_id:
            raise ReviewStoreError(f"REVIEW_CAMPAIGN_MISMATCH: {ref.item_id}")
        custody_sources = {source.source_id: source for source in custody.sources}
        for binding in item.input_bindings:
            source = custody_sources.get(binding.source_id)
            if source is None or source.path != binding.path or source.sha256 != binding.custody_sha256:
                raise ReviewStoreError(f"REVIEW_CUSTODY_MISMATCH: {ref.item_id}/{binding.source_id}")
    if set(by_id) != {ref.item_id for ref in manifest.items}:
        raise ReviewStoreError("REVIEW_ITEM_MISMATCH: unreferenced item supplied")
    directory = _review_dir(root, manifest.review_id)
    targets = [
        TransactionTarget.create(directory / "manifest.json", canonical_bytes(manifest)),
        TransactionTarget.create(directory / "sources" / f"{custody.generation}.json", canonical_bytes(custody)),
        TransactionTarget.create(
            directory / "sources" / f"{custody.generation}-contexts.json",
            canonical_bytes({"version": 1, "generation": custody.generation, "items": _item_contexts(root, materialized)}),
        ),
    ]
    targets.extend(
        TransactionTarget.create(directory / "items" / item.item_id / f"{item.revision}.json", canonical_bytes(item))
        for item in materialized
    )
    proposal = canonical_bytes({"manifest": manifest, "custody": custody, "items": materialized})
    with authority_lock(root, exclusive=True):
        require_no_pending_transaction(root)
        journal = _prepare_transaction_locked(
            root,
            proposal_id=f"review-create-{manifest.review_id}",
            proposal_sha256=sha256_bytes(proposal),
            targets=targets,
        )
        recover_transaction(root, journal["id"], _already_locked=True)
    return {"review_id": manifest.review_id, "item_count": len(materialized), "transaction_id": journal["id"]}


def read_snapshot(campaign_dir: Path, review_id: str, *, _already_locked: bool = False) -> tuple[ReviewManifest, SourceCustodyGeneration, tuple[ReviewItem, ...]]:
    root = Path(campaign_dir).resolve()
    load_campaign_identity(root)
    directory = _review_dir(root, review_id)
    # Reading never creates docs/authority or its .lock (``promote --dry-run``
    # promises zero writes); an uninitialized lock refuses as AUTH_LOCK_MISSING.
    with (contextlib.nullcontext() if _already_locked else authority_lock(root, exclusive=False, create=False)):
        require_no_pending_transaction(root)
        try:
            manifest_path = _reject_symlinks(root, directory / "manifest.json")
            manifest = model_from_json(ReviewManifest, manifest_path.read_bytes())
            if manifest.campaign_id != load_campaign_identity(root).campaign_id or manifest.review_id != review_id:
                raise ReviewStoreError("REVIEW_CAMPAIGN_MISMATCH: manifest identity")
            source_path = _reject_symlinks(root, directory / "sources" / f"{manifest.source_manifest.generation}.json")
            custody = model_from_json(
                SourceCustodyGeneration,
                source_path.read_bytes(),
            )
            custody_history = tuple(
                model_from_json(SourceCustodyGeneration, _reject_symlinks(root, path).read_bytes())
                for path in sorted((directory / "sources").glob("*.json"))
                if path.stem.isdigit()
            )
            items = tuple(
                model_from_json(ReviewItem, _reject_symlinks(root, directory / "items" / ref.item_id / f"{ref.revision}.json").read_bytes())
                for ref in manifest.items
            )
        except (OSError, ValidationError, ValueError) as exc:
            raise ReviewStoreError(f"REVIEW_CORRUPT: cannot read coherent review {review_id}") from exc
    if (
        custody.campaign_id != manifest.campaign_id
        or custody.review_id != manifest.review_id
        or custody.generation != manifest.source_manifest.generation
        or custody.custody_digest != manifest.source_manifest.digest
    ):
        raise ReviewStoreError("REVIEW_CORRUPT: source custody reference mismatch")
    expected_domain = {
        ReviewKind.NPC_VERIFICATION: "npc_finding",
        ReviewKind.DUPLICATE_IDENTITY: "duplicate_identity",
        ReviewKind.GROUNDING_DOCUMENTS: "grounding_document",
    }[manifest.kind]
    for ref, item in zip(manifest.items, items):
        if (
            item.campaign_id != manifest.campaign_id or item.review_id != manifest.review_id
            or item.item_id != ref.item_id or item.revision != ref.revision
            or item.review_digest != ref.review_digest or item.domain.value != expected_domain
        ):
            raise ReviewStoreError(f"REVIEW_CORRUPT: item reference mismatch: {ref.item_id}")
        current_sources = {source.source_id: source for source in custody.sources}
        for binding in item.input_bindings:
            current = current_sources.get(binding.source_id)
            historical_match = any(
                source.source_id == binding.source_id
                and source.path == binding.path
                and source.sha256 == binding.custody_sha256
                for generation in custody_history
                for source in generation.sources
            )
            if current is None or current.path != binding.path or not historical_match:
                raise ReviewStoreError(f"REVIEW_CORRUPT: item custody mismatch: {ref.item_id}/{binding.source_id}")
    return manifest, custody, items


def append_review_items(
    campaign_dir: Path,
    review_id: str,
    *,
    expected_generation: int,
    items: tuple[ReviewItem, ...],
    sources: tuple[dict, ...],
    rule_versions=None,
) -> dict:
    """Append a staged set of immutable items to one review identity."""
    if not items:
        raise ReviewStoreError("REVIEW_INVALID_SELECTION: staged review requires new items")
    root = Path(campaign_dir).resolve()
    with authority_lock(root, exclusive=True):
        require_no_pending_transaction(root)
        manifest, custody, current_items = read_snapshot(root, review_id, _already_locked=True)
        if manifest.generation != expected_generation:
            raise ReviewStoreError("REVIEW_STALE_GENERATION: review generation changed", "REVIEW_STALE_GENERATION")
        current_by_id = {item.item_id: item for item in current_items}
        existing_ids = set(current_by_id)
        replacement_ids = {item.item_id for item in items if item.item_id in existing_ids}
        for item in items:
            prior = current_by_id.get(item.item_id)
            if prior is not None and (item.revision != prior.revision + 1 or item.review_digest == prior.review_digest):
                raise ReviewStoreError("REVIEW_ITEM_MISMATCH: staged revision is not the next changed revision")
        if any(item.campaign_id != manifest.campaign_id or item.review_id != review_id for item in items):
            raise ReviewStoreError("REVIEW_CAMPAIGN_MISMATCH: staged item identity")
        source_by_id = {source.source_id: source.model_dump(mode="json") for source in custody.sources}
        for source in sources:
            prior = source_by_id.get(source["source_id"])
            if prior is not None and (prior["path"], prior["sha256"]) != (source["path"], source["sha256"]):
                raise ReviewStoreError("REVIEW_CUSTODY_MISMATCH: staged source identity changed")
            source_by_id[source["source_id"]] = source
        for item in items:
            for binding in item.input_bindings:
                source = source_by_id.get(binding.source_id)
                if source is None or source["path"] != binding.path or source["sha256"] != binding.custody_sha256:
                    raise ReviewStoreError(f"REVIEW_CUSTODY_MISMATCH: {item.item_id}/{binding.source_id}")
        generation = manifest.generation + 1
        now = datetime.now(timezone.utc)
        new_custody = SourceCustodyGeneration(
            campaign_id=manifest.campaign_id, review_id=review_id, generation=generation,
            previous_generation=manifest.generation, recorded_at=now,
            sources=tuple(sorted(source_by_id.values(), key=lambda source: source["source_id"])),
        )
        replacement_by_id = {item.item_id: item for item in items}
        all_items = tuple(replacement_by_id.get(item.item_id, item) for item in current_items) + tuple(
            item for item in items if item.item_id not in existing_ids
        )
        if rule_versions is None:
            rules = manifest.rule_versions
        else:
            rule_by_id = {rule.rule_id: rule.model_dump(mode="json") for rule in manifest.rule_versions}
            for rule in rule_versions:
                payload = rule.model_dump(mode="json") if hasattr(rule, "model_dump") else dict(rule)
                rule_by_id[payload["rule_id"]] = payload
            rules = tuple(rule_by_id[key] for key in sorted(rule_by_id))
        references = tuple({
            "campaign_id": item.campaign_id, "review_id": review_id, "item_id": item.item_id,
            "revision": item.revision, "review_digest": item.review_digest,
        } for item in all_items)
        new_manifest = ReviewManifest.model_validate({
            **manifest.model_dump(mode="json"), "generation": generation, "items": references,
            "selection": [*manifest.model_dump(mode="json")["selection"],
                          *({"kind": "document", "id": item.item_id} for item in items if item.item_id not in existing_ids)],
            "source_manifest": {"campaign_id": manifest.campaign_id, "review_id": review_id,
                                "generation": generation, "digest": new_custody.custody_digest},
            "rule_versions": rules,
        })
        event_id = f"stage-{uuid.uuid4().hex}"
        event = {
            "version": 1, "kind": "stage", "event_id": event_id,
            "campaign_id": str(manifest.campaign_id), "review_id": review_id,
            "from_generation": manifest.generation, "to_generation": generation,
            "recorded_at": now.isoformat().replace("+00:00", "Z"),
            "preserved_item_ids": sorted(existing_ids - replacement_ids),
            "stale_item_ids": sorted(replacement_ids),
            "added_item_ids": [item.item_id for item in items if item.item_id not in existing_ids],
        }
        directory = _review_dir(root, review_id)
        targets = [
            TransactionTarget.replace(directory / "manifest.json", (directory / "manifest.json").read_bytes(), canonical_bytes(new_manifest)),
            TransactionTarget.create(directory / "sources" / f"{generation}.json", canonical_bytes(new_custody)),
            TransactionTarget.create(directory / "sources" / f"{generation}-contexts.json", canonical_bytes({"version": 1, "generation": generation, "items": _item_contexts(root, all_items)})),
            TransactionTarget.create(directory / "events" / f"{event_id}.json", canonical_bytes(event)),
            *(TransactionTarget.create(directory / "items" / item.item_id / f"{item.revision}.json", canonical_bytes(item)) for item in items),
        ]
        digest = sha256_bytes(canonical_bytes(event))
        journal = _prepare_transaction_locked(root, proposal_id=event_id, proposal_sha256=digest, targets=targets)
        recover_transaction(root, journal["id"], _already_locked=True)
    return {"review_id": review_id, "generation": generation, "item_count": len(all_items), "added_item_ids": [item.item_id for item in items]}


def _events(root: Path, review_id: str) -> list[dict]:
    directory = _review_dir(root, review_id) / "events"
    result = []
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else ():
        _reject_symlinks(root, path)
        value = parse_json_strict(path.read_bytes())
        if not isinstance(value, dict):
            raise ReviewStoreError("REVIEW_CORRUPT: event is not an object")
        result.append(value)
    return sorted(result, key=lambda event: (event.get("recorded_at", ""), event.get("event_id", "")))


def history(
    campaign_dir: Path, review_id: str, *, item_id: str | None = None,
    _already_locked: bool = False,
) -> list[dict]:
    root = Path(campaign_dir).resolve()
    lock = contextlib.nullcontext() if _already_locked else authority_lock(root, exclusive=False, create=False)
    with lock:
        require_no_pending_transaction(root)
        events = _events(root, review_id)
    return [event for event in events if item_id is None or event.get("item_id") == item_id]


def read_review_state(campaign_dir: Path, review_id: str, *, _already_locked: bool = False, with_custody: bool = False):
    """Read manifest, items, history and semantic staleness under one lock.

    ``with_custody=True`` appends the source-custody generation from the SAME read, so a caller that
    needs it (``cards decide``) never takes a second snapshot (spec 043 T046).
    """
    root=Path(campaign_dir).resolve()
    lock = contextlib.nullcontext() if _already_locked else authority_lock(root, exclusive=False, create=False)
    with lock:
        require_no_pending_transaction(root); manifest,custody_generation,items=read_snapshot(root,review_id,_already_locked=True); events=_events(root,review_id)
    stale:set[str]=set()
    for event in events:
        if event.get("kind") in {"rebind", "stage"}:
            stale.update(event.get("stale_item_ids",[])); stale.difference_update(event.get("preserved_item_ids",[]))
        # DecisionEvent predates the explicit ``kind`` discriminator used by
        # stage/rebind/withdrawal records. A current exact decision clears the
        # item's semantic-stale marker immediately.
        elif event.get("item_id") and event.get("decision_revision") is not None and event.get("kind") != "withdrawal":
            stale.discard(event["item_id"])
    if with_custody:
        return manifest,items,events,stale,custody_generation
    return manifest,items,events,stale


_FINDING_PAIRS = frozenset({("approve", "accept_no_change"), ("reject", "reject_action"), ("discuss", "defer")})
_SIGNOFF_PAIRS = frozenset({("approve", "document_signoff"), ("reject", "reject_action"), ("discuss", "defer")})

#: The review-card finding actions: each takes exactly the finding pairs (spec 043 R4).
FINDING_ACTIONS: tuple[str, ...] = (
    "review_claim_against_evidence", "review_presentation", "review_classified_noise",
    "rerun_selected_check", "repair_or_recheck_pointer", "review_supersession",
    "review_audience_and_knowledge", "acknowledge_claim_coverage",
)

#: THE action table: proposed action -> the (verdict, disposition) pairs it may record.  Every action
#: the code produces declares its decisions (#655); an action with no row is refused, so a new action
#: must be added here, not waived.  ``_validate_action_decision`` and the review-card contract
#: (``review/cards.py``) both read this one table (spec 043 T046).
ACTION_DECISIONS: dict[str, frozenset[tuple[str, str]]] = {
    # An NPC draft sign-off records the same exact-bytes approval as a document sign-off
    # (review/cli.py npc sign); npc_publish requires that disposition.
    "signoff_document": _SIGNOFF_PAIRS,
    "signoff_npc_draft": _SIGNOFF_PAIRS,
    # Spec 050: the GM's signature on the exact rename/retire plan (never on the draft alone).
    "signoff_npc_rename": _SIGNOFF_PAIRS,
    "signoff_npc_retire": _SIGNOFF_PAIRS,
    "confirm_claim_mapping": _FINDING_PAIRS,
    "resolve_claim_finding": frozenset({("reject", "reject_action"), ("discuss", "defer")}),
    "dismiss_claim_finding": _FINDING_PAIRS,
    "accept_claim_uncertainty": _FINDING_PAIRS,
    "prepare_claim_source_correction": frozenset({
        ("approve", "source_correction"), ("reject", "reject_action"), ("discuss", "defer")}),
    "adjudicate_identity": frozenset({
        ("approve", "merge"), ("approve", "distinct"), ("reject", "reject_action"), ("discuss", "defer")}),
    **{finding_action: _FINDING_PAIRS for finding_action in FINDING_ACTIONS},
}


def _validate_action_decision(item: ReviewItem, *, verdict: str, disposition: str) -> None:
    """Enforce item-specific meaning at every decision ingestion boundary."""
    action = item.proposed_action.action
    if disposition == "document_signoff" and action not in {
        "signoff_document", "signoff_npc_draft", "signoff_npc_rename", "signoff_npc_retire",
    }:
        raise ReviewStoreError(
            "REVIEW_ACTION_MISMATCH: only a document sign-off item accepts document_signoff",
            "REVIEW_ACTION_MISMATCH",
        )
    allowed = ACTION_DECISIONS.get(action)
    if allowed is None:
        raise ReviewStoreError(
            f"REVIEW_ACTION_MISMATCH: no decisions are declared for action {action}",
            "REVIEW_ACTION_MISMATCH",
        )
    if (verdict, disposition) not in allowed:
        raise ReviewStoreError(
            "REVIEW_ACTION_MISMATCH: review action and disposition are incompatible",
            "REVIEW_ACTION_MISMATCH",
        )
    if action in {"dismiss_claim_finding", "accept_claim_uncertainty"} and not {
        "evidence_digest", "rationale_digest"
    }.issubset(item.proposed_action.details):
        raise ReviewStoreError(
            "REVIEW_ACTION_MISMATCH: prepared claim disposition lacks bound evidence/rationale",
            "REVIEW_ACTION_MISMATCH",
        )
    if (item.proposed_action.details.get("basis") in {"mechanical", "gm_confirmed"}
            and (verdict, disposition) == ("approve", "accept_no_change")):
        raise ReviewStoreError(
            "REVIEW_ACTION_MISMATCH: mechanical and GM-confirmed blockers cannot be waived",
            "REVIEW_ACTION_MISMATCH",
        )


def _refuse_stale_custody(root: Path, manifest, custody, items, item_ids, *, operation: str) -> None:
    """Raise ``REVIEW_STALE_CUSTODY`` (with its structured detail) when any named item is stale."""
    report = review_custody.stale_report(
        manifest.kind, custody, items, item_ids, review_custody.disk_probe(root))
    if report.stale:
        raise ReviewStoreError(
            review_custody.refusal_message(report, operation), "REVIEW_STALE_CUSTODY",
            detail=review_custody.refusal_detail(
                report, review_id=manifest.review_id, generation=manifest.generation,
                operation=operation, items=items),
        )


def _decision_request(root: Path, review_id: str, request: dict, generation: int) -> tuple[Path, str]:
    required = {"version", "request_id", "review_generation", "reviewer", "decisions"}
    if set(request) != required or request.get("version") != 1 or not isinstance(request.get("decisions"), list) or not request["decisions"]:
        raise ReviewStoreError("REVIEW_INVALID_BATCH: malformed decision batch")
    request_id = request.get("request_id")
    if not isinstance(request_id, str) or not request_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in request_id):
        raise ReviewStoreError("REVIEW_INVALID_BATCH: invalid request id")
    if request["review_generation"] != generation:
        raise ReviewStoreError("REVIEW_STALE_GENERATION: review generation changed", "REVIEW_STALE_GENERATION")
    request_digest = sha256_bytes(canonical_bytes(request))
    receipt_path = _review_dir(root, review_id) / "requests" / f"{request['request_id']}.json"
    return receipt_path, request_digest


def _receipt_result(receipt_path: Path, request_digest: str) -> dict:
    receipt = parse_json_strict(receipt_path.read_bytes())
    if receipt.get("request_sha256") != request_digest:
        raise ReviewStoreError("REVIEW_REQUEST_ID_CONFLICT: request id was reused", "REVIEW_REQUEST_ID_CONFLICT")
    return receipt["result"]


def _decision_authority_targets(
    root: Path, manifest: ReviewManifest, item_by_id: dict[str, ReviewItem],
    existing_by_id: dict[str, dict], new_events: list[DecisionEvent], *, reviewer: str, now: datetime,
) -> list[TransactionTarget]:
    review_id = manifest.review_id
    ledger = load_ledger(root)
    validate_ledger_tip(root)
    additions = []
    superseded_authority_ids: set[str] = set()
    for event in new_events:
        prior_authority_id = None
        if event.supersedes_event:
            prior = existing_by_id.get(event.supersedes_event)
            if prior is not None:
                prior_authority_id = prior.get("authority_record_id")
                if prior_authority_id:
                    superseded_authority_ids.add(prior_authority_id)
        if event.authority_record_id is None:
            continue
        item = item_by_id[event.item_id]
        proposal_ref = None
        if event.proposal_id is not None:
            proposal_path = _reject_symlinks(root, _review_dir(root, review_id) / "proposals" / f"{event.proposal_id}.json")
            if not proposal_path.is_file():
                raise ReviewStoreError("REVIEW_INVALID_PROPOSAL: approved proposal is missing", "REVIEW_INVALID_PROPOSAL")
            proposal_payload = parse_json_strict(proposal_path.read_bytes())
            if proposal_payload.get("proposal_digest") != event.proposal_digest:
                raise ReviewStoreError("REVIEW_INVALID_PROPOSAL: approved proposal digest differs", "REVIEW_INVALID_PROPOSAL")
            proposal_ref = ReviewArtifactRef(kind=proposal_payload.get("kind"), id=event.proposal_id, digest=event.proposal_digest)
        additions.append(ReviewDecisionRecord(
            id=event.authority_record_id, revision=1, kind="review_decision", status="accepted", classification="RULED",
            subject={"kind":"entity" if item.subject_ref.kind == "entity" else "topic", "id":str(item.subject_ref.subject_id)}, effective={"horizon":"open"},
            audience={"grants":["gm"]}, projections=["planning"], recorded_at=event.recorded_at,
            recorded_by=event.reviewer, campaign_id=manifest.campaign_id, review_id=review_id,
            supersedes=prior_authority_id,
            item_id=item.item_id, item_revision=item.revision, event_id=event.event_id,
            decision_revision=event.decision_revision, event_digest=sha256_bytes(canonical_bytes(event)),
            review_digest=item.review_digest, domain=item.domain.value, disposition=event.disposition.value,
            proposal=proposal_ref,
        ))
    retained_records = [
        record.model_copy(update={"revision": record.revision + 1, "status": "superseded"})
        if isinstance(record, ReviewDecisionRecord) and record.id in superseded_authority_ids
        else record
        for record in ledger.records
    ]
    after_ledger = AuthorityLedger(version=ledger.version, campaign=ledger.campaign, revision=ledger.revision + 1, records=[*retained_records, *additions], conflicts=ledger.conflicts)
    before_ledger = ledger_path(root).read_bytes()
    after_bytes = ledger_bytes(after_ledger)
    audit_id = f"event-review-{uuid.uuid4().hex}"
    audit = {
        "id": audit_id, "reason": "review-decision", "actor": reviewer,
        "recorded_at": now.isoformat().replace("+00:00", "Z"),
        "before_sha256": sha256_bytes(before_ledger), "after_sha256": sha256_bytes(after_bytes),
    }
    return [
        TransactionTarget.replace(ledger_path(root), before_ledger, after_bytes),
        TransactionTarget.create(authority_dir(root) / "events" / f"{audit_id}.json", _json_bytes(audit)),
        TransactionTarget.replace(
            ledger_tip_path(root), ledger_tip_path(root).read_bytes(), _tip_bytes(audit_id, after_bytes),
        ),
    ]


def _prepare_decision_groups_locked(
    root: Path, snapshot: tuple[ReviewManifest, SourceCustodyGeneration, tuple[ReviewItem, ...], list[dict]],
    requests: list[tuple[dict, Path, str]],
) -> tuple[list[dict], list[TransactionTarget]]:
    """Validate and build all targets in memory from the locked review state."""
    manifest, custody, items, existing = snapshot
    review_id = manifest.review_id
    directory = _review_dir(root, review_id)
    item_by_id = {item.item_id: item for item in items}
    submitted = [
        d["item_id"] for request, _, _ in requests for d in request["decisions"]
        if isinstance(d, dict) and isinstance(d.get("item_id"), str) and d["item_id"] in item_by_id
    ]
    _refuse_stale_custody(root, manifest, custody, items, submitted, operation="decide")
    active = {}
    prior_events = {}
    existing_by_id = {}
    for event in existing:
        existing_by_id[event["event_id"]] = event
        if "decision_revision" in event:
            active[event["item_id"]] = event["decision_revision"]
        if event.get("item_id") and event.get("kind") != "withdrawal":
            prior_events[event["item_id"]] = event["event_id"]

    now = datetime.now(timezone.utc)
    all_events: list[DecisionEvent] = []
    receipts = []
    receipt_targets = []
    seen_items: set[str] = set()
    receipt_paths: set[Path] = set()
    reviewer = requests[0][0]["reviewer"]
    for request, receipt_path, request_digest in requests:
        if receipt_path in receipt_paths:
            raise ReviewStoreError("REVIEW_INVALID_BATCH: duplicate request id")
        receipt_paths.add(receipt_path)
        if request["reviewer"] != reviewer:
            raise ReviewStoreError("REVIEW_INVALID_BATCH: decision groups must have the same reviewer")
        events: list[DecisionEvent] = []
        for index, supplied in enumerate(request["decisions"]):
            item_id = supplied.get("item_id") if isinstance(supplied, dict) else None
            if not isinstance(item_id, str) or item_id in seen_items:
                raise ReviewStoreError("REVIEW_INVALID_BATCH: duplicate or malformed decision")
            seen_items.add(item_id)
            item = item_by_id.get(item_id)
            if item is None or supplied.get("item_revision") != item.revision or supplied.get("review_digest") != item.review_digest:
                raise ReviewStoreError("REVIEW_STALE_DECISION: item revision changed", "REVIEW_STALE_DECISION")
            expected = supplied.get("expected_decision_revision")
            if expected != active.get(item.item_id, 0):
                raise ReviewStoreError("REVIEW_STALE_DECISION: decision revision changed", "REVIEW_STALE_DECISION")
            namespace = f"{manifest.campaign_id}:{review_id}:{request['request_id']}"
            event_id = f"decision-{sha256_bytes(namespace.encode())[:16]}-{index:04d}"
            approved = supplied.get("verdict") == "approve"
            disposition = supplied.get("disposition")
            verdict = supplied.get("verdict")
            _validate_action_decision(item, verdict=verdict, disposition=disposition)
            authority_id = f"review-decision-{sha256_bytes(event_id.encode())[:16]}" if approved else None
            event = DecisionEvent(
                event_id=event_id, request_id=request["request_id"], campaign_id=manifest.campaign_id,
                review_id=review_id, item_id=item.item_id, item_revision=item.revision,
                review_digest=item.review_digest, expected_decision_revision=expected,
                decision_revision=expected + 1, verdict=supplied.get("verdict"), disposition=supplied.get("disposition"),
                note=supplied.get("note", ""), reviewer=request["reviewer"], recorded_at=now,
                supersedes_event=prior_events.get(item_id),
                authority_record_id=authority_id, proposal_id=supplied.get("proposal_id"), proposal_digest=supplied.get("proposal_digest"),
            )
            events.append(event)
        result = {
            "request_id": request["request_id"],
            "events": [
                {"event_id": event.event_id, "item_id": event.item_id,
                 "decision_revision": event.decision_revision}
                for event in events
            ],
        }
        receipts.append(result)
        receipt_targets.append(TransactionTarget.create(
            receipt_path, canonical_bytes({"request_sha256": request_digest, "result": result}),
        ))
        all_events.extend(events)

    targets = [
        TransactionTarget.create(directory / "events" / f"{event.event_id}.json", canonical_bytes(event))
        for event in all_events
    ]
    targets.extend(_decision_authority_targets(
        root, manifest, item_by_id, existing_by_id, all_events, reviewer=reviewer, now=now,
    ))
    targets.extend(receipt_targets)
    return receipts, targets


def save_decisions(
    campaign_dir: Path,
    review_id: str,
    request: dict,
    *,
    grant_check: Callable[[], None] | None = None,
) -> dict:
    """Atomically append a batch and its accepted audit authority records."""
    root = Path(campaign_dir).resolve()
    manifest, custody, items = read_snapshot(root, review_id)
    receipt_path, request_digest = _decision_request(root, review_id, request, manifest.generation)
    with authority_lock(root, exclusive=True):
        require_no_pending_transaction(root)
        if grant_check is not None:
            # Remote authorization is checked at the mutation boundary while
            # revocation uses this same lock. A grant revoked before lock
            # acquisition can therefore never authorize a decision commit.
            grant_check()
        manifest_path = _review_dir(root, review_id) / "manifest.json"
        if manifest_path.read_bytes() != canonical_bytes(manifest):
            raise ReviewStoreError("REVIEW_STALE_GENERATION: manifest changed before save", "REVIEW_STALE_GENERATION")
        if receipt_path.exists():
            return _receipt_result(receipt_path, request_digest)
        receipts, targets = _prepare_decision_groups_locked(
            root, (manifest, custody, items, _events(root, review_id)),
            [(request, receipt_path, request_digest)],
        )
        journal = _prepare_transaction_locked(
            root, proposal_id=f"review-request-{request['request_id']}",
            proposal_sha256=request_digest, targets=targets,
        )
        recover_transaction(root, journal["id"], _already_locked=True)
        return receipts[0]


def save_decision_groups_locked(
    root: Path,
    review_id: str,
    requests: list[dict],
    *,
    snapshot: tuple[ReviewManifest, SourceCustodyGeneration, tuple[ReviewItem, ...], list[dict]],
    plan_digest: str,
) -> list[dict]:
    """Commit one confirmed card plan under its caller's exclusive lock."""
    if not requests:
        return []
    manifest = snapshot[0]
    groups = []
    for request in requests:
        path, digest = _decision_request(root, review_id, request, manifest.generation)
        _reject_symlinks(root, path)
        if path.exists():
            _receipt_result(path, digest)
            raise ReviewStoreError("REVIEW_STALE_DECISION: request is already recorded")
        groups.append((request, path, digest))
    receipts, targets = _prepare_decision_groups_locked(root, snapshot, groups)
    journal = None
    try:
        journal = _prepare_transaction_locked(
            root, proposal_id=f"review-cards-{plan_digest}", proposal_sha256=plan_digest, targets=targets,
        )
        recover_transaction(root, journal["id"], _already_locked=True)
    except (Exception, KeyboardInterrupt) as exc:
        if isinstance(exc, AuthorityError) and exc.code == "AUTH_RECOVERY" and exc.detail:
            raise
        # A journal may already be on disk if preparation failed during its final fsync.
        try:
            recovery = pending_transaction(root) if journal is None else _load_journal(root, journal["id"])
        except (AuthorityError, OSError):
            recovery = journal
        if recovery is None:
            raise
        raise transaction_recovery_error(root, recovery, cause=exc) from exc
    return receipts


def retract_decision(campaign_dir: Path, review_id: str, *, event_id: str, expected_revision: int, reason: str, reviewer: str) -> dict:
    root = Path(campaign_dir).resolve()
    with authority_lock(root, exclusive=True):
        require_no_pending_transaction(root)
        events = _events(root, review_id)
        original = next((event for event in events if event.get("event_id") == event_id and event.get("kind") != "withdrawal"), None)
        if original is None:
            raise ReviewStoreError("REVIEW_UNKNOWN_EVENT: decision event not found")
        current = max((int(e.get("decision_revision", 0)) for e in events if e.get("item_id") == original["item_id"]), default=0)
        if current != expected_revision:
            raise ReviewStoreError("REVIEW_STALE_DECISION: decision revision changed", "REVIEW_STALE_DECISION")
        if int(original.get("decision_revision", 0)) != expected_revision:
            raise ReviewStoreError("REVIEW_STALE_DECISION: only the current decision may be withdrawn", "REVIEW_STALE_DECISION")
        if not reason.strip():
            raise ReviewStoreError("REVIEW_INVALID: retraction reason is required")
        if not reviewer.strip():
            raise ReviewStoreError("REVIEW_INVALID: the withdrawing reviewer is required")
        withdrawal_id = f"withdrawal-{sha256_bytes(f'{event_id}:{expected_revision}'.encode())[:20]}"
        withdrawal = {
            "version": 1, "kind": "withdrawal", "event_id": withdrawal_id,
            "campaign_id": original["campaign_id"], "review_id": review_id,
            "item_id": original["item_id"], "item_revision": original["item_revision"],
            "review_digest": original["review_digest"], "decision_revision": expected_revision + 1,
            "supersedes_event": event_id, "withdrawal_reason": reason,
            "reviewer": reviewer, "withdrawn_decision_reviewer": original["reviewer"], "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        ledger = load_ledger(root)
        validate_ledger_tip(root)
        records = []
        found = False
        for record in ledger.records:
            if isinstance(record, ReviewDecisionRecord) and record.event_id == event_id:
                records.append(record.model_copy(update={"revision": record.revision + 1, "status": "withdrawn"}))
                found = True
            else:
                records.append(record)
        after = AuthorityLedger(version=ledger.version, campaign=ledger.campaign, revision=ledger.revision + (1 if found else 0), records=records, conflicts=ledger.conflicts)
        before_bytes = ledger_path(root).read_bytes(); after_bytes = ledger_bytes(after)
        audit_id = f"event-review-withdraw-{uuid.uuid4().hex}"
        audit = {"id":audit_id,"reason":"review-withdrawal","actor":reviewer,"recorded_at":withdrawal["recorded_at"],"before_sha256":sha256_bytes(before_bytes),"after_sha256":sha256_bytes(after_bytes)}
        targets = [TransactionTarget.create(_review_dir(root, review_id)/"events"/f"{withdrawal_id}.json", canonical_bytes(withdrawal))]
        if found:
            targets += [
                TransactionTarget.replace(ledger_path(root), before_bytes, after_bytes),
                TransactionTarget.create(authority_dir(root)/"events"/f"{audit_id}.json", _json_bytes(audit)),
                TransactionTarget.replace(ledger_tip_path(root), ledger_tip_path(root).read_bytes(), _tip_bytes(audit_id, after_bytes)),
            ]
        digest = sha256_bytes(canonical_bytes(withdrawal))
        journal = _prepare_transaction_locked(root, proposal_id=withdrawal_id, proposal_sha256=digest, targets=targets)
        recover_transaction(root, journal["id"], _already_locked=True)
        return {"event_id": withdrawal_id, "decision_revision": expected_revision + 1, "inverse_applied": False}


def list_reviews(campaign_dir: Path) -> list[dict]:
    root = Path(campaign_dir).resolve(); load_campaign_identity(root)
    result = []
    with authority_lock(root, exclusive=False):
        require_no_pending_transaction(root)
        base = review_root(root)
        for path in sorted(base.iterdir() if base.is_dir() else ()):
            if not path.is_dir() or path.is_symlink():
                continue
            manifest_path = _reject_symlinks(root, path / "manifest.json")
            if manifest_path.is_file():
                manifest = model_from_json(ReviewManifest, manifest_path.read_bytes())
                result.append({"review_id":manifest.review_id,"kind":manifest.kind.value,"generation":manifest.generation,"item_count":len(manifest.items)})
    return result


def show_review(campaign_dir: Path, review_id: str, *, item_id: str | None = None) -> dict:
    root=Path(campaign_dir).resolve()
    with authority_lock(root,exclusive=False):
        require_no_pending_transaction(root)
        manifest,custody,items=read_snapshot(root,review_id,_already_locked=True)
        selected=[item for item in items if item_id is None or item.item_id==item_id]
        if item_id is not None and not selected: raise ReviewStoreError("REVIEW_UNKNOWN_ITEM: item not found")
        events=[event for event in _events(root,review_id) if item_id is None or event.get("item_id")==item_id]
    return {"manifest":manifest.model_dump(mode="json"),"source_custody":custody.model_dump(mode="json"),"items":[item.model_dump(mode="json") for item in selected],"events":events}


def review_status(campaign_dir: Path, review_id: str) -> dict:
    root = Path(campaign_dir).resolve()
    # One shared lock covers items, manifest AND custody, so they describe the same generation.
    with authority_lock(root, exclusive=False, create=False):
        manifest,items,events,stale_ids=read_review_state(root,review_id,_already_locked=True)
        _m, source_custody, _i = read_snapshot(root, review_id, _already_locked=True)
        # Spec 042: which items rest on a file that has changed since the review was built, from the
        # current bytes. Read-only; a path that cannot be read safely is reported ``unreadable``.
        report = review_custody.stale_report(manifest.kind, source_custody, items, None,
                                             review_custody.disk_probe(root, lenient=True))
    index = index_events(events)
    counts = {"pending":0,"approved":0,"rejected":0,"discussed":0,"withdrawn":0,"stale":0,"stale_at_last_refresh":0}
    for item in items:
        event = index.latest.get(item.item_id)
        if item.item_id in stale_ids:
            counts["stale_at_last_refresh"] += 1
        elif event and event.get("kind") == "withdrawal":
            counts["withdrawn"] += 1
        elif current_decision(event, item, stale_ids):
            key = {"approve": "approved", "reject": "rejected", "discuss": "discussed"}[event["verdict"]]
            counts[key] += 1
            if key == "approved":
                continue
        counts["pending"] += 1
    status = {"review_id":review_id,"generation":manifest.generation,"item_count":len(items),"counts":counts}
    status.update(review_custody.stale_by_npc(report, items))
    # One trustworthy figure (#647): ``stale`` is the live count, exactly the items ``stale_by_npc`` lists.
    # The rebind-event figure a past ``review refresh`` recorded is kept as ``stale_at_last_refresh``.
    counts["stale"] = sum(g["stale_item_count"] for g in status["stale_by_npc"])
    return status


def refresh_review(campaign_dir: Path, review_id: str, *, expected_generation: int, current_rule_versions=None) -> dict:
    root=Path(campaign_dir).resolve()
    with authority_lock(root,exclusive=True):
        require_no_pending_transaction(root)
        manifest,custody,items=read_snapshot(root,review_id,_already_locked=True)
        if manifest.generation!=expected_generation: raise ReviewStoreError("REVIEW_STALE_GENERATION: review generation changed","REVIEW_STALE_GENERATION")
        rules=tuple(current_rule_versions) if current_rule_versions is not None else manifest.rule_versions
        rules_changed=canonical_bytes(rules)!=canonical_bytes(manifest.rule_versions)
        new_sources=[]
        for source in custody.sources:
            path=_reject_symlinks(root,root/source.path)
            if not path.is_file(): raise ReviewStoreError(f"REVIEW_STALE_SOURCE: missing {source.path}","REVIEW_STALE_SOURCE")
            data=path.read_bytes();new_sources.append({"source_id":source.source_id,"path":source.path,"sha256":sha256_bytes(data),"size":len(data)})
        source_by_id={source["source_id"]:source for source in new_sources};preserved=[];stale=[]
        prior_stale: set[str] = set()
        for prior_event in _events(root, review_id):
            if prior_event.get("kind") == "rebind":
                prior_stale.update(prior_event.get("stale_item_ids", []))
                prior_stale.difference_update(prior_event.get("preserved_item_ids", []))
        context_path = _review_dir(root, review_id) / "sources" / f"{manifest.source_manifest.generation}-contexts.json"
        old_contexts = parse_json_strict(_reject_symlinks(root, context_path).read_bytes()).get("items", {}) if context_path.exists() else {}
        new_contexts = _item_contexts(root, items)
        # An NPC item also rests on files it does not bind (its evidence, the summaries that evidence
        # names). The occurrence-context rule below may only rescue a change in a file the item
        # ITSELF binds; a change in any other real dependency (draft / evidence / summary), per the one
        # custody seam, is stale. Files the seam includes only as a conservative guess -- an ``other``
        # -role source, a non-NPC item's "unbound sources" -- stay preserved: a refresh is exactly
        # what brings the decide gate current for those.
        disk_report=review_custody.stale_report(manifest.kind,custody,items,None,review_custody.disk_probe(root))
        bound_paths={item.item_id:{b.path for b in item.input_bindings} for item in items}
        unbound_changed={item_id for item_id,files in disk_report.stale.items()
                         if disk_report.dependency_sets[item_id].summary_basis!="unbound_sources"
                         and any(c.path not in bound_paths.get(item_id,set()) and c.role is not review_custody.SourceRole.other
                                 for c in files)}
        for item in items:
            unchanged=not rules_changed and item.item_id not in prior_stale and item.item_id not in unbound_changed
            for binding in item.input_bindings:
                source=source_by_id.get(binding.source_id)
                if source is None: unchanged=False;break
                if source["sha256"]!=binding.custody_sha256:
                    old = old_contexts.get(item.item_id, {}).get(binding.source_id)
                    new = new_contexts.get(item.item_id, {}).get(binding.source_id)
                    if not old or old != new: unchanged=False;break
            (preserved if unchanged else stale).append(item.item_id)
        revised_items: dict[str, ReviewItem] = {}
        for item in items:
            if item.item_id not in stale:
                continue
            raw=item.model_dump(mode="json"); raw["revision"]=item.revision+1; raw["rule_versions"]=list(rules)
            for binding in raw["input_bindings"]:
                current=source_by_id.get(binding["source_id"])
                if current: binding["custody_sha256"]=current["sha256"]
            for evidence in raw["evidence"]:
                current=source_by_id.get(evidence["source_id"])
                if current and evidence.get("exact_excerpt"):
                    current_text=(root/current["path"]).read_text(encoding="utf-8")
                    if current_text.count(evidence["exact_excerpt"])!=1:
                        evidence.pop("exact_excerpt",None); evidence.pop("selected_span_sha256",None); evidence["missing_reason"]="Previously reviewed evidence changed during refresh; select current evidence before approval."; evidence["citation_resolved"]=False; evidence["support"]="candidate_issue"
            raw.pop("review_digest",None); revised_items[item.item_id]=ReviewItem.model_validate(raw)
        generation=manifest.generation+1
        new_custody=SourceCustodyGeneration(campaign_id=manifest.campaign_id,review_id=review_id,generation=generation,previous_generation=manifest.generation,recorded_at=datetime.now(timezone.utc),sources=tuple(new_sources))
        references=[{"campaign_id":manifest.campaign_id,"review_id":review_id,"item_id":item.item_id,"revision":revised_items.get(item.item_id,item).revision,"review_digest":revised_items.get(item.item_id,item).review_digest} for item in items]
        new_manifest=ReviewManifest.model_validate({**manifest.model_dump(mode="json"),"generation":generation,"source_manifest":{"campaign_id":manifest.campaign_id,"review_id":review_id,"generation":generation,"digest":new_custody.custody_digest},"rule_versions":rules,"items":references})
        event_id=f"rebind-{uuid.uuid4().hex}";event={"version":1,"kind":"rebind","event_id":event_id,"campaign_id":str(manifest.campaign_id),"review_id":review_id,"from_generation":manifest.generation,"to_generation":generation,"recorded_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),"preserved_item_ids":preserved,"stale_item_ids":stale,"old_custody_digest":custody.custody_digest,"new_custody_digest":new_custody.custody_digest}
        directory=_review_dir(root,review_id);before=(directory/"manifest.json").read_bytes();targets=[TransactionTarget.replace(directory/"manifest.json",before,canonical_bytes(new_manifest)),TransactionTarget.create(directory/"sources"/f"{generation}.json",canonical_bytes(new_custody)),TransactionTarget.create(directory/"sources"/f"{generation}-contexts.json",canonical_bytes({"version":1,"generation":generation,"items":new_contexts})),TransactionTarget.create(directory/"events"/f"{event_id}.json",canonical_bytes(event))]
        targets.extend(TransactionTarget.create(directory/"items"/item.item_id/f"{item.revision}.json",canonical_bytes(item)) for item in revised_items.values())
        digest=sha256_bytes(canonical_bytes(event));journal=_prepare_transaction_locked(root,proposal_id=event_id,proposal_sha256=digest,targets=targets);recover_transaction(root,journal["id"],_already_locked=True)
    return {"generation":generation,"preserved_item_ids":preserved,"stale_item_ids":stale,"rebind_event_id":event_id}


def export_review(campaign_dir: Path, review_id: str, item_ids: list[str]) -> dict:
    root = Path(campaign_dir).resolve()
    if not item_ids or len(item_ids) != len(set(item_ids)):
        raise ReviewStoreError("REVIEW_INVALID_SELECTION: explicit unique items required")
    with authority_lock(root,exclusive=True):
        require_no_pending_transaction(root)
        manifest,custody,items=read_snapshot(root,review_id,_already_locked=True)
        chosen=[item for item in items if item.item_id in set(item_ids)]
        if {item.item_id for item in chosen} != set(item_ids): raise ReviewStoreError("REVIEW_INVALID_SELECTION: unknown item")
        ledger=load_ledger(root)
        bundle={"version":1,"campaign_id":str(manifest.campaign_id),"review_id":review_id,"generation":manifest.generation,"items":[item.model_dump(mode="json") for item in chosen],"events":[event for event in _events(root,review_id) if event.get("item_id") in set(item_ids)],"authority_records":[record.model_dump(mode="json",exclude_none=True) for record in ledger.records if isinstance(record,ReviewDecisionRecord) and record.review_id==review_id and record.item_id in set(item_ids)],"custody_digest":custody.custody_digest}
        digest=sha256_bytes(canonical_bytes(bundle));bundle["bundle_sha256"]=digest
        path=_review_dir(root,review_id)/"exports"/f"export-{digest[:20]}.json"
        if not path.exists():
            journal=_prepare_transaction_locked(root,proposal_id=f"review-export-{digest[:20]}",proposal_sha256=digest,targets=[TransactionTarget.create(path,canonical_bytes(bundle))]);recover_transaction(root,journal["id"],_already_locked=True)
    return {"export_id":path.stem,"path":str(path.relative_to(root)),"bundle_sha256":digest}


_WITHDRAWAL_FIELDS = frozenset({
    "version", "kind", "event_id", "campaign_id", "review_id", "item_id", "item_revision",
    "review_digest", "decision_revision", "supersedes_event", "withdrawal_reason", "reviewer",
    "withdrawn_decision_reviewer", "recorded_at",
})


def _validate_imported_withdrawal(event: dict, *, review_id: str, campaign_id: str) -> None:
    """A withdrawal's ``event_id`` becomes a file name, so it is checked first."""
    required = _WITHDRAWAL_FIELDS - {"withdrawn_decision_reviewer"}
    if not required.issubset(event) or not set(event).issubset(_WITHDRAWAL_FIELDS):
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: malformed withdrawal event")
    for field in ("event_id", "supersedes_event", "item_id"):
        try:
            _opaque_id(str(event[field]))
        except ValueError as exc:
            raise ReviewStoreError(f"REVIEW_INVALID_IMPORT: withdrawal {field} is not an opaque id") from exc
    if event["review_id"] != review_id or event["campaign_id"] != campaign_id:
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: withdrawal belongs to another review")
    revision = event["decision_revision"]
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 2:
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: withdrawal decision_revision is invalid")
    if not str(event["withdrawal_reason"]).strip() or not str(event["reviewer"]).strip():
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: withdrawal needs a reason and a reviewer")


def _validate_imported_record(record: ReviewDecisionRecord, event: dict | None, *, review_id: str, campaign_id) -> None:
    if event is None or event.get("kind") == "withdrawal":
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: authority record has no decision event")
    if sha256_bytes(canonical_bytes(event)) != record.event_digest:
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: authority record does not match its decision event")
    expected = {
        "review_id": review_id,
        "campaign_id": str(campaign_id),
        "item_id": record.item_id,
        "item_revision": record.item_revision,
        "review_digest": record.review_digest,
        "decision_revision": record.decision_revision,
        "verdict": "approve",
        "disposition": record.disposition,
        "authority_record_id": record.id,
    }
    if record.review_id != review_id or record.campaign_id != campaign_id or any(
        event.get(field) != value for field, value in expected.items()
    ):
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: authority record does not match its decision event")
    proposal = (None, None) if record.proposal is None else (record.proposal.id, record.proposal.digest)
    if (event.get("proposal_id"), event.get("proposal_digest")) != proposal and not (
        record.proposal is not None and record.proposal.kind == "document_promotion"
    ):
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: authority record proposal differs from its decision event")


def import_review_bundle(campaign_dir: Path, bundle_path: Path, *, expected_generation: int) -> dict:
    root = Path(campaign_dir).resolve(); identity = load_campaign_identity(root)
    raw = parse_json_strict(Path(bundle_path).read_bytes())
    if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("bundle_sha256"), str):
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: malformed bundle")
    unsigned = dict(raw); claimed = unsigned.pop("bundle_sha256")
    if sha256_bytes(canonical_bytes(unsigned)) != claimed:
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: bundle digest mismatch")
    if raw.get("campaign_id") != str(identity.campaign_id):
        raise ReviewStoreError("REVIEW_CAMPAIGN_MISMATCH: foreign decision bundle")
    review_id = raw.get("review_id")
    manifest, custody, local_items = read_snapshot(root, review_id)
    if manifest.generation != expected_generation or raw.get("generation") != expected_generation:
        raise ReviewStoreError("REVIEW_STALE_GENERATION: import generation changed", "REVIEW_STALE_GENERATION")
    if raw.get("custody_digest") != custody.custody_digest:
        raise ReviewStoreError("REVIEW_STALE_CUSTODY: import custody changed", "REVIEW_STALE_CUSTODY")
    local = {item.item_id:item for item in local_items}
    for payload in raw.get("items", []):
        imported = ReviewItem.model_validate(payload)
        current = local.get(imported.item_id)
        if current is None or current.revision != imported.revision or current.review_digest != imported.review_digest:
            raise ReviewStoreError("REVIEW_STALE_DECISION: imported item differs", "REVIEW_STALE_DECISION")
    events = raw.get("events", [])
    if not isinstance(events, list):
        raise ReviewStoreError("REVIEW_INVALID_IMPORT: events must be a list")
    validated_events: list[dict] = []
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("item_id"), str):
            raise ReviewStoreError("REVIEW_INVALID_IMPORT: malformed event")
        item = local.get(event["item_id"])
        if item is None:
            raise ReviewStoreError("REVIEW_STALE_DECISION: imported event names an unknown item", "REVIEW_STALE_DECISION")
        if event.get("kind") == "withdrawal":
            _validate_imported_withdrawal(event, review_id=review_id, campaign_id=str(identity.campaign_id))
            validated_events.append(event)
            continue
        try:
            decision = DecisionEvent.model_validate(event)
        except Exception as exc:
            raise ReviewStoreError("REVIEW_INVALID_IMPORT: malformed decision event") from exc
        if decision.item_revision != item.revision or decision.review_digest != item.review_digest:
            raise ReviewStoreError("REVIEW_STALE_DECISION: imported event differs", "REVIEW_STALE_DECISION")
        _validate_action_decision(
            item, verdict=decision.verdict.value, disposition=decision.disposition.value,
        )
        validated_events.append(event)
    events = validated_events
    authority_payloads=raw.get("authority_records",[])
    if not isinstance(authority_payloads,list): raise ReviewStoreError("REVIEW_INVALID_IMPORT: authority_records must be a list")
    imported_records=[ReviewDecisionRecord.model_validate(payload) for payload in authority_payloads]
    with authority_lock(root,exclusive=True):
        require_no_pending_transaction(root)
        manifest_now,_,_=read_snapshot(root,review_id,_already_locked=True)
        if manifest_now.generation!=expected_generation: raise ReviewStoreError("REVIEW_STALE_GENERATION: import generation changed","REVIEW_STALE_GENERATION")
        local_events=[event for event in _events(root,review_id) if isinstance(event.get("item_id"),str)]
        local_by_id={event["event_id"]:event for event in local_events}
        local_by_item:dict[str,list[dict]]={}
        for event in local_events: local_by_item.setdefault(event["item_id"],[]).append(event)
        bundle_by_item:dict[str,list[dict]]={}
        for event in events: bundle_by_item.setdefault(event["item_id"],[]).append(event)
        missing=[]
        for item_id,bundle_history in bundle_by_item.items():
            ordered=sorted(bundle_history,key=lambda event:int(event.get("decision_revision",0)))
            local_ordered=sorted(local_by_item.get(item_id,[]),key=lambda event:int(event.get("decision_revision",0)))
            if len(local_ordered)>len(ordered) or any(canonical_bytes(a)!=canonical_bytes(b) for a,b in zip(local_ordered,ordered)):
                raise ReviewStoreError("REVIEW_STALE_DECISION: imported history is not the current history prefix","REVIEW_STALE_DECISION")
            missing.extend(ordered[len(local_ordered):])
        _refuse_stale_custody(root,manifest_now,custody,local_items,
            sorted({event["item_id"] for event in missing if event.get("kind")!="withdrawal"}),operation="import")
        ledger=load_ledger(root);validate_ledger_tip(root);by_record={record.id:record for record in ledger.records};additions=[]
        for record in imported_records:
            prior=by_record.get(record.id)
            if prior is not None and canonical_bytes(prior)!=canonical_bytes(record): raise ReviewStoreError("REVIEW_STALE_DECISION: authority history differs","REVIEW_STALE_DECISION")
            if prior is None: additions.append(record)
        # An authority decision record is only proof of a human decision when
        # the decision event behind it exists, so every imported record must
        # name an event that is already local or arrives in this same bundle.
        known_events={**local_by_id,**{event["event_id"]:event for event in missing}}
        for record in additions:
            _validate_imported_record(record,known_events.get(record.event_id),review_id=review_id,campaign_id=identity.campaign_id)
        if not missing and not additions: return {"review_id":review_id,"bundle_sha256":claimed,"imported_events":0}
        before=ledger_path(root).read_bytes();after_ledger=AuthorityLedger(version=ledger.version,campaign=ledger.campaign,revision=ledger.revision+1,records=[*ledger.records,*additions],conflicts=ledger.conflicts);after=ledger_bytes(after_ledger)
        audit_id=f"event-review-import-{uuid.uuid4().hex}";now=datetime.now(timezone.utc).isoformat().replace("+00:00","Z");audit={"id":audit_id,"reason":"review-import","actor":"import","recorded_at":now,"before_sha256":sha256_bytes(before),"after_sha256":sha256_bytes(after)}
        targets=[TransactionTarget.create(_review_dir(root,review_id)/"events"/f"{event['event_id']}.json",canonical_bytes(event)) for event in missing]
        targets += [TransactionTarget.replace(ledger_path(root),before,after),TransactionTarget.create(authority_dir(root)/"events"/f"{audit_id}.json",_json_bytes(audit)),TransactionTarget.replace(ledger_tip_path(root),ledger_tip_path(root).read_bytes(),_tip_bytes(audit_id,after))]
        journal=_prepare_transaction_locked(root,proposal_id=f"review-import-{claimed[:20]}",proposal_sha256=claimed,targets=targets);recover_transaction(root,journal["id"],_already_locked=True)
    return {"review_id":review_id,"bundle_sha256":claimed,"imported_events":len(missing)}
