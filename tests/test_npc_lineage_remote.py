"""Spec 050 US2 / US3: rename and retire through the remote publication destination (T021-T024, T031).

A disposable campaign repository, a bare destination and a second clone, in the style of
``test_npc_remote_publication``. The draft sign-off seam is the one ``npc_publish`` already has.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from _delta_npc_support import git
from _lineage_support import NEW_SLUG, OLD_SLUG, LineageWorld
from pipelines.summary_native import npc_lineage, npc_publish
from pipelines.summary_native.authority_apply import pending_transaction, recover_transaction
from pipelines.summary_native.delta import publication_lineage
from pipelines.summary_native.delta.errors import DeltaRefusal
from pipelines.summary_native.delta.publication_attempt import AttemptJournal
from pipelines.summary_native.delta.publication_remote import (
    DESTINATION_REL, PublicationRemote, PublicationRemoteError, configure_destination, exempt_for,
)
from pipelines.summary_native.delta.publication_service import publication_status, retry_publication
from support.delta_faults import InjectedFault, inject, inject_lineage

BRANCH = "refs/heads/published"
AT = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def draft_signoff_exists(monkeypatch):
    monkeypatch.setattr(npc_publish, "signoff_freshness", lambda *a, **k: npc_publish.SignoffFreshness(True))


class Remote:
    """The campaign checkout (``w.root``), its bare destination and the plan under test."""

    def __init__(self, tmp_path: Path, *, live_patch=False, kind="rename", designate=True, sign=True):
        self.w = LineageWorld(tmp_path, live_patch=live_patch)
        self.root = self.w.root
        self.bare = tmp_path / "destination.git"
        self.plan = self.w.plan_rename() if kind == "rename" else self.w.plan_retire()
        if sign:
            self.w.sign(self.plan)
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / "config" / "keep.txt").write_text("keep\n")
        git(self.root, "init", "--quiet", "-b", "published")
        git(self.root, "config", "user.name", "NPC Publisher")
        git(self.root, "config", "user.email", "npc@example.test")
        git(self.root, "add", "config", "docs")
        git(self.root, "commit", "--quiet", "-m", "Published NPC baseline")
        git(self.root, "clone", "--quiet", "--bare", str(self.root), str(self.bare))
        git(self.root, "remote", "add", "origin", str(self.bare))
        self.baseline = git(self.root, "rev-parse", "HEAD")
        if designate:
            self.designate()

    def designate(self, plan=None):
        configure_destination(self.root, remote_alias="origin", branch_ref=BRANCH, lineage_plan=plan)
        git(self.root, "add", DESTINATION_REL)
        git(self.root, "commit", "--quiet", "-m", "Designate the publication branch")
        git(self.root, "push", "--quiet", "origin", f"HEAD:{BRANCH}")
        self.baseline = git(self.root, "rev-parse", "HEAD")

    def head(self) -> str:
        return git(self.bare, "rev-parse", BRANCH)

    def remote_files(self, revision=None) -> set[str]:
        return set(git(self.bare, "ls-tree", "-r", "--name-only", revision or self.head()).splitlines())

    def remote_bytes(self, path: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(self.bare), "show", f"{self.head()}:{path}"])

    def preview(self) -> dict:
        return publication_lineage.preview_lineage(self.root, self.plan.plan_id)

    def confirm(self, preview=None) -> dict:
        preview = preview or self.preview()
        return publication_lineage.confirm_lineage(
            self.root, self.plan.plan_id, preview["preview_sha256"], now=lambda: AT)

    def second_clone_push(self, tmp_path: Path, path: str, text: str) -> None:
        other = tmp_path / "other"
        git(tmp_path, "clone", "--quiet", "-b", "published", str(self.bare), str(other))
        git(other, "config", "user.name", "Other")
        git(other, "config", "user.email", "other@example.test")
        target = other / path
        target.write_text(text)
        git(other, "commit", "--quiet", "-am", "Concurrent change")
        git(other, "push", "--quiet", "origin", f"HEAD:{BRANCH}")


def local_matches_remote(r: Remote, paths) -> None:
    head = r.head()
    remote = PublicationRemote.load(r.root)
    for path in paths:
        local = (r.root / path).read_bytes() if (r.root / path).is_file() else None
        assert local == remote.read_at(head, path), path


EXPECTED_RENAME_PATHS = {
    "docs/npcs/khelessa-draga.md", "docs/npcs/khalessa-draga.md", "docs/npcs/summary_native/publish_log.json",
    npc_publish.RETIRED_REL,
}


def changed_paths(r: Remote) -> set[str]:
    return set(git(r.root, "diff", "--name-only", r.baseline, r.head()).splitlines())


# ── US2: rename ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("live_patch", [False, True], ids=["clean", "live-patched-846"])
def test_rename_through_the_destination(tmp_path, live_patch):
    r = Remote(tmp_path, live_patch=live_patch, designate=not live_patch)
    if live_patch:
        with pytest.raises(PublicationRemoteError, match="does not match the log for khalessa-draga"):
            configure_destination(r.root, remote_alias="origin", branch_ref=BRANCH)  # the deadlock
        r.designate(r.plan)
    preview = r.preview()
    assert preview["kind"] == "rename" and preview["old"]["live_patched"] is live_patch
    assert git(r.bare, "rev-parse", BRANCH) == r.baseline  # a preview publishes nothing
    out = r.confirm(preview)
    assert out["publication_status"] == "confirmed" and out["published"] is True, out
    assert out["local_reconciliation_pending"] is False
    # one commit on top of the baseline; the destination ends with one dossier and one log entry
    assert git(r.bare, "rev-list", "--count", f"{r.baseline}..{r.head()}") == "1"
    files = r.remote_files()
    assert "docs/npcs/khelessa-draga.md" in files and "docs/npcs/khalessa-draga.md" not in files
    log = json.loads(r.remote_bytes("docs/npcs/summary_native/publish_log.json"))
    assert set(log) == {NEW_SLUG, "jimjar"} and log[NEW_SLUG]["supersedes"]["slug"] == OLD_SLUG
    expected = EXPECTED_RENAME_PATHS | {
        npc_lineage.receipt_rel(r.plan.plan_id),
        f"docs/summaries/delta/publication/requests/{out['request_id']}.json",
    }
    assert changed_paths(r) == expected  # nothing outside the allowlist, and nothing under authored/
    # the destination's own baseline passes with no exemption, and so does the local campaign
    remote = PublicationRemote.load(r.root)
    assert set(remote.baseline_at(r.head())) == {NEW_SLUG, "jimjar"}
    remote.verify_local_baseline(r.head())
    local_matches_remote(r, expected)
    assert out["members"][0]["receipt"]["retired"]["slug"] == OLD_SLUG
    assert out["members"][0]["receipt"]["publication_request_id"] == out["request_id"]


def test_confirm_twice_is_idempotent(tmp_path):
    r = Remote(tmp_path)
    preview = r.preview()
    first = r.confirm(preview)
    head = r.head()
    again = publication_lineage.confirm_lineage(r.root, r.plan.plan_id, preview["preview_sha256"])
    assert again["publication_status"] == "confirmed" and r.head() == head and first["request_id"] == again["request_id"]


def test_confirm_needs_the_exact_stored_preview(tmp_path):
    r = Remote(tmp_path)
    r.preview()
    with pytest.raises(DeltaRefusal, match="stale or missing"):
        publication_lineage.confirm_lineage(r.root, r.plan.plan_id, "0" * 64)
    assert r.head() == r.baseline


def test_destination_old_file_differing_from_the_plan_is_refused(tmp_path):
    r = Remote(tmp_path)
    r.second_clone_push(tmp_path, "docs/npcs/khalessa-draga.md", "tampered on the destination\n")
    head_before = r.head()
    with pytest.raises(PublicationRemoteError):  # the local and remote baselines no longer agree
        r.preview()
    assert r.head() == head_before


def test_a_stale_preview_is_refused_and_nothing_is_pushed(tmp_path):
    r = Remote(tmp_path)
    preview = r.preview()
    log = json.loads(r.remote_bytes("docs/npcs/summary_native/publish_log.json"))
    log["jimjar"]["published_at"] = "2030-01-01T00:00:00+00:00"
    r.second_clone_push(tmp_path, "docs/npcs/summary_native/publish_log.json", json.dumps(log, indent=2, sort_keys=True) + "\n")
    head_before = r.head()
    out = publication_lineage.confirm_lineage(r.root, r.plan.plan_id, preview["preview_sha256"])
    assert out["publication_status"] == "stale" and out["published"] is False
    assert r.head() == head_before


def test_an_unsigned_plan_cannot_be_previewed(tmp_path):
    r = Remote(tmp_path, sign=False)
    with pytest.raises(DeltaRefusal, match="NPC_LINEAGE_NO_SIGNOFF"):
        r.preview()


# ── configure_destination --lineage-plan (Q5) ───────────────────────────────


def test_configure_accepts_only_the_planned_live_patched_slug(tmp_path):
    r = Remote(tmp_path, live_patch=True, designate=False)
    with pytest.raises(PublicationRemoteError, match="does not match the log for khalessa-draga"):
        configure_destination(r.root, remote_alias="origin", branch_ref=BRANCH)
    remote = configure_destination(r.root, remote_alias="origin", branch_ref=BRANCH, lineage_plan=r.plan)
    assert remote.destination.branch_ref == BRANCH


def test_configure_refuses_the_exemption_without_a_current_signoff(tmp_path):
    r = Remote(tmp_path, live_patch=True, designate=False, sign=False)
    with pytest.raises(DeltaRefusal, match="NPC_LINEAGE_NO_SIGNOFF"):
        configure_destination(r.root, remote_alias="origin", branch_ref=BRANCH, lineage_plan=r.plan)
    assert not (r.root / DESTINATION_REL).exists()


def test_configure_refuses_when_any_other_slug_is_broken(tmp_path):
    r = Remote(tmp_path, live_patch=True, designate=False)
    path = r.root / "docs/npcs/jimjar.md"
    path.write_text(path.read_text() + "hand edit\n")
    git(r.root, "commit", "--quiet", "-am", "Hand edit")
    git(r.root, "push", "--quiet", "origin", f"HEAD:{BRANCH}")
    with pytest.raises(PublicationRemoteError, match="jimjar"):
        configure_destination(r.root, remote_alias="origin", branch_ref=BRANCH, lineage_plan=r.plan)
    assert not (r.root / DESTINATION_REL).exists()


# ── Faults (T024) ───────────────────────────────────────────────────────────


def request_id(r: Remote) -> str:
    journal = AttemptJournal(r.root, campaign_id=PublicationRemote.load(r.root).destination.campaign_id)
    pending = journal.pending()
    assert len(pending) == 1
    return pending[0].request.request_id


@pytest.mark.parametrize("boundary", ["before_submission", "accepted_before_ack"])
def test_fault_around_the_push_recovers_to_one_consistent_outcome(tmp_path, boundary):
    r = Remote(tmp_path, live_patch=True, designate=False)
    r.designate(r.plan)
    preview = r.preview()
    with inject(boundary):
        with pytest.raises(InjectedFault):
            r.confirm(preview)
    request = request_id(r)
    if boundary == "before_submission":
        assert r.head() == r.baseline  # the candidate was pinned, never sent
    else:
        assert r.head() != r.baseline  # the destination accepted it; only the acknowledgement was lost
    out = retry_publication(r.root, request)
    assert out["publication_status"] == "confirmed" and out["local_reconciliation_pending"] is False, out
    assert git(r.bare, "rev-list", "--count", f"{r.baseline}..{r.head()}") == "1"
    assert OLD_SLUG not in json.loads(r.remote_bytes("docs/npcs/summary_native/publish_log.json"))
    local_matches_remote(r, EXPECTED_RENAME_PATHS)
    PublicationRemote.load(r.root).verify_local_baseline(r.head())
    # and the status command agrees
    assert publication_status(r.root, request_id=request)["publication_status"] == "confirmed"


def test_a_crash_during_local_reconciliation_recovers(tmp_path):
    r = Remote(tmp_path, live_patch=True, designate=False)
    r.designate(r.plan)
    preview = r.preview()
    with inject_lineage("lineage_target_write", r.root, index=1):
        with pytest.raises(InjectedFault):
            r.confirm(preview)
    assert r.head() != r.baseline  # the destination has it
    pending = pending_transaction(r.root)
    assert pending is not None  # the local journal is pending, so nothing else writes
    recover_transaction(r.root, pending["id"])
    out = retry_publication(r.root, request_id(r))
    assert out["publication_status"] == "confirmed" and out["local_reconciliation_pending"] is False, out
    local_matches_remote(r, EXPECTED_RENAME_PATHS | {npc_lineage.receipt_rel(r.plan.plan_id)})


def test_a_local_edit_blocks_reconciliation_and_says_so(tmp_path):
    r = Remote(tmp_path)
    preview = r.preview()
    with inject("accepted_before_ack"):
        with pytest.raises(InjectedFault):
            r.confirm(preview)
    (r.root / "docs/npcs/khalessa-draga.md").write_text("changed locally after the push\n")
    out = retry_publication(r.root, request_id(r))
    assert out["publication_status"] == "confirmed" and out["local_reconciliation_pending"] is True


# ── US3: retire ─────────────────────────────────────────────────────────────


def test_retire_through_the_destination(tmp_path):
    r = Remote(tmp_path, kind="retire")
    out = r.confirm()
    assert out["publication_status"] == "confirmed", out
    assert git(r.bare, "rev-list", "--count", f"{r.baseline}..{r.head()}") == "1"
    assert "docs/npcs/jimjar.md" not in r.remote_files()
    log = json.loads(r.remote_bytes("docs/npcs/summary_native/publish_log.json"))
    assert set(log) == {OLD_SLUG}
    receipt = json.loads(r.remote_bytes(npc_lineage.receipt_rel(r.plan.plan_id)))
    assert receipt["successor"] is None and receipt["retired"]["reason"] == "duplicate of another NPC"
    PublicationRemote.load(r.root).verify_local_baseline(r.head())
    assert out["members"][0]["slug"] == "jimjar"


def test_retire_without_a_signoff_is_refused(tmp_path):
    r = Remote(tmp_path, kind="retire", sign=False)
    with pytest.raises(DeltaRefusal, match="NPC_LINEAGE_NO_SIGNOFF"):
        r.preview()
    assert r.head() == r.baseline


def test_retire_fault_variant(tmp_path):
    r = Remote(tmp_path, kind="retire")
    preview = r.preview()
    with inject("accepted_before_ack"):
        with pytest.raises(InjectedFault):
            r.confirm(preview)
    out = retry_publication(r.root, request_id(r))
    assert out["publication_status"] == "confirmed" and out["local_reconciliation_pending"] is False
    assert not (r.root / "docs/npcs/jimjar.md").exists()


def test_the_exemption_helper_matches_the_plan(tmp_path):
    r = Remote(tmp_path, live_patch=True, designate=False)
    exempt = exempt_for(r.plan)
    assert exempt.slug == OLD_SLUG and exempt.file_sha256 == r.plan.old["file_sha256"]
    assert exempt.log_entry == r.plan.old["log_entry"]


def test_npc_publish_command_previews_then_confirms(tmp_path, capsys):
    from pipelines.summary_native.cli import main

    r = Remote(tmp_path)
    config = r.root / "config" / "config.yaml"
    config.write_text("{}\n")
    base = ["npc-publish", "--config", str(config), "--json", "--lineage-plan", r.plan.plan_id]
    assert main(base) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["published"] is False and preview["old"]["slug"] == OLD_SLUG and preview["new"]["slug"] == NEW_SLUG
    assert r.head() == r.baseline
    assert main([*base, "--preview-sha", preview["preview_sha256"]]) == 0
    confirmed = json.loads(capsys.readouterr().out)
    assert confirmed["publication_status"] == "confirmed" and confirmed["plan_id"] == r.plan.plan_id
    assert OLD_SLUG not in r.remote_files() and "docs/npcs/khelessa-draga.md" in r.remote_files()


def test_delta_destination_command_takes_the_lineage_plan(tmp_path, capsys):
    from pipelines.summary_native.cli import main

    r = Remote(tmp_path, live_patch=True, designate=False)
    args = ["delta", "npc", "destination", "--campaign-dir", str(r.root), "--remote", "origin",
            "--branch-ref", BRANCH, "--json"]
    assert main(args) != 0  # the baseline is blocked by the live-patched old dossier
    capsys.readouterr()
    assert main([*args, "--lineage-plan", r.plan.plan_id]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and result["code"] == "OK"
    assert result["data"]["baseline"]["entries"].keys() >= {OLD_SLUG, "jimjar"}


# ── Review findings: a retired slug is never republished through the destination ──


@pytest.mark.parametrize("kind", ["retire", "rename"])
def test_a_slug_retired_through_the_destination_cannot_be_republished(tmp_path, kind):
    r = Remote(tmp_path, kind=kind)
    out = r.confirm()
    assert out["publication_status"] == "confirmed", out
    retired = json.loads(r.remote_bytes(npc_publish.RETIRED_REL))
    slug = r.plan.old_slug
    assert slug in retired
    remote = PublicationRemote.load(r.root)
    head = r.head()
    name = "Khalessa Draga" if kind == "rename" else "Jimjar"
    r.w.npc(name)
    items = npc_publish.plan_publish(
        r.root, r.w.rd, names=[name], source=npc_publish.SOURCE_SN, published_log=remote.baseline_at(head),
        read_target=lambda t: remote.read_at(head, t.relative_to(r.root).as_posix()),
        retired=npc_publish.parse_retired(remote.read_at(head, npc_publish.RETIRED_REL)),
        _signoff_checker=lambda *_: True,
    )
    assert npc_publish.SLUG_RETIRED in (items[0].refusal or "")
    # the destination's own baseline also refuses the slug if it ever reappears published
    files = {p: remote.read_at(head, p) for p in r.remote_files()}
    log = json.loads(files["docs/npcs/summary_native/publish_log.json"])
    log[slug] = {"source": "summary_native", "range": "r", "run": "r", "published_sha256": "0" * 64, "published_at": "t"}
    files["docs/npcs/summary_native/publish_log.json"] = json.dumps(log).encode()
    files[f"docs/npcs/{slug}.md"] = b"x"
    from pipelines.summary_native.delta.publication_remote import _verify_baseline
    with pytest.raises(PublicationRemoteError, match=f"{npc_publish.SLUG_RETIRED}|is recorded as retired"):
        _verify_baseline(files.get, "t")
