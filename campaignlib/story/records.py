"""Small record vocabulary for selected story migration inputs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from hashlib import sha256
import json
import re

import yaml


class StoryMigrationError(ValueError):
    """An input or authority state failed an explicit migration check."""


class RecordKind(str, Enum):
    MOVE = "move"
    RULING = "ruling"
    VIEW = "view"
    CLOCK = "clock"
    CALENDAR = "calendar"
    KNOWLEDGE = "knowledge"
    EVIDENCE = "evidence"
    OUTCOME = "outcome"
    REVIEW = "review"
    PASSAGE = "passage"


def stable_id(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value
    ):
        raise StoryMigrationError(f"Invalid stable identifier: {value!r}")
    return value


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def fingerprint(data: object) -> str:
    try:
        return digest(
            json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
        )
    except (TypeError, UnicodeError, ValueError) as exc:
        raise StoryMigrationError("Expected text and plain structured values") from exc


def mapping(data: bytes | str) -> dict:
    try:
        loaded = yaml.safe_load(data)
    except yaml.YAMLError as exc:
        raise StoryMigrationError(f"Invalid YAML: {exc}") from exc
    if not isinstance(loaded, dict) or any(not isinstance(key, str) for key in loaded):
        raise StoryMigrationError("Expected a YAML mapping with text keys")
    return loaded


@dataclass(frozen=True)
class StoryRecord:
    campaign: str
    id: str
    kind: RecordKind
    source: dict
    payload: dict
    dependencies: tuple[str, ...]

    def encode(self) -> dict:
        stable_id(self.campaign)
        stable_id(self.id)
        for dependency in self.dependencies:
            stable_id(dependency)
        if len(set(self.dependencies)) != len(self.dependencies):
            raise StoryMigrationError(f"{self.id}: duplicate dependencies")
        data = asdict(self)
        data["kind"] = self.kind.value
        data["dependencies"] = list(self.dependencies)
        data["revision"] = fingerprint(data)
        return data


def validate_records(records: list[dict], campaign: str) -> None:
    if not isinstance(records, list) or not records:
        raise StoryMigrationError("A generation requires records")
    by_id = {}
    for record in records:
        if not isinstance(record, dict) or set(record) != {
            "campaign",
            "id",
            "kind",
            "source",
            "payload",
            "dependencies",
            "revision",
        }:
            raise StoryMigrationError("Invalid record shape")
        identity = stable_id(record["id"])
        if record["campaign"] != campaign or identity in by_id:
            raise StoryMigrationError(f"{identity}: duplicate or foreign record")
        try:
            if not isinstance(record["dependencies"], list):
                raise StoryMigrationError(f"{identity}: dependencies must be a list")
            expected = StoryRecord(
                campaign,
                identity,
                RecordKind(record["kind"]),
                record["source"],
                record["payload"],
                tuple(record["dependencies"]),
            ).encode()
        except (TypeError, ValueError) as exc:
            raise StoryMigrationError(f"{identity}: malformed record: {exc}") from exc
        if expected != record:
            raise StoryMigrationError(f"{identity}: record revision mismatch")
        if not isinstance(record["source"], dict) or not isinstance(
            record["payload"], dict
        ):
            raise StoryMigrationError(f"{identity}: invalid evidence or payload")
        payload = record["payload"]
        if record["kind"] == "ruling" and payload.get("value") not in (
            "retreat",
            "undying_temple",
        ):
            raise StoryMigrationError(f"{identity}: invalid heist ruling value")
        if record["kind"] == "passage":
            against = payload.get("approved_against")
            sha = payload.get("sha256")
            approval = payload.get("approval")
            if (
                not isinstance(against, dict)
                or set(against) != set(record["dependencies"])
                or any(
                    value not in ("retreat", "undying_temple")
                    for value in against.values()
                )
                or not isinstance(sha, str)
                or not re.fullmatch(r"[a-f0-9]{64}", sha)
                or not isinstance(approval, str)
                or not approval.strip()
            ):
                raise StoryMigrationError(
                    f"{identity}: invalid passage approval or dependencies"
                )
        if record["kind"] == "move" and (
            not isinstance(payload.get("state"), str)
            or not isinstance(payload.get("commitment"), str)
            or "prep_answer" not in payload
            or "firing_evidence" not in payload
        ):
            raise StoryMigrationError(f"{identity}: incomplete move observation")
        by_id[identity] = record
    for record in records:
        for target in record["dependencies"]:
            if target not in by_id or target == record["id"]:
                raise StoryMigrationError(
                    f"{record['id']}: missing or invalid dependency {target}"
                )
            if (
                record["kind"] in {"passage", "view"}
                and by_id[target]["kind"] != "ruling"
            ):
                raise StoryMigrationError(
                    f"{record['id']}: incompatible ruling dependency {target}"
                )
        if record["kind"] == "view" and len(record["dependencies"]) != 1:
            raise StoryMigrationError(
                f"{record['id']}: a view requires one ruling dependency"
            )
