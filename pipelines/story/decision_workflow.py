"""Apply explicit GM decisions to a disposable story authority."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import os

from campaignlib.story.decisions import (
    amended_records,
    answer_at,
    check_proposal,
    fields,
    iso_date,
    text,
)
from campaignlib.story.records import StoryMigrationError, digest, fingerprint, mapping
from campaignlib.story.snapshots import (
    DECISION_VERSION,
    VERSION,
    active_authority,
    load_snapshot,
    publish_authority,
    save_snapshot,
    stage_output,
    write_durable,
    writer_lock,
    yaml_bytes,
)

from . import migration

_VIEW_FILE = "view-revision.yaml"
_VIEW_MEMBERS = ("observations.yaml", "prep.md")
_EMPTY_BUNDLE = {"sources": []}


class DecisionRefusal(StoryMigrationError):
    def __init__(self, code: str, message: str, **details):
        super().__init__(code, message)
        self.code = code
        self.details = details

    def __str__(self) -> str:
        return self.args[1]


def _selector(manifest: dict) -> dict:
    return {"version": VERSION, "kind": "records", "active": manifest["snapshot_id"]}


def _load(root: Path) -> tuple:
    try:
        selection = active_authority(root)
    except StoryMigrationError as exc:
        raise DecisionRefusal("invalid_authority", str(exc)) from exc
    if selection["kind"] != "records":
        raise StoryMigrationError(
            "Invalid authority: initialize a disposable decision workspace"
        )
    path = root / "generations" / selection["active"]
    manifest, records, passages = load_snapshot(path)
    if manifest["version"] != DECISION_VERSION:
        raise StoryMigrationError(
            "Invalid authority: initialize from the prepared candidate"
        )
    return path, manifest, records, passages, manifest["decision_state"]


def initialize(
    campaign_dir: Path,
    snapshot: Path,
    reviewed_bundle: Path | None = None,
) -> dict:
    """Create a new fixture workspace with reviewed-source custody separate from proposals."""
    if campaign_dir.resolve().is_relative_to(snapshot.resolve()):
        raise StoryMigrationError(
            "Choose a new disposable directory outside the snapshot"
        )
    manifest, records, passages = load_snapshot(snapshot)
    inventory = mapping((snapshot / "source-inventory.yaml").read_bytes())
    bundle = (
        reviewed_bundle.read_bytes() if reviewed_bundle else yaml_bytes(_EMPTY_BUNDLE)
    )
    sources = fields(mapping(bundle), {"sources"}, "Reviewed bundle")["sources"]
    if not isinstance(sources, list):
        raise StoryMigrationError("Reviewed bundle requires a sources list")
    for item in sources:
        fields(
            item,
            {"id", "campaign", "session", "kind", "review", "body"},
            "Reviewed source",
        )
        if item["campaign"] != manifest["campaign"]:
            raise StoryMigrationError("Reviewed source belongs to another campaign")
        for key, value in item.items():
            text(value, key)
    if len({item["id"] for item in sources}) != len(sources):
        raise StoryMigrationError("Duplicate reviewed source identity")
    state = {
        "revision": manifest["snapshot_id"],
        "receipts": {},
        "reviewed_bundle_sha256": digest(bundle),
    }
    with stage_output(campaign_dir) as root:
        (root / "generations").mkdir()
        (root / "reviews").mkdir()
        write_durable(root / "reviewed.yaml", bundle)
        candidate = save_snapshot(
            root / "generations",
            inventory,
            records,
            passages,
            decision_state=state,
        )
        publish_authority(root, _selector(candidate))
    return {
        "status": "initialized",
        "campaign": manifest["campaign"],
        "authority_revision": state["revision"],
    }


def _evidence_bundle(root: Path, state: dict, proposal: dict) -> dict:
    if proposal.get("kind") != "record_outcome":
        return _EMPTY_BUNDLE
    current = (root / "reviewed.yaml").read_bytes()
    if digest(current) != state["reviewed_bundle_sha256"]:
        raise StoryMigrationError(
            "Stale evidence: independently reviewed summary bundle changed"
        )
    return mapping(current)


def _effects(
    root: Path, manifest: dict, records: list[dict], state: dict, proposal: dict
) -> dict:
    return check_proposal(
        proposal,
        manifest["campaign"],
        {r["id"]: r for r in records},
        _evidence_bundle(root, state, proposal),
    )


def _outside(output: Path, root: Path) -> None:
    if output.resolve().is_relative_to(root.resolve()):
        raise StoryMigrationError("Choose an output outside the authority directory")


def _preview_details(records: list[dict], requested: dict, effects: dict) -> dict:
    by_id = {row["id"]: row for row in records}
    scope = []
    for key, revision in effects["revisions"].items():
        row = by_id.get(key)
        entry = {
            "id": key,
            "kind": row["kind"] if row else "new outcome",
            "revision": revision,
            "source": row["source"] if row else effects["evidence"],
        }
        if key == requested["target"]:
            entry["effect"] = {"before": effects["before"], "after": effects["after"]}
        elif row["kind"] == "passage" and requested["kind"] == "ruling_change":
            approved = row["payload"]["approved_against"].get(requested["target"])
            entry["effect"] = {
                "approved_text": "preserved",
                "approval": row["payload"]["approval"],
                "review_required": approved is not None
                and approved != effects["after"]["value"],
            }
        elif row["kind"] == "view" and requested["kind"] == "ruling_change":
            entry["effect"] = {"before": effects["before"], "after": effects["after"]}
        else:
            entry["effect"] = {"record_change": None}
        scope.append(entry)
    labels = {
        "retreat": "the retreat",
        "undying_temple": "entry into the Undying Temple",
    }
    if requested["kind"] == "ruling_change":
        approve = f"Set the closing condition to {labels[effects['after']['value']]}."
    elif requested["kind"] == "advance_answer":
        approve = f"Record the {effects['after']['date']} answer: {effects['after']['consequence']}"
    else:
        approve = f"Record this played outcome: {effects['after']['claim']}"
    return {
        "scope": scope,
        "choices": {
            "approve": approve,
            "discuss": "Keep this question open for discussion.",
            "decline": "Record a decline and keep the story records as they are.",
        },
    }


def preview(campaign_dir: Path, proposal: Path, output: Path) -> dict:
    _outside(output, campaign_dir)
    requested = mapping(proposal.read_bytes())
    _, manifest, records, _, state = _load(campaign_dir)
    effects = _effects(campaign_dir, manifest, records, state, requested)
    packet = {
        "proposal": requested,
        "effects": effects,
        "basis_revision": state["revision"],
        **_preview_details(records, requested, effects),
    }
    packet["preview_id"] = fingerprint(packet)
    if not output.parent.is_dir():
        raise StoryMigrationError("Preview output parent must exist")
    write_durable(output, yaml_bytes(packet))
    return packet


def _packet(file: Path) -> dict:
    packet = mapping(file.read_bytes())
    expected = fingerprint(
        {key: value for key, value in packet.items() if key != "preview_id"}
    )
    if packet.get("preview_id") != expected or not isinstance(
        packet.get("proposal"), dict
    ):
        raise StoryMigrationError("Stale or invalid preview digest")
    return packet


def _response(file: Path, packet: dict) -> dict:
    answer = fields(
        mapping(file.read_bytes()),
        {"preview_id", "operation_id", "choice", "reference", "date"},
        "Verdict",
    )
    if answer["preview_id"] != packet["preview_id"] or answer["operation_id"] != packet[
        "proposal"
    ].get("operation_id"):
        raise StoryMigrationError("Verdict must match the exact preview and operation")
    if answer["choice"] not in (None, "approve", "decline", "discuss"):
        raise StoryMigrationError("Unknown verdict choice")
    if answer["choice"] is not None:
        text(answer["reference"], "Recorded GM verdict reference")
        iso_date(answer["date"])
    return answer


def _replace_file(path: Path, data: bytes) -> None:
    with TemporaryDirectory(dir=path.parent, prefix=".story-write-") as directory:
        staged = Path(directory) / "value"
        write_durable(staged, data)
        os.replace(staged, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _review_path(root: Path, packet: dict) -> Path:
    return root / "reviews" / f"{packet['preview_id']}.yaml"


def _fresh(
    root: Path, manifest: dict, records: list[dict], state: dict, packet: dict
) -> None:
    try:
        effects = _effects(root, manifest, records, state, packet["proposal"])
    except StoryMigrationError as exc:
        raise DecisionRefusal(
            "stale_preview",
            f"Stale preview or invalid evidence: {exc}. Preview again",
        ) from exc
    details = _preview_details(records, packet["proposal"], effects)
    if effects != packet.get("effects") or any(
        packet.get(key) != value for key, value in details.items()
    ):
        raise DecisionRefusal(
            "stale_preview",
            "Stale preview: approved effects or revisions changed. Preview again",
        )


def verdict(
    campaign_dir: Path, preview_file: Path, verdict_file: Path | None = None
) -> dict:
    packet = _packet(preview_file)
    answer = _response(verdict_file, packet) if verdict_file else None
    path = _review_path(campaign_dir, packet)
    with writer_lock(campaign_dir):
        _, manifest, records, _, state = _load(campaign_dir)
        if packet["proposal"].get("campaign") != manifest["campaign"]:
            raise StoryMigrationError("Verdict belongs to another campaign")
        previous = mapping(path.read_bytes()) if path.exists() else None
        if previous and previous.get("choice") in ("approve", "decline"):
            if answer is not None and answer != previous:
                raise StoryMigrationError(
                    "Explicit verdict already recorded for this preview"
                )
            answer = previous
        elif answer is not None and answer["choice"] is not None:
            if answer["choice"] == "approve":
                _fresh(campaign_dir, manifest, records, state, packet)
            _replace_file(path, yaml_bytes(answer))
    statuses = {"approve": "approved", "decline": "declined"}
    return {
        "status": statuses.get(answer["choice"], "open_review")
        if answer
        else "open_review",
        "preview_id": packet["preview_id"],
    }


def apply(campaign_dir: Path, preview_file: Path, verdict_file: Path) -> dict:
    packet = _packet(preview_file)
    answer = _response(verdict_file, packet)
    if answer["choice"] != "approve":
        raise StoryMigrationError("Apply requires explicit approval")
    operation = answer["operation_id"]
    application = fingerprint({"preview": packet["preview_id"], "verdict": answer})
    with writer_lock(campaign_dir):
        path, manifest, records, passages, state = _load(campaign_dir)
        if packet["proposal"].get("campaign") != manifest["campaign"]:
            raise StoryMigrationError("Approval belongs to another campaign")
        previous = state["receipts"].get(operation)
        if previous:
            if previous["application"] != application:
                raise DecisionRefusal(
                    "operation_conflict",
                    "Operation conflict: identity already used for a different decision",
                    operation_id=operation,
                    authority_revision=state["revision"],
                )
            return {"status": "already_applied", "receipt": previous}
        review = _review_path(campaign_dir, packet)
        if not review.is_file() or mapping(review.read_bytes()) != answer:
            raise StoryMigrationError(
                "Apply requires recorded approval for this preview"
            )
        _fresh(campaign_dir, manifest, records, state, packet)
        updated = amended_records(records, packet, answer)
        revision = fingerprint(
            {"previous": state["revision"], "application": application}
        )
        receipt = {
            "operation_id": operation,
            "application": application,
            "revision": revision,
            "previous_revision": state["revision"],
            "preview_id": packet["preview_id"],
            "verdict": answer,
            "affected": packet["proposal"]["affected"],
            "target_revision": next(
                row["revision"]
                for row in updated
                if row["id"] == packet["proposal"]["target"]
            ),
        }
        successor = {
            **state,
            "revision": revision,
            "receipts": {**state["receipts"], operation: receipt},
        }
        inventory = mapping((path / "source-inventory.yaml").read_bytes())
        commitment = save_snapshot(
            campaign_dir / "generations",
            inventory,
            updated,
            passages,
            decision_state=successor,
        )
        _evidence_bundle(campaign_dir, state, packet["proposal"])
        publish_authority(campaign_dir, _selector(commitment))
    return {"status": "applied", "receipt": receipt}


def answered(campaign_dir: Path, move_id: str, prep_date: str) -> dict:
    prep_date = iso_date(prep_date)
    _, _, records, _, _ = _load(campaign_dir)
    move = next(
        (r["payload"] for r in records if r["id"] == move_id and r["kind"] == "move"),
        None,
    )
    if move is None:
        raise StoryMigrationError(f"Unknown move: {move_id}")
    answer = answer_at(move, prep_date)
    return {
        "move_id": move_id,
        "date": prep_date,
        "answered": answer is not None,
        "answer": answer,
        "state": move["state"],
        "commitment": move["commitment"],
        "firing_evidence": move["firing_evidence"],
    }


def _view_status(output: Path) -> tuple[str | None, bool]:
    try:
        marker = mapping((output / _VIEW_FILE).read_bytes())
        return marker["authority_revision"], all(
            digest((output / name).read_bytes()) == marker["files"][name]
            for name in _VIEW_MEMBERS
        )
    except (OSError, KeyError, StoryMigrationError, TypeError):
        return None, False


def status(campaign_dir: Path, output: Path) -> dict:
    _, _, _, _, state = _load(campaign_dir)
    revision, complete = _view_status(output)
    return {
        "authority_revision": state["revision"],
        "view_revision": revision,
        "receipt_count": len(state["receipts"]),
        "status": "unavailable"
        if not complete
        else "current"
        if revision == state["revision"]
        else "stale",
    }


def rebuild(campaign_dir: Path, output: Path) -> dict:
    try:
        return _rebuild(campaign_dir, output)
    except (OSError, StoryMigrationError) as exc:
        if isinstance(exc, DecisionRefusal) and exc.code == "invalid_authority":
            raise
        observed = status(campaign_dir, output)
        raise DecisionRefusal(
            "render_stale",
            f"Could not rebuild the committed views: {exc}",
            authority_revision=observed["authority_revision"],
            view_revision=observed["view_revision"],
            view_status=observed["status"],
        ) from exc


def _rebuild(campaign_dir: Path, output: Path) -> dict:
    _outside(output, campaign_dir)
    if output.is_symlink():
        raise StoryMigrationError("Choose a regular view directory")
    path, _, records, _, state = _load(campaign_dir)
    if not output.parent.is_dir():
        raise StoryMigrationError("View output parent must exist")
    with TemporaryDirectory(dir=output.parent, prefix=".story-render-") as directory:
        scratch = Path(directory) / "views"
        result = migration.rebuild(path, scratch)
        result["authority_revision"] = state["revision"]
        result["outcomes"] = {
            r["id"]: r["payload"] for r in records if r["kind"] == "outcome"
        }
        data = {name: (scratch / name).read_bytes() for name in _VIEW_MEMBERS}
        data["observations.yaml"] = yaml_bytes(result)
        data[_VIEW_FILE] = yaml_bytes(
            {
                "authority_revision": state["revision"],
                "files": {name: digest(value) for name, value in data.items()},
            }
        )
        if output.exists():
            if not (output / _VIEW_FILE).is_file():
                raise StoryMigrationError("Existing output is not a managed story view")
            with writer_lock(output):
                if _load(campaign_dir)[4]["revision"] != state["revision"]:
                    raise StoryMigrationError(
                        "Rendering became stale. Rebuild against current authority"
                    )
                # The old marker remains until all new files are in place. Its
                # hashes identify interrupted or incomplete replacement.
                for name, value in data.items():
                    _replace_file(output / name, value)
        else:
            with stage_output(output) as staging:
                for name, value in data.items():
                    write_durable(staging / name, value)
    return result
