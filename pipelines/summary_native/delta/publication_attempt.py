"""Durable, checkout-local attempts and exact receipt verification on recovery."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from campaignlib.util import atomic_write_bytes

from .errors import DeltaRefusal

if TYPE_CHECKING:
    from .publication_remote import PublicationRemote

_SCHEMA = 1
_SHA256 = re.compile(r"[0-9a-f]{64}")
_OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_TRANSITIONS = {
    "prepared": {"submitted", "confirmed", "rejected"},
    "submitted": {"confirmed", "rejected"},
    "rejected": {"confirmed"},
    "confirmed": {"reconciled"},
    "reconciled": set(),
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(payload: dict) -> bytes:
    return (json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _relative_path(path: str) -> bool:
    if not isinstance(path, str) or not path or any(char in path for char in ("\\", "\0", "\n", "\r", "\t")):
        return False
    return (
        not PurePosixPath(path).is_absolute()
        and all(part and part.lower() not in {".", "..", ".git"} for part in path.split("/"))
    )


@dataclass(frozen=True)
class PublicationRequest:
    campaign_id: str
    remote: str
    branch_ref: str
    plan_id: str
    preview_sha256: str
    members: tuple[str, ...]
    endpoint_sha256: str
    campaign_prefix: str = ""

    @classmethod
    def create(
        cls,
        campaign_id: str,
        remote: str,
        branch_ref: str,
        plan_id: str,
        preview_sha256: str,
        members: Iterable[str],
        *,
        endpoint_sha256: str,
        campaign_prefix: str = "",
    ) -> PublicationRequest:
        selection = tuple(members)
        if not selection or any(not isinstance(member, str) or not member.strip() for member in selection):
            raise DeltaRefusal("NPC publication requires an explicit member selection")
        if len(selection) != len(set(selection)):
            raise DeltaRefusal("NPC publication selection contains duplicate members")
        if not _SHA256.fullmatch(preview_sha256) or not _SHA256.fullmatch(endpoint_sha256):
            raise DeltaRefusal("NPC publication request requires valid preview and destination digests")
        if not campaign_id or not remote or not plan_id or not branch_ref.startswith("refs/heads/"):
            raise DeltaRefusal("NPC publication request requires a campaign, destination branch, and plan")
        if campaign_prefix != "" and not _relative_path(campaign_prefix):
            raise DeltaRefusal("NPC publication request has an invalid campaign prefix")
        return cls(
            campaign_id, remote, branch_ref, plan_id, preview_sha256, tuple(sorted(selection)),
            endpoint_sha256, campaign_prefix,
        )

    def record(self) -> dict:
        record = asdict(self)
        if not self.campaign_prefix:
            # Root campaign records predate this field, so retain their exact digest.
            del record["campaign_prefix"]
        return record

    @property
    def request_id(self) -> str:
        return _sha(_json_bytes(self.record()))


def _valid_request_id(request_id: str) -> str:
    if not _SHA256.fullmatch(request_id):
        raise DeltaRefusal("invalid NPC publication request ID")
    return request_id


def manifest_path(request_id: str) -> str:
    return f"docs/summaries/delta/publication/requests/{_valid_request_id(request_id)}.json"


def build_manifest(
    request: PublicationRequest,
    receipts: Mapping[str, tuple[str, bytes]],
    *,
    evidence: Mapping[str, bytes] | None = None,
) -> bytes:
    """Reference ordinary receipts without modifying their on-disk format."""
    if set(receipts) != set(request.members):
        raise DeltaRefusal("NPC publication manifest must cover the exact member selection")
    entries = {member: {"path": path, "sha256": _sha(data)} for member, (path, data) in receipts.items()}
    payload = {
        "schema_version": _SCHEMA,
        "request_id": request.request_id,
        "request": request.record(),
        "receipts": entries,
    }
    if evidence:
        if not all(_relative_path(path) for path in evidence):
            raise DeltaRefusal("NPC publication manifest contains an invalid evidence path")
        payload["evidence"] = {path: _sha(data) for path, data in evidence.items()}
    manifest = _json_bytes(payload)
    _manifest_entries(request, manifest)
    return manifest


def _manifest_entries(request: PublicationRequest, data: bytes) -> dict[str, dict[str, str]]:
    try:
        manifest = json.loads(data)
        entries = manifest["receipts"]
        if (
            manifest["schema_version"] != _SCHEMA
            or manifest["request_id"] != request.request_id
            or _json_bytes(manifest["request"]) != _json_bytes(request.record())
            or set(entries) != set(request.members)
        ):
            raise ValueError
        paths = set()
        for entry in entries.values():
            path = entry["path"]
            if (
                not _relative_path(path)
                or path == manifest_path(request.request_id)
                or path in paths
                or not _SHA256.fullmatch(entry["sha256"])
            ):
                raise ValueError
            paths.add(path)
        return entries
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DeltaRefusal("invalid NPC publication request manifest") from exc


@dataclass(frozen=True)
class PublicationAttempt:
    request: PublicationRequest
    expected_head: str
    candidate_oid: str
    manifest_bytes: bytes
    preimages: dict[str, str | None]
    status: str = "prepared"
    remote_revision: str | None = None


class AttemptJournal:
    """Keep attempt records for one campaign in this worktree's Git directory.

    A caller holds the request lock across read, prepare, push and confirmation.
    Each record replacement is durable before the caller can send the candidate.
    """

    def __init__(self, campaign_root: Path | str, *, campaign_id: str | None = None) -> None:
        from .publication_remote import campaign_prefix, journal_git_dir

        self._root = Path(campaign_root).resolve()
        self._campaign_id = campaign_id
        self._campaign_prefix = campaign_prefix(self._root)
        base = journal_git_dir(self._root) / "npc-publication"
        self._directories = [base]
        if self._campaign_prefix:
            campaigns = base / "campaigns"
            self._directories.extend([campaigns, campaigns / _sha(os.fsencode(self._campaign_prefix))])
        self._dir = self._directories[-1]

    def _belongs(self, request: PublicationRequest) -> bool:
        return request.campaign_prefix == self._campaign_prefix and (
            self._campaign_id is None or request.campaign_id == self._campaign_id
        )

    def _check_directories(self) -> None:
        if any(directory.is_symlink() for directory in self._directories):
            raise DeltaRefusal("NPC publication journal must use regular local directories")

    def _journal_path(self, request_id: str, suffix: str = ".json") -> Path:
        path = self._dir / f"{_valid_request_id(request_id)}{suffix}"
        self._check_directories()
        if path.is_symlink():
            raise DeltaRefusal("NPC publication journal must use regular local files")
        return path

    @contextmanager
    def lock(self, request_id: str) -> Iterator[None]:
        path = self._journal_path(request_id, ".lock")
        try:
            for directory in self._directories:
                directory.mkdir(mode=0o700, exist_ok=True)
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        except OSError as exc:
            raise DeltaRefusal(f"cannot lock NPC publication request {request_id}") from exc
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise DeltaRefusal("NPC publication journal lock must be a regular local file")
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def _load(self, request_id: str) -> tuple[PublicationRequest | None, list[dict]]:
        try:
            path = self._journal_path(request_id)
            # Atomic replacement makes unlocked status reads safe.
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise DeltaRefusal("NPC publication journal must use regular local files")
                record = json.load(handle)
        except FileNotFoundError:
            return None, []
        except (OSError, ValueError) as exc:
            raise DeltaRefusal(f"cannot read NPC publication journal for {request_id}") from exc
        try:
            request = PublicationRequest.create(**record["request"])
            attempts = record["attempts"]
            if record["schema_version"] != _SCHEMA or request.request_id != request_id or not attempts:
                raise ValueError
            if not self._belongs(request):
                return None, []
            return request, attempts
        except (ValueError, KeyError, TypeError) as exc:
            raise DeltaRefusal(f"invalid NPC publication journal for {request_id}") from exc

    @staticmethod
    def _decode(request: PublicationRequest, entry: dict) -> PublicationAttempt:
        try:
            attempt = PublicationAttempt(request=request, **{
                **entry,
                "manifest_bytes": entry["manifest_bytes"].encode("utf-8"),
            })
            _validate_attempt(attempt)
            return attempt
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise DeltaRefusal(f"invalid NPC publication attempt for {request.request_id}") from exc

    def read(self, request_id: str) -> PublicationAttempt | None:
        request, entries = self._load(request_id)
        return self._decode(request, entries[-1]) if request is not None else None

    def pending(self) -> list[PublicationAttempt]:
        return [attempt for attempt in self.records() if attempt.status not in {"rejected", "reconciled"}]

    def records(self) -> list[PublicationAttempt]:
        self._check_directories()
        attempts = (self.read(path.stem) for path in sorted(self._dir.glob("*.json")))
        return [attempt for attempt in attempts if attempt]

    def _write(self, attempt: PublicationAttempt, entries: list[dict], *, append: bool) -> None:
        _validate_attempt(attempt)
        row = {key: value for key, value in asdict(attempt).items() if key != "request"}
        row["manifest_bytes"] = attempt.manifest_bytes.decode("utf-8")
        atomic_write_bytes(self._journal_path(attempt.request.request_id), _json_bytes({
            "schema_version": _SCHEMA,
            "request": attempt.request.record(),
            "attempts": [*(entries if append else entries[:-1]), row],
        }))

    def prepare(
        self,
        request: PublicationRequest,
        expected_head: str,
        candidate_oid: str,
        manifest_bytes: bytes,
        preimages: Mapping[str, str | None],
    ) -> PublicationAttempt:
        from .publication_remote import pin_candidate

        if not self._belongs(request):
            raise DeltaRefusal("NPC publication attempt belongs to a different campaign")
        attempt = PublicationAttempt(request, expected_head, candidate_oid, manifest_bytes, dict(preimages))
        _validate_attempt(attempt)
        existing_request, entries = self._load(request.request_id)
        prior = self._decode(existing_request, entries[-1]) if existing_request is not None else None
        if prior == attempt:
            return prior
        if prior is not None and prior.status not in {"prepared", "rejected"}:
            raise DeltaRefusal("NPC publication attempt already submitted; resolve it before preparing a new candidate")
        pin_candidate(self._root, request.request_id, candidate_oid)
        self._write(attempt, entries, append=prior is None or prior.status == "rejected")
        return attempt

    def transition(
        self, attempt: PublicationAttempt, status: str, *, remote_revision: str | None = None
    ) -> PublicationAttempt:
        request, entries = self._load(attempt.request.request_id)
        if request is None or self._decode(request, entries[-1]) != attempt:
            raise DeltaRefusal("NPC publication attempt changed; reload it before updating the journal")
        if status not in _TRANSITIONS[attempt.status]:
            raise DeltaRefusal(f"invalid NPC publication transition from {attempt.status} to {status}")
        updated = replace(attempt, status=status, remote_revision=remote_revision or attempt.remote_revision)
        self._write(updated, entries, append=False)
        return updated


def _validate_attempt(attempt: PublicationAttempt) -> None:
    if (
        not _OID.fullmatch(attempt.expected_head)
        or not _OID.fullmatch(attempt.candidate_oid)
        or len(attempt.expected_head) != len(attempt.candidate_oid)
        or attempt.expected_head == attempt.candidate_oid
        or attempt.status not in _TRANSITIONS
    ):
        raise DeltaRefusal("invalid NPC publication attempt")
    confirmed = attempt.status in {"confirmed", "reconciled"}
    if attempt.remote_revision != (attempt.candidate_oid if confirmed else None):
        raise DeltaRefusal("invalid NPC publication confirmation revision")
    receipts = _manifest_entries(attempt.request, attempt.manifest_bytes)
    if any(
        not _relative_path(path) or (sha is not None and not _SHA256.fullmatch(sha))
        for path, sha in attempt.preimages.items()
    ) or any(entry["path"] not in attempt.preimages for entry in receipts.values()):
        raise DeltaRefusal("invalid NPC publication reconciliation preimages")


@dataclass(frozen=True)
class RecoveryResult:
    status: str
    remote_revision: str | None = None
    observed_head: str | None = None
    receipt_refs: dict[str, str] = field(default_factory=dict)
    receipt_bytes: dict[str, bytes] = field(default_factory=dict)


def recover_attempt(attempt: PublicationAttempt, remote: PublicationRemote) -> RecoveryResult:
    """Prove the journaled candidate is on the designated branch and verify its receipt bytes."""
    from .publication_remote import PublicationRemoteError

    request, destination = attempt.request, remote.destination
    if (
        request.campaign_id != destination.campaign_id
        or request.remote != destination.remote_alias
        or request.branch_ref != destination.branch_ref
        or request.endpoint_sha256 != destination.endpoint_sha256
        or request.campaign_prefix != destination.campaign_prefix
    ):
        raise DeltaRefusal("NPC publication request destination changed; restore the original destination to recover it")
    head = None
    try:
        head = remote.fetch_head()
        remote.verify_designation_at(head)
        accepted = head == attempt.candidate_oid or remote.is_ancestor(attempt.candidate_oid, head)
        if not accepted and remote.is_shallow():
            head = remote.fetch_head(deepen=True)
            remote.verify_designation_at(head)
            accepted = head == attempt.candidate_oid or remote.is_ancestor(attempt.candidate_oid, head)
        if accepted:
            manifest = remote.read_at(attempt.candidate_oid, manifest_path(request.request_id))
            if manifest == attempt.manifest_bytes:
                entries = _manifest_entries(request, manifest)
                refs = {member: entry["path"] for member, entry in entries.items()}
                receipts = {member: remote.read_at(attempt.candidate_oid, path) for member, path in refs.items()}
                if all(data is not None and _sha(data) == entries[member]["sha256"] for member, data in receipts.items()):
                    return RecoveryResult("confirmed", attempt.candidate_oid, head, refs, receipts)
        elif attempt.status not in {"confirmed", "reconciled"} and not remote.is_shallow():
            if head == attempt.expected_head:
                return RecoveryResult(
                    "rejected" if attempt.status == "rejected" else "retryable", observed_head=head
                )
            if remote.is_ancestor(attempt.expected_head, head):
                return RecoveryResult("retryable", observed_head=head)
    except (PublicationRemoteError, OSError):
        pass
    return RecoveryResult("unconfirmed", observed_head=head)
