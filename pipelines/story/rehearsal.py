"""Exercise publication and recovery in a newly created disposable workspace."""

from __future__ import annotations

from pathlib import Path

from campaignlib.story.records import StoryMigrationError, digest, fingerprint, mapping
from campaignlib.story.snapshots import (
    VERSION,
    active_authority,
    load_snapshot,
    publish_authority,
    stage_output,
    sync_tree,
    write_durable,
    writer_lock,
    yaml_bytes,
)


class _Interrupted(Exception):
    pass


def _switch(
    root: Path, previous: dict, target: dict, baseline_digest: str, interrupt: str = ""
) -> None:
    with writer_lock(root):
        if active_authority(root) != previous:
            raise StoryMigrationError("Stale active authority")
        if digest((root / "legacy-source.yaml").read_bytes()) != baseline_digest:
            raise StoryMigrationError("Stale rehearsal input")
        if target["kind"] == "records":
            manifest, _, _ = load_snapshot(root / "generations" / target["active"])
            if manifest["snapshot_id"] != target["active"]:
                raise StoryMigrationError("Invalid target snapshot")
        else:
            legacy = mapping(
                (root / "generations" / target["active"] / "legacy.yaml").read_bytes()
            )
            if fingerprint(legacy) != target["active"]:
                raise StoryMigrationError("Invalid target legacy snapshot")
        if interrupt == "before":
            raise _Interrupted
        publish_authority(root, target)
        if interrupt == "after":
            raise _Interrupted


def _refusal(operation, message: str) -> bool:
    try:
        operation()
    except StoryMigrationError as exc:
        if message in str(exc):
            return True
        raise
    raise StoryMigrationError(f"Rehearsal did not refuse {message}")


def run_rehearsal(sandbox: Path, snapshot: Path) -> dict:
    if sandbox.resolve().is_relative_to(snapshot.resolve()):
        raise StoryMigrationError(
            "Choose a new disposable directory outside the candidate"
        )
    manifest, _, _ = load_snapshot(snapshot)
    inventory = mapping((snapshot / "source-inventory.yaml").read_bytes())
    legacy = {
        "campaign": manifest["campaign"],
        "preview_id": manifest["preview_id"],
        "observations": [
            {
                "path": item["path"],
                "sha256": item.get("source_sha256"),
                "matches": item["matches"],
            }
            for item in inventory["observations"]
        ],
    }
    previous = {"version": VERSION, "kind": "legacy", "active": fingerprint(legacy)}
    candidate = {
        "version": VERSION,
        "kind": "records",
        "active": manifest["snapshot_id"],
    }
    with stage_output(sandbox) as root:
        generations = root / "generations"
        old_dir = generations / previous["active"]
        old_dir.mkdir(parents=True)
        original = yaml_bytes(legacy)
        (old_dir / "legacy.yaml").write_bytes(original)
        retained = generations / candidate["active"]
        for name in ["manifest.yaml", *manifest["files"]]:
            write_durable(retained / name, (snapshot / name).read_bytes())
        load_snapshot(retained)
        source = root / "legacy-source.yaml"
        source.write_bytes(original)
        baseline_digest = digest(original)
        sync_tree(root)
        publish_authority(root, previous)

        source.write_bytes(original + b"\n# simulated source drift\n")
        stale_input = _refusal(
            lambda: _switch(root, previous, candidate, baseline_digest),
            "Stale rehearsal input",
        )
        source.write_bytes(original)
        try:
            _switch(root, previous, candidate, baseline_digest, "before")
        except _Interrupted:
            before_publish = active_authority(root)["active"]
        try:
            _switch(root, previous, candidate, baseline_digest, "after")
        except _Interrupted:
            after_publish = active_authority(root)["active"]
        activated = active_authority(root)["active"]
        stale_authority = _refusal(
            lambda: _switch(root, previous, candidate, baseline_digest),
            "Stale active authority",
        )
        # Use an explicit recovery action after observing corruption. A reader
        # never chooses the historical authority by itself.
        publish_authority(
            root, {"version": VERSION, "kind": "invalid", "active": "invalid"}
        )
        corrupt_selector = _refusal(
            lambda: active_authority(root), "Use explicit recovery"
        )
        publish_authority(root, candidate)
        _switch(root, candidate, previous, baseline_digest)
        restored = active_authority(root)["active"]
        retained_candidate = (
            load_snapshot(retained)[0]["snapshot_id"] == candidate["active"]
        )
        result = {
            "previous": previous["active"],
            "candidate": candidate["active"],
            "before_publish": before_publish,
            "after_publish": after_publish,
            "activated": activated,
            "restored": restored,
            "retained_candidate": retained_candidate,
            "stale_input_refused": stale_input,
            "stale_authority_refused": stale_authority,
            "corrupt_selector_refused": corrupt_selector,
            "disposable": True,
        }
        (root / "rehearsal.yaml").write_bytes(yaml_bytes(result))
    return result
