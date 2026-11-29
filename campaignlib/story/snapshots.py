"""Durable candidate generations and the disposable authority selector."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import os

import yaml

from .records import (
    StoryMigrationError,
    digest,
    fingerprint,
    mapping,
    stable_id,
    validate_records,
)

VERSION = 1
DECISION_VERSION = 2


def yaml_bytes(data: object) -> bytes:
    return yaml.safe_dump(data, sort_keys=True, allow_unicode=True).encode("utf-8")


def _sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_durable(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


@contextmanager
def stage_output(output: Path):
    """Build into a sibling staging directory and publish only complete output."""
    if output.exists() or output.is_symlink():
        raise StoryMigrationError(f"Output must be a new directory: {output}")
    with TemporaryDirectory(prefix=".story-", dir=output.parent) as directory:
        staging = Path(directory) / "ready"
        staging.mkdir()
        yield staging
        sync_tree(staging)
        # Cooperating migration commands serialize publication into this parent.
        with writer_lock(output.parent):
            if output.exists() or output.is_symlink():
                raise StoryMigrationError(f"Output must be a new directory: {output}")
            staging.rename(output)
            _sync_directory(output.parent)


def sync_tree(directory: Path) -> None:
    for root, _, files in os.walk(directory, topdown=False):
        current = Path(root)
        for name in files:
            with (current / name).open("rb") as stream:
                os.fsync(stream.fileno())
        _sync_directory(current)


@contextmanager
def writer_lock(directory: Path):
    import fcntl

    # Lock the directory inode. This creates no lockfile and every cooperating
    # publisher in this directory uses the same inode for its critical section.
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def save_snapshot(
    output: Path,
    report: dict,
    records: list[dict],
    passages: dict[str, bytes],
    *,
    decision_state: dict | None = None,
) -> dict:
    campaign = report["campaign"]
    validate_records(records, campaign)
    expected_passages = {
        record["id"] for record in records if record["kind"] == "passage"
    }
    if set(passages) != expected_passages:
        raise StoryMigrationError(
            "Passage bytes must match the approved passage records"
        )
    files = {
        "records.yaml": yaml_bytes(records),
        "source-inventory.yaml": yaml_bytes(report),
        **{f"passages/{stable_id(key)}.md": value for key, value in passages.items()},
    }
    manifest = {
        "version": VERSION,
        "campaign": campaign,
        "preview_id": report["preview_id"],
        "files": {name: digest(data) for name, data in files.items()},
    }
    if decision_state is not None:
        manifest["version"] = DECISION_VERSION
        manifest["decision_state"] = decision_state
    manifest["snapshot_id"] = fingerprint(manifest)
    if decision_state is not None:
        # New generations live in the store by content ID. A prior interrupted
        # writer may have durably staged the exact same verified generation.
        output = output / manifest["snapshot_id"]
        if output.exists():
            if load_snapshot(output)[0] != manifest:
                raise StoryMigrationError(
                    "Prepared generation does not match its content ID"
                )
            return manifest
    with stage_output(output) as staging:
        for name, data in files.items():
            write_durable(staging / name, data)
        write_durable(staging / "manifest.yaml", yaml_bytes(manifest))
        load_snapshot(staging)
    return manifest


def load_snapshot(root: Path) -> tuple[dict, list[dict], dict[str, bytes]]:
    try:
        manifest = mapping((root / "manifest.yaml").read_bytes())
        identity = manifest.pop("snapshot_id")
        if (
            manifest["version"] not in {VERSION, DECISION_VERSION}
            or fingerprint(manifest) != identity
        ):
            raise StoryMigrationError("Snapshot manifest version or integrity mismatch")
        if manifest["version"] == DECISION_VERSION:
            state = manifest.get("decision_state")
            if not isinstance(state, dict) or set(state) != {
                "revision",
                "receipts",
                "reviewed_bundle_sha256",
            }:
                raise StoryMigrationError("Invalid decision state in generation")
            stable_id(state["revision"])
            if not isinstance(state["receipts"], dict):
                raise StoryMigrationError("Invalid receipt inventory")
        elif "decision_state" in manifest:
            raise StoryMigrationError(
                "Decision state requires the decision generation format"
            )
        campaign = stable_id(manifest["campaign"])
        data = {}
        for name, expected in manifest["files"].items():
            if name not in {"records.yaml", "source-inventory.yaml"}:
                path = Path(name)
                if path.parent != Path("passages") or path.suffix != ".md":
                    raise StoryMigrationError(f"Invalid snapshot path: {name}")
                stable_id(path.stem)
            current = root / name
            if current.is_symlink() or not current.resolve().is_relative_to(
                root.resolve()
            ):
                raise StoryMigrationError(f"Invalid snapshot member: {name}")
            content = current.read_bytes()
            if digest(content) != expected:
                raise StoryMigrationError(f"Snapshot digest mismatch: {name}")
            data[name] = content
        records = yaml.safe_load(data.pop("records.yaml"))
        inventory = mapping(data.pop("source-inventory.yaml"))
        if (
            inventory["preview_id"] != manifest["preview_id"]
            or inventory["campaign"] != campaign
        ):
            raise StoryMigrationError("Snapshot source inventory mismatch")
        validate_records(records, campaign)
        passages = {Path(name).stem: content for name, content in data.items()}
        expected_passages = {
            r["id"]: r["payload"]["sha256"] for r in records if r["kind"] == "passage"
        }
        if {key: digest(value) for key, value in passages.items()} != expected_passages:
            raise StoryMigrationError("Approved passage integrity mismatch")
    except (KeyError, TypeError, AttributeError, OSError, yaml.YAMLError) as exc:
        raise StoryMigrationError(f"Snapshot integrity failure: {exc}") from exc
    manifest["snapshot_id"] = identity
    return manifest, records, passages


def active_authority(root: Path) -> dict:
    try:
        selected = mapping((root / "authority.yaml").read_bytes())
        identity = stable_id(selected["active"])
        if selected["version"] != VERSION:
            raise StoryMigrationError("Unsupported authority selector version")
        generation = root / "generations" / identity
        if selected["kind"] == "records":
            manifest, _, _ = load_snapshot(generation)
            if manifest["snapshot_id"] != identity:
                raise StoryMigrationError("Selected generation identity does not match")
        elif selected["kind"] == "legacy":
            previous = mapping((generation / "legacy.yaml").read_bytes())
            if fingerprint(previous) != identity:
                raise StoryMigrationError(
                    "Retained legacy generation integrity mismatch"
                )
        else:
            raise StoryMigrationError("Unrecognized authority kind")
    except (OSError, KeyError, StoryMigrationError) as exc:
        raise StoryMigrationError(
            f"Authority selector invalid. Use explicit recovery: {exc}"
        ) from exc
    return selected


def publish_authority(root: Path, selected: dict) -> None:
    """Replace the selector after the caller validates and locks the workspace."""
    with TemporaryDirectory(prefix=".authority-", dir=root) as directory:
        temporary = Path(directory) / "authority.yaml"
        write_durable(temporary, yaml_bytes(selected))
        os.replace(temporary, root / "authority.yaml")
        _sync_directory(root)
