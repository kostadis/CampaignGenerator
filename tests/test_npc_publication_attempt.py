from __future__ import annotations

import hashlib
import json
import subprocess

import pytest

from pipelines.summary_native.delta.errors import DeltaRefusal
from pipelines.summary_native.delta.publication_attempt import (
    AttemptJournal,
    PublicationRequest,
    build_manifest,
    manifest_path,
    recover_attempt,
)
from pipelines.summary_native.delta.publication_remote import PublicationRemote
from pipelines.summary_native.delta.publication_service import publication_status, retry_publication


def _git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def _request(*members, endpoint="a" * 64, prefix=""):
    return PublicationRequest.create(
        "95d52fd7-429e-4356-b889-f7a67f6d8890",
        "origin",
        "refs/heads/published",
        "chapter-78",
        "b" * 64,
        members,
        endpoint_sha256=endpoint,
        **({"campaign_prefix": prefix} if prefix else {}),
    )


def test_request_id_binds_order_independent_exact_selection_and_destination():
    request = _request("Witness", "Keeper")
    assert request.request_id == _request("Keeper", "Witness").request_id
    assert request.request_id != _request("Keeper", "Witness", endpoint="0" * 64).request_id
    assert request.request_id != _request("Keeper").request_id
    with pytest.raises(DeltaRefusal):
        _request("Keeper", "Keeper")


def test_root_request_retains_legacy_id_and_manifest():
    old_request = {
        "campaign_id": "95d52fd7-429e-4356-b889-f7a67f6d8890",
        "remote": "origin",
        "branch_ref": "refs/heads/published",
        "plan_id": "chapter-78",
        "preview_sha256": "b" * 64,
        "members": ["Keeper"],
        "endpoint_sha256": "a" * 64,
    }
    serialized = (json.dumps(old_request, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    request = _request("Keeper")
    digest = hashlib.sha256(serialized).hexdigest()
    manifest = json.loads(build_manifest(request, {"Keeper": ("docs/receipt.json", b"receipt")}))

    assert request.request_id == manifest["request_id"] == digest
    assert manifest["request"] == old_request
    assert _request("Keeper", prefix="settings/éire").request_id != digest


@pytest.fixture
def submitted_attempt(tmp_path):
    _git(tmp_path, "init", "--quiet")
    _git(tmp_path, "config", "user.name", "NPC Publisher")
    _git(tmp_path, "config", "user.email", "npc@example.test")
    _git(tmp_path, "commit", "--quiet", "--allow-empty", "-m", "Baseline")
    baseline = _git(tmp_path, "rev-parse", "HEAD")
    request = _request("Keeper")
    receipt_path = "docs/summaries/receipts/keeper.json"
    receipt = b'{"target_sha256":"example"}\n'
    manifest = build_manifest(request, {"Keeper": (receipt_path, receipt)})
    for path, data in {manifest_path(request.request_id): manifest, receipt_path: receipt}.items():
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    _git(tmp_path, "add", "docs")
    _git(tmp_path, "commit", "--quiet", "-m", "Publish Keeper")
    candidate = _git(tmp_path, "rev-parse", "HEAD")
    preimages = {receipt_path: None, "docs/npcs/keeper.md": hashlib.sha256(b"").hexdigest()}
    journal = AttemptJournal(tmp_path)
    with journal.lock(request.request_id):
        attempt = journal.prepare(request, baseline, candidate, manifest, preimages)
        journal.transition(attempt, "submitted")
    return tmp_path, request, candidate, preimages, receipt_path, receipt


def test_restart_discovers_submitted_attempt_and_keeps_candidate_reachable(submitted_attempt):
    root, request, candidate, preimages, *_ = submitted_attempt
    journal = AttemptJournal(root)
    attempt = journal.read(request.request_id)
    assert attempt.status == "submitted"
    assert attempt.candidate_oid == candidate
    assert attempt.preimages == preimages
    assert [record.request.request_id for record in journal.pending()] == [request.request_id]
    pinned = _git(root, "for-each-ref", "--format=%(objectname)", "refs/summary-native/npc-attempts/")
    assert pinned == candidate


def test_submitted_attempt_cannot_be_overwritten_without_resolution(submitted_attempt):
    root, request, candidate, preimages, *_ = submitted_attempt
    journal = AttemptJournal(root)
    with journal.lock(request.request_id):
        attempt = journal.read(request.request_id)
        with pytest.raises(DeltaRefusal):
            journal.prepare(request, candidate, candidate, attempt.manifest_bytes, preimages)
        assert journal.read(request.request_id) == attempt


class _RemoteView:
    def __init__(self, root, request, *, incomplete=False):
        from types import SimpleNamespace

        self.root = root
        self.incomplete = incomplete
        self.destination = SimpleNamespace(
            campaign_id=request.campaign_id,
            remote_alias=request.remote,
            branch_ref=request.branch_ref,
            endpoint_sha256=request.endpoint_sha256,
            campaign_prefix=getattr(request, "campaign_prefix", ""),
            to_dict=lambda: {"campaign_id": request.campaign_id},
        )

    def fetch_head(self, *, deepen=False):
        if deepen:
            self.incomplete = False
        return _git(self.root, "rev-parse", "HEAD")

    def is_shallow(self):
        return self.incomplete

    def verify_designation_at(self, revision):
        assert revision == _git(self.root, "rev-parse", "HEAD")

    def is_ancestor(self, older, newer):
        return not self.incomplete and subprocess.run(
            ["git", "-C", str(self.root), "merge-base", "--is-ancestor", older, newer],
            check=False,
        ).returncode == 0

    def read_at(self, revision, path):
        return subprocess.check_output(["git", "-C", str(self.root), "show", f"{revision}:{path}"])


def test_recovery_checks_exact_candidate_receipt_behind_later_commit(submitted_attempt):
    root, request, candidate, _, receipt_path, receipt = submitted_attempt
    (root / receipt_path).write_bytes(b"later commit changed the receipt copy")
    _git(root, "commit", "--quiet", "-am", "Later remote change")
    attempt = AttemptJournal(root).read(request.request_id)

    result = recover_attempt(attempt, _RemoteView(root, request, incomplete=True))

    assert result.status == "confirmed"
    assert result.remote_revision == candidate
    assert result.observed_head == _git(root, "rev-parse", "HEAD")
    assert result.receipt_refs == {"Keeper": receipt_path}
    assert result.receipt_bytes == {"Keeper": receipt}


def test_recovery_does_not_confirm_ancestor_with_wrong_receipt_bytes(submitted_attempt):
    root, request, _, _, receipt_path, _ = submitted_attempt
    attempt = AttemptJournal(root).read(request.request_id)

    class WrongReceipt(_RemoteView):
        def read_at(self, revision, path):
            return b"different receipt" if path == receipt_path else super().read_at(revision, path)

    result = recover_attempt(attempt, WrongReceipt(root, request))

    assert result.status == "unconfirmed"
    assert result.receipt_refs == {}


def test_sibling_campaigns_only_discover_and_recover_their_own_attempts(submitted_attempt, monkeypatch):
    repository, root_request, previous, *_ = submitted_attempt
    receipt_path = "docs/summaries/receipts/garçon.json"
    receipt = '{"target_sha256":"example","name":"Garçon"}\n'.encode()
    roots = [repository / prefix for prefix in ("settings/éire", "settings/dragon")]
    requests = [_request("Garçon", prefix=root.relative_to(repository).as_posix()) for root in roots]
    for root, request in zip(roots, requests):
        manifest = build_manifest(request, {"Garçon": (receipt_path, receipt)})
        for path, data in {manifest_path(request.request_id): manifest, receipt_path: receipt}.items():
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
    _git(repository, "add", "--", "settings")
    _git(repository, "commit", "--quiet", "-m", "Publish two campaign receipts")
    candidate = _git(repository, "rev-parse", "HEAD")
    for root, request in zip(roots, requests):
        journal = AttemptJournal(root, campaign_id=request.campaign_id)
        with journal.lock(request.request_id):
            attempt = journal.prepare(
                request, previous, candidate, (root / manifest_path(request.request_id)).read_bytes(),
                {receipt_path: None},
            )
            journal.transition(attempt, "submitted")

    class NestedRemote(_RemoteView):
        def read_at(self, revision, path):
            return super().read_at(revision, f"{self.destination.campaign_prefix}/{path}")

    remotes = {root: NestedRemote(repository, request) for root, request in zip(roots, requests)}
    monkeypatch.setattr(PublicationRemote, "load", lambda root: remotes[root])

    assert [entry.request.request_id for entry in AttemptJournal(repository).records()] == [root_request.request_id]
    for root, request, sibling in zip(roots, requests, reversed(requests)):
        status = publication_status(root)["requests"]
        assert [(entry["request_id"], entry["publication_status"]) for entry in status] == [
            (request.request_id, "confirmed"),
        ]
        assert status[0]["receipt_refs"] == {"Garçon": receipt_path}
        retried = retry_publication(root, request.request_id)
        assert retried["remote_revision"] == candidate
        assert retried["receipt_refs"] == status[0]["receipt_refs"]
        assert [entry["request_id"] for entry in publication_status(root, plan_id=request.plan_id)["requests"]] == [
            request.request_id,
        ]
        with pytest.raises(DeltaRefusal, match="no NPC publication attempt"):
            publication_status(root, request_id=sibling.request_id)
        with pytest.raises(DeltaRefusal, match="no NPC publication attempt"):
            retry_publication(root, sibling.request_id)

    attempt = AttemptJournal(roots[0], campaign_id=requests[0].campaign_id).read(requests[0].request_id)
    foreign = AttemptJournal(roots[0], campaign_id="38b0552a-b3f6-4bb4-b693-f9cd0913c388")
    assert foreign.read(requests[0].request_id) is None
    assert foreign.records() == []
    with pytest.raises(DeltaRefusal, match="destination changed"):
        recover_attempt(attempt, remotes[roots[1]])
