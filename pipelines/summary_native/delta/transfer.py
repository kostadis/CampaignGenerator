"""Verified canonical -> worktree/artifact transfer (T080, FR-022).

The review store refuses a campaign whose ``docs/reviews/campaign.json`` names another root
(``REVIEW_CAMPAIGN_MOVED``). A transfer is made usable by a
*separate* binding record, written in the worktree, that says "this copy was verified to carry the
canonical campaign's identity". Review storage revalidates this proof before accepting
a moved root. Nothing here writes ``campaign.json``; identity bytes are read only. No model call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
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


def _write_canonical_grant(canonical: Path, worktree: Path, grant: dict) -> None:
    path = grant_path(canonical, worktree)
    if path.parent.is_symlink() or path.is_symlink():
        raise DeltaRefusal(f"canonical transfer grant path cannot be a symlink: {path}", EXIT_REFUSAL)
    try:
        if path.is_file() and read_json(path) == grant:
            return
    except (OSError, ValueError):
        pass
    write_json(path, grant)


def _verify_canonical_grant(canonical: Path, worktree: Path, binding_file: str, rec: dict) -> None:
    path = grant_path(canonical, worktree)
    if path.parent.is_symlink() or path.is_symlink():
        raise DeltaRefusal(f"canonical transfer grant cannot be a symlink: {path}", EXIT_REFUSAL)
    if not path.is_file():
        raise DeltaRefusal(
            f"no canonical transfer grant for {worktree}; run `summary_native delta transfer bind "
            f"--campaign-dir {worktree} --canonical {canonical}`",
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
            "the worktree transfer binding does not match the canonical transfer grant; "
            f"re-run `summary_native delta transfer bind --campaign-dir {worktree} --canonical {canonical}`",
            EXIT_REFUSAL,
        )


def bind(canonical_dir: Path | str, worktree_dir: Path | str) -> Path:
    """Verify, write ``binding-<n>.json`` in the worktree, and record the matching canonical grant.

    Never writes ``campaign.json`` in either checkout.
    """
    v = verify(canonical_dir, worktree_dir)
    canonical, worktree = Path(canonical_dir).resolve(), Path(worktree_dir).resolve()
    existing = _binding_files(worktree)
    for _, p in existing:
        try:
            rec = read_json(p)
        except (OSError, ValueError):
            continue
        if (rec.get("campaign_id"), rec.get("canonical_root"), rec.get("worktree_root"), rec.get("identity_sha256")) == \
                (v.campaign_id, v.canonical_root, v.worktree_root, v.identity_sha256) and rec.get("record_sha256") == _record_digest(rec):
            _write_canonical_grant(canonical, worktree, _grant_record(v, p.name, rec["record_sha256"]))
            return p
    n = (existing[-1][0] + 1) if existing else 1
    rec = {"version": BINDING_VERSION, "campaign_id": v.campaign_id, "canonical_root": v.canonical_root,
           "worktree_root": v.worktree_root, "identity_sha256": v.identity_sha256}
    rec["record_sha256"] = _record_digest(rec)
    binding_path = write_json(transfer_dir(worktree) / f"binding-{n}.json", rec)
    _write_canonical_grant(canonical, worktree, _grant_record(v, binding_path.name, rec["record_sha256"]))
    return binding_path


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
    try:
        rec = read_json(binding_path)
    except (OSError, ValueError) as exc:
        raise DeltaRefusal(f"binding record is unreadable ({exc})", EXIT_REFUSAL) from exc
    if rec.get("record_sha256") != _record_digest(rec) or rec.get("version") != BINDING_VERSION:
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
