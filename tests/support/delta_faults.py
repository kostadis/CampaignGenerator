"""Fault injection for spec 039 resume tests (T065).

``inject(boundary)`` makes the real seam function at that boundary raise ``InjectedFault`` -- a
``BaseException``, so nothing in the code under test can catch it as an ordinary error; it behaves like
the process dying at that point.  Boundaries (in the order a delta run meets them):

``evidence_write``     the evidence pack for a member is about to be written
``model_output``       the model answered; the answer is lost
``verify``             sparse verification of the drafts
``review_creation``    the review that carries the sign-offs is being created
``sign_off``           the sign-off decision is being recorded
``before_submission`` the candidate is pinned and journaled, just before Git push
``accepted_before_ack`` the remote ref advanced and the push response was lost
``local_reconciliation`` the remote receipt exists but live local output writes are interrupted
``receipt_creation``   the run's completion receipt is being created
"""

from __future__ import annotations

import contextlib
import hashlib
from pathlib import Path
from unittest import mock

BOUNDARIES = ("evidence_write", "model_output", "verify", "review_creation", "sign_off", "before_submission",
              "accepted_before_ack", "local_reconciliation", "receipt_creation")


class InjectedFault(BaseException):
    """A simulated crash.  Not an ``Exception``: ``except Exception`` handlers must not swallow it."""


def _raiser(boundary: str):
    def boom(*args, **kwargs):
        raise InjectedFault(boundary)
    return boom


@contextlib.contextmanager
def inject(boundary: str):
    if boundary not in BOUNDARIES:
        raise ValueError(f"unknown boundary {boundary!r}; one of {BOUNDARIES}")
    from pipelines.summary_native import npc_draft
    from pipelines.summary_native.delta import npc_update, publication_service, receipt
    from pipelines.summary_native.delta.publication_remote import PublicationRemote
    from pipelines.summary_native.review import cli as review_cli

    with contextlib.ExitStack() as stack:
        patch = lambda obj, name, new: stack.enter_context(mock.patch.object(obj, name, new))  # noqa: E731
        if boundary == "evidence_write":
            patch(npc_update, "render_pack", _raiser(boundary))
        elif boundary == "model_output":
            inner = npc_draft.stream_api

            def answered_then_lost(*a, **k):
                inner(*a, **k)
                raise InjectedFault(boundary)
            patch(npc_draft, "stream_api", answered_then_lost)
        elif boundary == "verify":
            patch(npc_update, "verify", _raiser(boundary))
        elif boundary == "review_creation":
            patch(review_cli, "create_review", _raiser(boundary))
        elif boundary == "sign_off":
            patch(review_cli, "save_decisions", _raiser(boundary))
        elif boundary == "before_submission":
            patch(PublicationRemote, "push_candidate", _raiser(boundary))
        elif boundary == "accepted_before_ack":
            push = PublicationRemote.push_candidate

            def accepted_then_lost(remote, expected_head, candidate):
                push(remote, expected_head, candidate)
                raise InjectedFault(boundary)

            patch(PublicationRemote, "push_candidate", accepted_then_lost)
        elif boundary == "local_reconciliation":
            write = publication_service.atomic_write_bytes

            def reconcile(path, content):
                if path.name == "publish_log.json":
                    raise InjectedFault(boundary)
                return write(path, content)

            patch(publication_service, "atomic_write_bytes", reconcile)
        elif boundary == "receipt_creation":
            patch(receipt, "save_receipt", _raiser(boundary))
        yield


def authority_fingerprint(root: Path) -> dict[str, str]:
    """Every file under the authority ledger and the review store, by digest (locks excluded).

    Equal before and after means no approval, decision or review was created or changed.
    """
    out: dict[str, str] = {}
    for sub in ("docs/authority", "docs/reviews"):
        base = Path(root) / sub
        for p in sorted(base.rglob("*")) if base.is_dir() else []:
            if p.is_file() and "lock" not in p.name:
                out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def tree_snapshot(root: Path, *subdirs: str) -> dict[str, tuple[int, str]]:
    """``{path: (mtime_ns, sha256)}`` for every file under ``subdirs``: proves "no content write"."""
    snap: dict[str, tuple[int, str]] = {}
    for sub in subdirs:
        for p in sorted((Path(root) / sub).rglob("*")):
            if p.is_file():
                snap[p.relative_to(root).as_posix()] = (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
    return snap


# ── Spec 050: rename / retire of a published NPC (local transaction) ─────────

LINEAGE_BOUNDARIES = ("lineage_prepare", "lineage_target_write")


class LineageMutations:
    """Counts (and can interrupt) every dossier / log / receipt mutation the lineage transaction makes."""

    def __init__(self, root: Path, fail_at: int | None):
        self.root = Path(root).resolve()
        self.fail_at = fail_at
        self.count = 0

    def tick(self, path) -> None:
        try:
            Path(path).resolve().relative_to(self.root / "docs" / "npcs")
        except ValueError:
            return
        if self.fail_at is not None and self.count == self.fail_at:
            raise InjectedFault(f"lineage_target_write[{self.count}]")
        self.count += 1


@contextlib.contextmanager
def inject_lineage(boundary: str, root: Path, *, index: int | None = None):
    """``lineage_prepare``: the process dies as the journal is being prepared (nothing is journaled yet).
    ``lineage_target_write``: it dies just before the ``index``-th target mutation of the committing
    recovery loop (``index=None`` only counts them, so a test can learn how many there are)."""
    if boundary not in LINEAGE_BOUNDARIES:
        raise ValueError(f"unknown boundary {boundary!r}; one of {LINEAGE_BOUNDARIES}")
    from pipelines.summary_native import authority_apply, npc_lineage_apply

    recorder = LineageMutations(root, index if boundary == "lineage_target_write" else None)
    with contextlib.ExitStack() as stack:
        if boundary == "lineage_prepare":
            stack.enter_context(mock.patch.object(npc_lineage_apply, "_prepare_transaction_locked", _raiser(boundary)))
        else:
            write = authority_apply.atomic_write_bytes
            unlink = Path.unlink

            def counted_write(path, data):
                recorder.tick(path)
                return write(path, data)

            def counted_unlink(self, *a, **k):
                recorder.tick(self)
                return unlink(self, *a, **k)

            stack.enter_context(mock.patch.object(authority_apply, "atomic_write_bytes", counted_write))
            stack.enter_context(mock.patch.object(Path, "unlink", counted_unlink))
        yield recorder
