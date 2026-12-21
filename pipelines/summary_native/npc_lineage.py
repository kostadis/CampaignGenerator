"""Plan, validate and describe the rename or retirement of a published NPC dossier (spec 050).

Deterministic, no model. A *lineage plan* is the GM-reviewable intent: which published slug is
renamed (to a new, signed draft) or retired, and the exact bytes of the old target the plan was built
against. Publishing the plan removes the old dossier and its publish-log entry, and a rename also
writes the successor; both happen as ONE change set (``change_set``) that two appliers consume: the
local authority journal (``npc_lineage_apply``) and the remote Git candidate
(``delta/publication_lineage``).

This module reads and builds; the only thing it writes is the plan file under
``docs/npcs/summary_native/lineage/``. It never touches the hand-built tree, and ``npc_publish`` remains the
only writer of an ordinary publication. Rename and retire are the one sanctioned delete, of a slug the
publish log proves the publisher wrote, and only under a plan whose exact bytes the GM signed.

No model call (guarded by ``tests/test_summary_native_no_llm.py``).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from campaignlib.util import atomic_write_text
from pipelines.summary_native import npc_publish, npc_slug, schema
from pipelines.summary_native.delta.errors import (
    EXIT_RECOVERY, EXIT_REFUSAL, EXIT_STALE, EXIT_USAGE, DeltaRefusal,
)

PLAN_VERSION = 1
KIND_RENAME = "rename"
KIND_RETIRE = "retire"
KINDS = (KIND_RENAME, KIND_RETIRE)

NPC_ROOT_REL = schema.DEFAULT_NPC_ROOT
LOG_REL = f"{NPC_ROOT_REL}/{npc_publish.LOG_NAME}"
LINEAGE_REL = f"{NPC_ROOT_REL}/lineage"
RECEIPTS_REL = f"{LINEAGE_REL}/receipts"
IDENTITY_REL = "docs/reviews/campaign.json"
DESTINATION_REL = "config/summary-native-publication.json"

SIGNOFF_ACTIONS = {KIND_RENAME: "signoff_npc_rename", KIND_RETIRE: "signoff_npc_retire"}

# Refusal codes. Each message starts with its code and names the cause (FR-011).
NOT_PUBLISHED = "NPC_LINEAGE_NOT_PUBLISHED"
TARGET_MISSING = "NPC_LINEAGE_TARGET_MISSING"
TARGET_FOREIGN = "NPC_LINEAGE_TARGET_FOREIGN"
AUTHORED_SLUG = "NPC_LINEAGE_AUTHORED_SLUG"
HAND_BUILT = "NPC_LINEAGE_HAND_BUILT"
SAME_SLUG = "NPC_RENAME_SAME_SLUG"
TARGET_OCCUPIED = "NPC_RENAME_TARGET_OCCUPIED"
SLUG_COLLISION = "NPC_RENAME_SLUG_COLLISION"
DRAFT_NOT_READY = "NPC_RENAME_DRAFT_NOT_READY"
RETIRE_NO_REASON = "NPC_RETIRE_NO_REASON"
RETIRE_LAST_NPC = "NPC_RETIRE_LAST_NPC"
PLAN_INVALID = "NPC_LINEAGE_PLAN_INVALID"
OLD_BYTES_CHANGED = "NPC_LINEAGE_OLD_BYTES_CHANGED"
LIVE_PATCH_UNRECORDED = "NPC_LINEAGE_LIVE_PATCH_UNRECORDED"
LOG_CHANGED = "NPC_LINEAGE_LOG_CHANGED"
NO_SIGNOFF = "NPC_LINEAGE_NO_SIGNOFF"
DRAFT_SIGNOFF_MISSING = "NPC_RENAME_DRAFT_SIGNOFF_MISSING"
DESTINATION_CONFIGURED = "NPC_LINEAGE_DESTINATION_CONFIGURED"
PENDING_TRANSACTION = "NPC_LINEAGE_PENDING_TRANSACTION"
OLD_ENTRY_INVALID = "NPC_LINEAGE_OLD_ENTRY_INVALID"

_EXITS = {
    RETIRE_NO_REASON: EXIT_USAGE,
    DESTINATION_CONFIGURED: EXIT_USAGE,
    OLD_BYTES_CHANGED: EXIT_STALE,
    LIVE_PATCH_UNRECORDED: EXIT_STALE,
    LOG_CHANGED: EXIT_STALE,
    PENDING_TRANSACTION: EXIT_RECOVERY,
}
_SHA = re.compile(r"[0-9a-f]{64}")

Read = Callable[[str], "bytes | None"]


class LineageRefusal(DeltaRefusal):
    """A refusal carrying its code; raised before anything is written."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}", _EXITS.get(code, EXIT_REFUSAL))
        self.code = code


# ── Small helpers ───────────────────────────────────────────────────────────


def _sha(data: bytes | str) -> str:
    return npc_publish.sha256_text(data)


def _canonical(record: Mapping[str, Any]) -> bytes:
    return (json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def npc_path(slug: str) -> str:
    return f"{schema.NPCS_DIR}/{slug}.md"


def plan_rel(plan_id: str) -> str:
    return f"{LINEAGE_REL}/{plan_id}.json"


def receipt_rel(plan_id: str) -> str:
    return f"{RECEIPTS_REL}/{plan_id}.json"


def disk_reader(root: Path) -> Read:
    root = Path(root)

    def read(rel: str) -> bytes | None:
        path = root / rel
        return path.read_bytes() if path.is_file() else None

    return read


def parse_log(read: Read) -> dict[str, dict]:
    data = read(LOG_REL)
    if data is None:
        return {}
    try:
        log = json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise LineageRefusal(PLAN_INVALID, f"{LOG_REL} is unreadable") from exc
    if not isinstance(log, dict) or not all(isinstance(v, dict) for v in log.values()):
        raise LineageRefusal(PLAN_INVALID, f"{LOG_REL} must map each slug to an object")
    return log


def _owned_by_handbuilt(read: Read, slug: str) -> bool:
    """A hand-built dossier file owns its slug (``<slug>.authored.yaml`` alone does not)."""
    return read(f"{schema.AUTHORED_DIR}/{slug}.md") is not None


def campaign_identity(read: Read) -> str | None:
    data = read(IDENTITY_REL)
    if data is None:
        return None
    try:
        value = json.loads(data).get("campaign_id")
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


# ── The plan ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LineagePlan:
    kind: str
    campaign_id: str | None
    old: dict
    new: dict | None
    reason: str | None
    built_at: str
    version: int = PLAN_VERSION

    def body(self) -> dict:
        return {
            "version": self.version, "kind": self.kind, "campaign_id": self.campaign_id,
            "old": self.old, "new": self.new, "reason": self.reason, "built_at": self.built_at,
        }

    @property
    def plan_id(self) -> str:
        return _sha(_canonical(self.body()))[:16]

    def record(self) -> dict:
        return {**self.body(), "plan_id": self.plan_id}

    def to_bytes(self) -> bytes:
        return _canonical(self.record())

    @property
    def old_slug(self) -> str:
        return self.old["slug"]

    @property
    def new_slug(self) -> str | None:
        return self.new["slug"] if self.new else None

    @property
    def member(self) -> str:
        """The name a publication request carries for this plan."""
        return self.new["name"] if self.new else self.old_slug


def plan_from_record(record: Any) -> LineagePlan:
    try:
        if (record["version"] != PLAN_VERSION or record["kind"] not in KINDS
                or not isinstance(record["old"], dict) or not isinstance(record["old"]["log_entry"], dict)
                or not _SHA.fullmatch(record["old"]["file_sha256"])
                or (record["kind"] == KIND_RENAME) != isinstance(record["new"], dict)):
            raise ValueError("shape")
        plan = LineagePlan(
            kind=record["kind"], campaign_id=record["campaign_id"], old=record["old"], new=record["new"],
            reason=record["reason"], built_at=record["built_at"], version=record["version"],
        )
        if plan.plan_id != record["plan_id"]:
            raise ValueError("plan_id")
    except (KeyError, TypeError, ValueError) as exc:
        raise LineageRefusal(PLAN_INVALID, "the lineage plan is malformed or was edited after it was built") from exc
    return plan


def load_plan(root: Path, plan_id: str) -> LineagePlan:
    if not re.fullmatch(r"[0-9a-f]{16}", plan_id or ""):
        raise LineageRefusal(PLAN_INVALID, f"{plan_id!r} is not a lineage plan id")
    path = Path(root) / plan_rel(plan_id)
    try:
        plan = plan_from_record(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        if isinstance(exc, LineageRefusal):
            raise
        raise LineageRefusal(PLAN_INVALID, f"{plan_rel(plan_id)} is missing or unreadable") from exc
    if plan.plan_id != plan_id:
        raise LineageRefusal(PLAN_INVALID, f"{plan_rel(plan_id)} holds a different plan")
    if plan.campaign_id is not None:
        current = campaign_identity(disk_reader(root))
        if current is not None and current != plan.campaign_id:
            raise LineageRefusal(PLAN_INVALID, "the plan was built for a different campaign")
    return plan


def plan_sha256(plan: LineagePlan) -> str:
    return _sha(plan.to_bytes())


def write_plan(root: Path, plan: LineagePlan) -> Path:
    path = Path(root) / plan_rel(plan.plan_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, plan.to_bytes().decode("utf-8"))
    return path


# ── Validation (FR-004, FR-005, FR-008) ─────────────────────────────────────


def _entry_shape_problem(entry: dict) -> str | None:
    """Why ``entry`` could not be carried as a ``supersedes`` record the baseline verifier accepts, or None.

    Mirrors ``publication_remote._check_supersedes`` (the tool must never write a record its own verifier
    rejects): non-empty ``run``/``range``/``published_at`` strings, a sha256 ``published_sha256``, and a
    ``supersedes`` chain that is itself well formed.
    """
    for k in ("run", "range", "published_at"):
        if not (isinstance(entry.get(k), str) and entry[k]):
            return f"{k!r} is missing or not a non-empty string"
    if not (isinstance(entry.get("published_sha256"), str) and _SHA.fullmatch(entry["published_sha256"])):
        return "'published_sha256' is missing or not a sha256"
    record, depth = entry.get("supersedes"), 0
    while record is not None:
        depth += 1
        if depth > 64 or not isinstance(record, dict):
            return "its 'supersedes' chain is malformed"
        slug = record.get("slug")
        if not (isinstance(slug, str) and slug and "/" not in slug and slug not in (".", "..")):
            return "its 'supersedes' chain is malformed"
        if not all(isinstance(record.get(k), str) and record[k] for k in ("run", "range", "published_at", "lineage_plan")):
            return "its 'supersedes' chain is malformed"
        if not all(isinstance(record.get(k), str) and _SHA.fullmatch(record[k]) for k in ("published_sha256", "observed_sha256")):
            return "its 'supersedes' chain is malformed"
        record = record.get("supersedes")
    return None


def _old_target_facts(read: Read, slug: str, entry: dict) -> dict:
    problem = _entry_shape_problem(entry)
    if problem is not None:
        raise LineageRefusal(
            OLD_ENTRY_INVALID,
            f"the publish-log entry for {slug!r} cannot be recorded as lineage: {problem}; "
            "repair the entry (or re-publish the dossier) first, so nothing was changed",
        )
    data = read(npc_path(slug))
    if data is None:
        raise LineageRefusal(
            TARGET_MISSING,
            f"{npc_path(slug)} is missing but {slug!r} is still in the publish log; the log and the files "
            "disagree, so nothing was changed",
        )
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    body, header = npc_publish.published_body_sha(text)
    if body is None:
        raise LineageRefusal(TARGET_FOREIGN, f"{npc_path(slug)} carries no publication header; the tool retires only what it published")
    return {"file_sha256": _sha(data), "body_sha256": body, "header_sha256": header}


def check_old_target(plan: LineagePlan, read: Read) -> dict:
    """Accept the old target only in the bytes the plan recorded, or in the logged published bytes."""
    log = parse_log(read)
    entry = log.get(plan.old_slug)
    if entry is None:
        raise LineageRefusal(NOT_PUBLISHED, f"{plan.old_slug!r} is not in the publish log; only a published dossier can be renamed or retired")
    if entry != plan.old["log_entry"]:
        raise LineageRefusal(LOG_CHANGED, f"the publish-log entry for {plan.old_slug!r} changed since the plan was built")
    facts = _old_target_facts(read, plan.old_slug, entry)
    logged = entry.get("published_sha256")
    if facts["file_sha256"] == plan.old["file_sha256"]:
        return {**facts, "log": log, "entry": entry}
    if facts["body_sha256"] == logged and facts["header_sha256"] == logged:
        return {**facts, "log": log, "entry": entry}
    if not plan.old["live_patched"]:
        raise LineageRefusal(
            LIVE_PATCH_UNRECORDED,
            f"{npc_path(plan.old_slug)} was edited after the plan recorded the published bytes; the plan "
            "does not record live-patched bytes, so build a new plan",
        )
    raise LineageRefusal(
        OLD_BYTES_CHANGED,
        f"{npc_path(plan.old_slug)} no longer matches the bytes the plan was built against; build a new plan",
    )


def validate(plan: LineagePlan, read: Read) -> dict:
    """Every pre-write check on the state ``read`` presents. Writes nothing."""
    if plan.kind == KIND_RETIRE and not (plan.reason or "").strip():
        raise LineageRefusal(RETIRE_NO_REASON, "a retirement needs the GM's stated reason (--reason)")
    facts = check_old_target(plan, read)
    log, entry = facts["log"], facts["entry"]
    if entry.get("source") == npc_publish.SOURCE_HB:
        raise LineageRefusal(HAND_BUILT, f"{plan.old_slug!r} is a hand-built dossier; it is not published by the tool")
    if _owned_by_handbuilt(read, plan.old_slug):
        raise LineageRefusal(AUTHORED_SLUG, f"{schema.AUTHORED_DIR}/{plan.old_slug}.md owns the slug")
    if plan.kind == KIND_RETIRE:
        if len(log) <= 1:
            raise LineageRefusal(
                RETIRE_LAST_NPC,
                "this is the only published NPC; an empty publish log is not a baseline, so retiring it is refused",
            )
        return facts
    new_slug = plan.new_slug
    if new_slug == plan.old_slug:
        raise LineageRefusal(SAME_SLUG, f"{plan.new['name']!r} maps to the same slug as the old dossier; that is an ordinary republish")
    if new_slug in log or read(npc_path(new_slug)) is not None:
        raise LineageRefusal(TARGET_OCCUPIED, f"{new_slug!r} is already published; renaming would overwrite it")
    if _owned_by_handbuilt(read, new_slug):
        raise LineageRefusal(AUTHORED_SLUG, f"{schema.AUTHORED_DIR}/{new_slug}.md owns the slug")
    return facts


# ── Building a plan ─────────────────────────────────────────────────────────


def _stamp(now: Callable[[], datetime] | None) -> str:
    return (now() if now else datetime.now(timezone.utc)).isoformat(timespec="seconds")


def _old_record(read: Read, slug: str, entry: dict | None) -> dict:
    if entry is None:
        raise LineageRefusal(NOT_PUBLISHED, f"{slug!r} is not in the publish log; only a published dossier can be renamed or retired")
    facts = _old_target_facts(read, slug, entry)
    return {
        "slug": slug, "log_entry": entry, "file_sha256": facts["file_sha256"],
        "body_sha256": facts["body_sha256"],
        "live_patched": facts["body_sha256"] != entry.get("published_sha256")
        or facts["header_sha256"] != entry.get("published_sha256"),
    }


def successor_item(root: Path, plan: LineagePlan, *, signoff_checker=None, published_log=None,
                   read_target=None) -> npc_publish.PublishItem:
    """The ordinary publication plan item for the new draft (read-only).

    ``signoff_checker`` None means the real draft sign-off check; building a plan passes an always-true
    checker because the sign-off is given after the plan is reviewed (publication re-checks it).
    """
    root = Path(root).resolve()
    new = plan.new
    range_dir = root / new["range_dir"]
    try:
        items = npc_publish.plan_publish(
            root, range_dir, names=[new["name"]], source=npc_publish.SOURCE_SN,
            published_log=published_log, read_target=read_target, _signoff_checker=signoff_checker,
        )
    except npc_publish.PublishRefusal as exc:
        raise LineageRefusal(DRAFT_NOT_READY, str(exc)) from exc
    if len(items) != 1:
        raise LineageRefusal(DRAFT_NOT_READY, f"expected one draft for {new['name']!r}")
    item = items[0]
    if item.refusal is not None:
        code = DRAFT_SIGNOFF_MISSING if item.refusal.startswith(("NPC_DRAFT_SIGNOFF", "NPC_RENAME_DRAFT")) else DRAFT_NOT_READY
        raise LineageRefusal(code, item.refusal)
    if item.slug != new["slug"]:
        raise LineageRefusal(DRAFT_NOT_READY, f"the draft for {new['name']!r} publishes as {item.slug!r}, not {new['slug']!r}")
    if item.draft_sha256 != new["draft_sha256"] or _sha(item.body) != new["body_sha256"]:
        raise LineageRefusal(DRAFT_NOT_READY, f"the draft for {new['name']!r} changed since the plan was built; build a new plan")
    return item


def build_rename_plan(root: Path, old_slug: str, new_name: str, range_dir: Path, *, reason: str | None = None,
                      registry_npcs=(), now: Callable[[], datetime] | None = None) -> LineagePlan:
    root = Path(root).resolve()
    read = disk_reader(root)
    new_slug = npc_slug.slug_for(new_name)
    collisions = npc_slug.slug_collisions([new_name, *registry_npcs])
    if new_slug in collisions:
        raise LineageRefusal(SLUG_COLLISION, f"{', '.join(collisions[new_slug])} all map to {new_slug!r}")
    log = parse_log(read)
    rel_range = Path(range_dir).resolve().relative_to(root).as_posix()
    probe = LineagePlan(
        kind=KIND_RENAME, campaign_id=campaign_identity(read),
        old=_old_record(read, old_slug, log.get(old_slug)),
        new={"slug": new_slug, "name": new_name.strip(), "range_dir": rel_range, "range": Path(range_dir).name,
             "draft_sha256": "0" * 64, "body_sha256": "0" * 64, "draft_path": ""},
        reason=reason, built_at=_stamp(now),
    )
    validate(probe, read)
    item = _ready_successor(root, probe)
    new = {**probe.new, "draft_sha256": item.draft_sha256, "body_sha256": _sha(item.body),
           "draft_path": item.draft_path.relative_to(root).as_posix()}
    return LineagePlan(
        kind=KIND_RENAME, campaign_id=probe.campaign_id, old=probe.old, new=new, reason=reason, built_at=probe.built_at,
    )


def _ready_successor(root: Path, probe: LineagePlan) -> npc_publish.PublishItem:
    """Build-time draft readiness: everything the publisher checks except the (later) GM sign-off."""
    range_dir = root / probe.new["range_dir"]
    items = npc_publish.plan_publish(
        root, range_dir, names=[probe.new["name"]], source=npc_publish.SOURCE_SN,
        _signoff_checker=lambda _path, _digest: True,
    )
    item = items[0] if len(items) == 1 else None
    if item is None or item.refusal is not None:
        raise LineageRefusal(DRAFT_NOT_READY, item.refusal if item else f"no draft for {probe.new['name']!r}")
    if item.slug != probe.new["slug"]:
        raise LineageRefusal(DRAFT_NOT_READY, f"the draft publishes as {item.slug!r}, not {probe.new['slug']!r}")
    return item


def build_retire_plan(root: Path, old_slug: str, reason: str | None, *,
                      now: Callable[[], datetime] | None = None) -> LineagePlan:
    root = Path(root).resolve()
    read = disk_reader(root)
    if not (reason or "").strip():
        raise LineageRefusal(RETIRE_NO_REASON, "a retirement needs the GM's stated reason (--reason)")
    log = parse_log(read)
    plan = LineagePlan(
        kind=KIND_RETIRE, campaign_id=campaign_identity(read),
        old=_old_record(read, old_slug, log.get(old_slug)), new=None, reason=reason.strip(), built_at=_stamp(now),
    )
    validate(plan, read)
    return plan


# ── The change set (one planner, two appliers) ──────────────────────────────


def supersedes_record(old_slug: str, old_entry: dict, observed_sha: str, plan_id: str) -> dict:
    """The predecessor as the successor's log entry and receipt carry it; chains nest, never flatten."""
    return {
        "slug": old_slug,
        "published_sha256": old_entry.get("published_sha256"),
        "observed_sha256": observed_sha,
        "run": old_entry.get("run"),
        "range": old_entry.get("range"),
        "published_at": old_entry.get("published_at"),
        "lineage_plan": plan_id,
        "supersedes": old_entry.get("supersedes"),
        **({"correction_head": old_entry["correction_head"]} if "correction_head" in old_entry else {}),
    }


def receipt_record(plan: LineagePlan, stamp: str, *, successor: dict | None, transaction: dict | None = None) -> dict:
    old = plan.old
    entry = old["log_entry"]
    return {
        "plan_id": plan.plan_id, "kind": plan.kind, "outcome": "applied",
        "retired": {
            "slug": old["slug"], "published_sha256": entry.get("published_sha256"),
            "observed_sha256": old["body_sha256"], "run": entry.get("run"), "range": entry.get("range"),
            "published_at": entry.get("published_at"), "reason": plan.reason, "supersedes": entry.get("supersedes"),
        },
        "successor": successor, "at": stamp, **(transaction or {}),
    }


def change_set(plan: LineagePlan, log: Mapping[str, dict], stamp: str, *, observed_sha: str,
               retired: Mapping[str, dict] | None = None,
               item: npc_publish.PublishItem | None = None, transaction: dict | None = None) -> dict[str, bytes | None]:
    """``{campaign-relative path: bytes | None}``; ``None`` deletes. Pure.

    A rename needs ``item`` (the validated successor); a retirement must not have one.
    """
    new_log = {slug: entry for slug, entry in log.items() if slug != plan.old_slug}
    changes: dict[str, bytes | None] = {npc_path(plan.old_slug): None}
    successor = None
    if plan.kind == KIND_RENAME:
        if item is None:
            raise LineageRefusal(DRAFT_NOT_READY, "a rename needs its validated successor")
        supersedes = supersedes_record(plan.old_slug, plan.old["log_entry"], observed_sha, plan.plan_id)
        entry = npc_publish.publication_entry(item, stamp, supersedes=supersedes)
        new_log[plan.new_slug] = entry
        changes[npc_path(plan.new_slug)] = npc_publish.render_published(item.source, item.body, item.facts).encode()
        successor = {"slug": plan.new_slug, "published_sha256": entry["published_sha256"]}
    changes[LOG_REL] = _canonical(new_log)
    # The durable retired-slugs record, in the same change set: ordinary publishing refuses these slugs.
    new_retired = {**(retired or {}), plan.old_slug: {
        "lineage_plan": plan.plan_id, "kind": plan.kind, "successor": plan.new_slug, "retired_at": stamp}}
    changes[npc_publish.RETIRED_REL] = _canonical(new_retired)
    changes[receipt_rel(plan.plan_id)] = _canonical(receipt_record(plan, stamp, successor=successor, transaction=transaction))
    return changes


# ── Signoff (FR-003) ────────────────────────────────────────────────────────


def lineage_signoff_current(root: Path, plan: LineagePlan) -> bool:
    """Whether the ledger holds a current GM approval of THIS plan's bytes and the old file's bytes.

    A draft sign-off never satisfies it: the action must be ``signoff_npc_rename|retire`` and its
    details must name this plan id, this plan file's digest and the old file's digest.
    """
    from pipelines.summary_native.authority import AuthorityError, ReviewDecisionRecord, load_ledger
    from pipelines.summary_native.review import custody as review_custody
    from pipelines.summary_native.review.store import read_review_state, read_snapshot

    root = Path(root).resolve()
    action = SIGNOFF_ACTIONS[plan.kind]
    try:
        ledger = load_ledger(root, required=False)
    except AuthorityError:
        raise
    except (OSError, ValueError):
        return False
    if ledger is None:
        return False
    probe = review_custody.disk_probe(root)
    expected_plan = plan_sha256(plan)
    for record in ledger.records:
        if (not isinstance(record, ReviewDecisionRecord) or record.status != "accepted"
                or record.domain != "npc_finding" or record.disposition != "document_signoff"):
            continue
        try:
            manifest, items, events, stale = read_review_state(root, record.review_id)
            _manifest, custody, _items = read_snapshot(root, record.review_id)
        except (OSError, ValueError):
            continue
        item = next((c for c in items if c.item_id == record.item_id and c.revision == record.item_revision
                     and c.review_digest == record.review_digest), None)
        if item is None or item.proposed_action.action != action:
            continue
        current = next((e for e in reversed(events)
                        if e.get("item_id") == item.item_id and e.get("kind") != "rebind"), None)
        details = item.proposed_action.details
        old_binding = next((b for b in item.input_bindings if b.path == npc_path(plan.old_slug)), None)
        plan_binding = next((b for b in item.input_bindings if b.path == plan_rel(plan.plan_id)), None)
        if not (current is not None and current.get("event_id") == record.event_id
                and current.get("verdict") == "approve" and current.get("disposition") == "document_signoff"
                and details.get("plan_id") == plan.plan_id and details.get("plan_sha256") == expected_plan
                and plan_binding is not None and plan_binding.custody_sha256 == expected_plan
                and old_binding is not None and old_binding.custody_sha256 == plan.old["file_sha256"]):
            continue
        try:
            report = review_custody.stale_report(manifest.kind, custody, items, [item.item_id], probe)
        except (OSError, ValueError):
            continue
        if item.item_id not in report.stale and record.item_id not in stale:
            return True
    return False


def require_signoff(root: Path, plan: LineagePlan) -> None:
    if not lineage_signoff_current(root, plan):
        raise LineageRefusal(
            NO_SIGNOFF,
            f"no current GM sign-off for this {plan.kind}; run `summary_native npc-lineage review --plan "
            f"{plan.plan_id}` and sign it (a sign-off on the draft alone does not authorize it)",
        )


# ── Reading lineage back ────────────────────────────────────────────────────


def chain(entry: Mapping[str, Any]) -> list[dict]:
    """The predecessor chain of a log entry, nearest first."""
    out, sup = [], entry.get("supersedes")
    while isinstance(sup, dict):
        out.append({k: v for k, v in sup.items() if k != "supersedes"})
        sup = sup.get("supersedes")
    return out


def plan_diff(root: Path, plan: LineagePlan) -> tuple[str | None, str | None]:
    """Unified diff between the old published dossier and its replacement (or ``/dev/null`` on retire).

    For a rename, renders the successor through :func:`npc_publish.render_published` using a
    read-only sign-off bypass so the GM can inspect an apples-to-apples published diff (including
    ``## Secrets`` and ``[GM]`` citations) *before* signing. Returns ``(diff, None)`` or
    ``(None, error_reason)`` when either side is missing or unreadable.
    """
    root = Path(root).resolve()
    old_rel = npc_path(plan.old_slug)
    old_file = root / old_rel
    if not old_file.is_file():
        return None, f"old dossier missing on disk: {old_rel}"
    try:
        old_text = old_file.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"cannot read {old_rel}: {exc}"
    old_lines = old_text.splitlines(keepends=True)

    if plan.kind == KIND_RETIRE or plan.new is None:
        new_lines: list[str] = []
        tofile = "/dev/null"
    else:
        try:
            item = successor_item(root, plan, signoff_checker=lambda _path, _digest: True)
            rendered = npc_publish.render_published(item.source, item.body, item.facts)
        except (LineageRefusal, npc_publish.PublishRefusal, OSError) as exc:
            return None, str(exc)
        new_lines = rendered.splitlines(keepends=True)
        tofile = npc_path(plan.new_slug)

    diff = "".join(difflib.unified_diff(old_lines, new_lines, fromfile=old_rel, tofile=tofile))
    return diff, None


def list_plans(root: Path) -> list[dict[str, Any]]:
    """Summary dicts for every saved lineage plan under ``LINEAGE_REL``, sorted by ``plan_id``."""
    root = Path(root).resolve()
    lineage_dir = root / LINEAGE_REL
    if not lineage_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for path in sorted(lineage_dir.glob("*.json")):
        if path.name == "retired.json":
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            plan = plan_from_record(record)
        except (OSError, ValueError, LineageRefusal):
            continue
        applied = (root / receipt_rel(plan.plan_id)).is_file()
        out.append({
            "plan_id": plan.plan_id,
            "kind": plan.kind,
            "old_slug": plan.old_slug,
            "new_slug": plan.new_slug,
            "new_name": plan.new["name"] if plan.new else None,
            "reason": plan.reason,
            "applied": applied,
        })
    return out
