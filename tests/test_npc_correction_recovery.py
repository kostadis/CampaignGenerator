from pipelines.summary_native.delta import publication_correction as correction, publication_service
from pipelines.summary_native.delta.publication_remote import PublicationRemote, PublicationRemoteError
from tests._npc_correction_support import CorrectionWorld
from tests.test_npc_lineage_remote import git


def test_lost_acknowledgement_recovers_after_a_draft_changes(tmp_path, capsys, monkeypatch):
    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    push = PublicationRemote.push_candidate

    def push_then_lose_reply(self, expected, candidate):
        push(self, expected, candidate)
        raise PublicationRemoteError("lost acknowledgement")

    monkeypatch.setattr(PublicationRemote, "push_candidate", push_then_lose_reply)
    unconfirmed = correction.confirm(world.root, preview["preview_sha256"])
    assert unconfirmed["publication_status"] == "unconfirmed"
    confirmed_head = world.head()
    (world.root / world.members[0].split("=", 1)[1]).write_text("Edited after acceptance")
    assert publication_service.publication_status(world.root, request_id=unconfirmed["request_id"])["published"]
    outcome = publication_service.retry_publication(world.root, unconfirmed["request_id"])
    assert outcome["published"] and not outcome["local_reconciliation_pending"]
    assert world.head() == confirmed_head
    assert git(world.bare, "rev-list", "--count", f"{world.baseline}..{confirmed_head}") == "1"


def test_confirmation_leaves_divergent_local_edit_pending(tmp_path, capsys, monkeypatch):
    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    push = PublicationRemote.push_candidate
    target = world.npcs / "harper-seat.md"

    def push_then_edit(self, expected, candidate):
        push(self, expected, candidate)
        target.write_text("Divergent local work")

    monkeypatch.setattr(PublicationRemote, "push_candidate", push_then_edit)
    result = correction.confirm(world.root, preview["preview_sha256"])
    assert result["published"] and result["local_reconciliation_pending"]
    confirmed = world.head()
    retried = publication_service.retry_publication(world.root, result["request_id"])
    assert retried["published"] and retried["local_reconciliation_pending"]
    assert target.read_text() == "Divergent local work"
    assert world.head() == confirmed
