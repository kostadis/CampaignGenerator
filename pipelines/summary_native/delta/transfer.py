"""Verified canonical -> worktree/artifact transfer (T080, FR-022, #598).

The review store refuses a campaign whose ``docs/reviews/campaign.json`` names another root
(``REVIEW_CAMPAIGN_MOVED``). A transfer is made usable by a paired proof:
- ``docs/summaries/delta/transfer/binding-<n>.json`` in the worktree, and
- a matching canonical-side counter-record grant at
  ``<canonical>/docs/summaries/delta/transfer/grants/<sha256(worktree_root)[:16]>.json``.

Review storage revalidates both sides before accepting a moved root, so a standalone copy cannot
self-forge a valid transfer binding. Nothing here writes ``campaign.json``; identity bytes are
read only. No model call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from .errors import EXIT_REFUSAL, EXIT_STALE, DeltaRefusal
from .plan import DELTA_ROOT_REL
from .records_io import read_json, write_json

TRANSFER_REL = f"{DELTA_ROOT_REL}/transfer"
IDENTITY_REL = "docs/reviews/campaign.json"
BINDING_VERSION = 1
_BINDING_KEYS = frozenset({
    "version", "campaign_id", "canonical_root", "worktree_root", "identity_sha256", "record_sha256",
})
_BINDING_RE = re.compile(r"^binding-(\d+)\.json$")
_REVIEW_PROOF: ContextVar[tuple[Path, str] | None] = ContextVar("npc_publication_review_proof", default=None)


class CanonicalUnavailable(DeltaRefusal):
    """The original checkout cannot be reached to establish transfer proof."""


class UnboundTransfer(DeltaRefusal):
    """This checkout has no local transfer binding."""


@dataclass(frozen=True)
class TransferVerification:
    campaign_id: str
    canonical_root: str
    worktree_root: str
    identity_sha256: str
    plans_checked: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {"campaign_id": self.campaign_id, "canonical_root": self.canonical_root,
                "worktree_root": self.worktree_root, "identity_sha256": self.identity_sha256,
                "plans_checked": list(self.plans_checked)}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_identity(root: Path, label: str) -> tuple[str, str, str]:
    """(campaign_id, canonical_root, sha256-of-bytes) read directly; the moved-guard is not consulted."""
    path = Path(root) / IDENTITY_REL
    if path.is_symlink() or not path.is_file():
        raise DeltaRefusal(f"the {label} has no campaign identity ({IDENTITY_REL}); initialise it with "
                           "`summary_native review init` in the canonical campaign", EXIT_REFUSAL)
    raw_bytes = path.read_bytes()
    try:
        raw = json.loads(raw_bytes)
        if not isinstance(raw, dict) or set(raw) != {"version", "campaign_id", "canonical_root"} or raw["version"] != 1:
            raise ValueError("unsupported identity fields")
        cid = str(uuid.UUID(raw["campaign_id"]))
        croot = raw["canonical_root"]
        if not isinstance(croot, str):
            raise ValueError("canonical_root")
    except (ValueError, TypeError, KeyError) as exc:
        raise DeltaRefusal(f"the {label}'s campaign identity is unreadable ({exc})", EXIT_REFUSAL) from exc
    return cid, croot, _sha(raw_bytes)


def _canonical_identity(canonical_dir: Path) -> tuple[str, str, str]:
    try:
        if not canonical_dir.is_dir() or not os.access(canonical_dir, os.R_OK | os.X_OK):
            raise CanonicalUnavailable(f"the canonical campaign root is inaccessible: {canonical_dir}")
    except OSError as exc:
        raise CanonicalUnavailable(f"the canonical campaign root is inaccessible: {canonical_dir}") from exc
    cid, croot, digest = _read_identity(canonical_dir, "canonical campaign")
    if croot != str(Path(canonical_dir).resolve()):
        raise DeltaRefusal(f"{canonical_dir} is not the canonical campaign: its identity names {croot}", EXIT_REFUSAL)
    return cid, croot, digest


def _plan_identities(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    pdir = Path(root) / DELTA_ROOT_REL / "plans"
    for p in sorted(pdir.glob("*.json")) if pdir.is_dir() else []:
        try:
            out[p.stem] = str(read_json(p).get("campaign_identity", ""))
        except (OSError, ValueError):
            raise DeltaRefusal(f"plan record {p} is unreadable; cannot verify the transfer", EXIT_REFUSAL)
    return out


def verify(canonical_dir: Path | str, worktree_dir: Path | str) -> TransferVerification:
    canonical, worktree = Path(canonical_dir).resolve(), Path(worktree_dir).resolve()
    if canonical == worktree:
        raise DeltaRefusal("the worktree is the canonical campaign; there is nothing to transfer", EXIT_REFUSAL)
    cid, croot, digest = _canonical_identity(canonical)
    wid, wroot, wdigest = _read_identity(worktree, "worktree")
    if wid != cid or wroot != croot or wdigest != digest:
        raise DeltaRefusal(
            f"unverified transfer: the worktree's campaign identity ({wid}, root {wroot}) is not the canonical "
            f"campaign's ({cid}, root {croot})", EXIT_REFUSAL)
    plans = _check_plan_identities(worktree, cid)
    return TransferVerification(cid, croot, str(worktree), digest, tuple(sorted(plans)))


def _check_plan_identities(worktree: Path, campaign_id: str) -> dict[str, str]:
    plans = _plan_identities(worktree)
    bad = sorted(pid for pid, ident in plans.items() if ident != campaign_id)
    if bad:
        raise DeltaRefusal(f"unverified transfer: plan(s) {', '.join(bad)} carry a different campaign identity "
                           f"than the canonical campaign {campaign_id}", EXIT_REFUSAL)
    return plans


def transfer_dir(worktree_dir: Path | str) -> Path:
    return Path(worktree_dir).resolve() / TRANSFER_REL


def grant_path(canonical_dir: Path | str, worktree_dir: Path | str) -> Path:
    """Canonical-side counter-record path authorizing ``worktree_dir`` (#598)."""
    canonical = Path(canonical_dir).resolve()
    worktree = Path(worktree_dir).resolve()
    key = _sha(str(worktree).encode("utf-8"))[:16]
    return canonical / TRANSFER_REL / "grants" / f"{key}.json"


def _grant_record(v: TransferVerification, binding_file: str, record_sha256: str) -> dict:
    return {
        "version": BINDING_VERSION,
        "campaign_id": v.campaign_id,
        "canonical_root": v.canonical_root,
        "worktree_root": v.worktree_root,
        "identity_sha256": v.identity_sha256,
        "binding_file": binding_file,
        "record_sha256": record_sha256,
    }


def _record_digest(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k != "record_sha256"}
    return _sha(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def _binding_files(worktree: Path) -> list[tuple[int, Path]]:
    d = transfer_dir(worktree)
    found = [(int(m.group(1)), p) for p in d.glob("binding-*.json") if (m := _BINDING_RE.match(p.name))] if d.is_dir() else []
    return sorted(found)


def _reject_symlinks(root: Path, path: Path, label: str) -> None:
    """Refuse if ``path`` or any ancestor below ``root`` is a symlink."""
    cur = root
    for part in path.relative_to(root).parts:
        cur = cur / part
        if cur.is_symlink():
            raise DeltaRefusal(f"{label} cannot be or traverse a symlink: {cur}", EXIT_REFUSAL)


def _bind_command(worktree: Path, canonical: Path) -> str:
    return (
        f"summary_native delta transfer bind --campaign-dir {shlex.quote(str(worktree))} "
        f"--canonical {shlex.quote(str(canonical))}"
    )


def _write_canonical_grant(canonical: Path, worktree: Path, grant: dict) -> Path:
    path = grant_path(canonical, worktree)
    _reject_symlinks(canonical, path, "canonical transfer grant path")
    try:
        if path.is_file() and read_json(path) == grant:
            return path
    except (OSError, ValueError):
        pass
    try:
        return write_json(path, grant)
    except OSError as exc:
        raise DeltaRefusal(f"cannot write canonical transfer grant {path}: {exc}", EXIT_REFUSAL) from exc


def _verify_canonical_grant(canonical: Path, worktree: Path, binding_file: str, rec: dict) -> None:
    path = grant_path(canonical, worktree)
    _reject_symlinks(canonical, path, "canonical transfer grant")
    cmd = _bind_command(worktree, canonical)
    if not path.is_file():
        raise DeltaRefusal(
            f"no canonical transfer grant for {worktree}; run `{cmd}`",
            EXIT_REFUSAL,
        )
    try:
        grant = read_json(path)
    except (OSError, ValueError) as exc:
        raise DeltaRefusal(f"canonical transfer grant is unreadable ({exc})", EXIT_REFUSAL) from exc
    expected = {
        "version": BINDING_VERSION,
        "campaign_id": rec["campaign_id"],
        "canonical_root": rec["canonical_root"],
        "worktree_root": rec["worktree_root"],
        "identity_sha256": rec["identity_sha256"],
        "binding_file": binding_file,
        "record_sha256": rec["record_sha256"],
    }
    if not isinstance(grant, dict) or grant != expected:
        raise DeltaRefusal(
            f"the worktree transfer binding does not match the canonical transfer grant; re-run `{cmd}`",
            EXIT_REFUSAL,
        )


def _matches_latest_binding(worktree: Path, p: Path, v: TransferVerification) -> dict | None:
    """Return the parsed record if ``p`` is a valid, non-symlinked binding matching ``v``, else None."""
    try:
        _reject_symlinks(worktree, p, "worktree transfer binding")
        rec = read_json(p)
    except (DeltaRefusal, OSError, ValueError):
        return None
    if not isinstance(rec, dict) or set(rec) != _BINDING_KEYS:
        return None
    if type(rec.get("version")) is not int or rec["version"] != BINDING_VERSION:
        return None
    if (rec["campaign_id"], rec["canonical_root"], rec["worktree_root"], rec["identity_sha256"]) != (
        v.campaign_id, v.canonical_root, v.worktree_root, v.identity_sha256
    ):
        return None
    if rec["record_sha256"] != _record_digest(rec):
        return None
    return rec


def bind(canonical_dir: Path | str, worktree_dir: Path | str) -> Path:
    """Verify, write ``binding-<n>.json`` in the worktree, and record the matching canonical grant.

    Validates and writes the canonical grant before mutating the worktree so a canonical refusal
    never leaves an orphaned ``binding-<n>.json`` behind. Never writes ``campaign.json`` in either
    checkout.
    """
    v = verify(canonical_dir, worktree_dir)
    canonical, worktree = Path(canonical_dir).resolve(), Path(worktree_dir).resolve()
    existing = _binding_files(worktree)
    # Only reuse the LATEST binding file (existing[-1]), because bound_identity() reads files[-1].
    if existing:
        latest_path = existing[-1][1]
        matched = _matches_latest_binding(worktree, latest_path, v)
        if matched is not None:
            _write_canonical_grant(canonical, worktree, _grant_record(v, latest_path.name, matched["record_sha256"]))
            return latest_path
    n = (existing[-1][0] + 1) if existing else 1
    target_path = transfer_dir(worktree) / f"binding-{n}.json"
    _reject_symlinks(worktree, target_path, "worktree transfer binding path")
    rec = {"version": BINDING_VERSION, "campaign_id": v.campaign_id, "canonical_root": v.canonical_root,
           "worktree_root": v.worktree_root, "identity_sha256": v.identity_sha256}
    rec["record_sha256"] = _record_digest(rec)
    _write_canonical_grant(canonical, worktree, _grant_record(v, target_path.name, rec["record_sha256"]))
    try:
        return write_json(target_path, rec)
    except OSError as exc:
        raise DeltaRefusal(f"cannot write worktree transfer binding {target_path}: {exc}", EXIT_REFUSAL) from exc


def bound_identity(worktree_dir: Path | str) -> str:
    """The canonical campaign id a worktree is verifiably bound to; refuses when unbound or tampered.

    Tampered or foreign binding: exit 1.  The identity file changed since binding: exit 3 (stale).
    """
    worktree = Path(worktree_dir).resolve()
    files = _binding_files(worktree)
    if not files:
        raise UnboundTransfer(f"{worktree} is not bound to a canonical campaign; run `summary_native delta transfer bind "
                           "--canonical DIR`", EXIT_REFUSAL)
    binding_path = files[-1][1]
    _reject_symlinks(worktree, binding_path, "worktree transfer binding")
    try:
        rec = read_json(binding_path)
    except (OSError, ValueError) as exc:
        raise DeltaRefusal(f"binding record is unreadable ({exc})", EXIT_REFUSAL) from exc
    if not isinstance(rec, dict) or rec.get("record_sha256") != _record_digest(rec) or rec.get("version") != BINDING_VERSION:
        raise DeltaRefusal("the transfer binding record was altered after it was written; re-run `delta transfer bind`",
                           EXIT_REFUSAL)
    if rec.get("worktree_root") != str(worktree):
        raise DeltaRefusal(f"the binding was made for {rec.get('worktree_root')}, not {worktree}", EXIT_REFUSAL)
    cid, croot, digest = _read_identity(worktree, "worktree")
    if digest != rec["identity_sha256"] or cid != rec["campaign_id"]:
        raise DeltaRefusal("the campaign identity changed since the transfer was bound; re-verify with "
                           "`delta transfer verify --canonical DIR`", EXIT_STALE)
    proof = verify(rec["canonical_root"], worktree)
    if croot != rec["canonical_root"] or proof.campaign_id != cid:
        raise DeltaRefusal("the transfer no longer matches the canonical campaign", EXIT_REFUSAL)
    _verify_canonical_grant(Path(rec["canonical_root"]), worktree, binding_path.name, rec)
    return cid


def npc_review_identity(worktree_dir: Path | str) -> str:
    """Use the designated branch when a valid local transfer cannot reach the original."""
    from .publication_remote import DESTINATION_REL, PublicationRemote

    worktree = Path(worktree_dir).resolve()
    proof = _REVIEW_PROOF.get()
    if proof is not None and proof[0] == worktree:
        return proof[1]
    try:
        return bound_identity(worktree)
    except (CanonicalUnavailable, UnboundTransfer) as exc:
        if not (worktree / DESTINATION_REL).exists():
            raise
        campaign_id, canonical, _ = _read_identity(worktree, "worktree")
        if isinstance(exc, UnboundTransfer):
            try:
                verify(canonical, worktree)
            except CanonicalUnavailable:
                pass
    remote = PublicationRemote.load(worktree)
    head = remote.fetch_head()
    remote.verify_designation_at(head)
    _verify_review_baseline(remote, head)
    _check_plan_identities(worktree, campaign_id)
    return campaign_id


def _verify_review_baseline(remote, head: str) -> None:
    """A checkout may still hold a valid earlier baseline on the designated branch."""
    from .publication_attempt import AttemptJournal
    from .publication_remote import PublicationRemoteError

    try:
        remote.verify_local_baseline(head)
    except PublicationRemoteError as mismatch:
        journal = AttemptJournal(remote.campaign_root, campaign_id=remote.destination.campaign_id)
        revisions = {remote.local_head()}
        revisions.update(
            attempt.remote_revision for attempt in journal.records()
            if attempt.remote_revision and attempt.request.endpoint_sha256 == remote.destination.endpoint_sha256
            and attempt.request.branch_ref == remote.destination.branch_ref
        )
        for previous in sorted(revisions - {head}):
            if remote.is_ancestor(previous, head):
                try:
                    remote.verify_local_baseline(previous)
                except PublicationRemoteError:
                    continue
                return
        raise mismatch


@contextmanager
def verified_npc_review_identity(root: Path, remote, head: str):
    """Scope an authenticated read to this confirmation's immutable branch revision."""
    campaign_id, canonical, _ = _read_identity(root, "worktree")
    if campaign_id != remote.destination.campaign_id:
        raise DeltaRefusal("the local campaign identity differs from the publication branch")
    if Path(canonical).resolve() != root:
        try:
            bound_identity(root)
        except UnboundTransfer:
            try:
                verify(canonical, root)
            except CanonicalUnavailable:
                pass
        except CanonicalUnavailable:
            pass
        _verify_review_baseline(remote, head)
        _check_plan_identities(root, campaign_id)
    token = _REVIEW_PROOF.set((root, campaign_id))
    try:
        yield
    finally:
        _REVIEW_PROOF.reset(token)
