import pytest

from pipelines.summary_native.delta import custody_store, publication_correction as correction
from pipelines.summary_native.delta.publication_remote import PublicationRemote
from tests._npc_correction_support import CorrectionWorld


def test_retained_source_can_prepare_proof_without_opening_branch_source(tmp_path, capsys, monkeypatch):
    world = CorrectionWorld(tmp_path, capsys)
    custody_store.put(world.root, (world.root / world.summary).read_bytes())
    read_at = PublicationRemote.read_at

    def guarded(remote, revision, path):
        assert path != world.summary
        return read_at(remote, revision, path)

    monkeypatch.setattr(PublicationRemote, "read_at", guarded)
    assert correction.prepare_custody(world.root, world.members)["custody_prepared"]
    assert correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")


def test_missing_proof_is_an_actionable_read_only_refusal(tmp_path, capsys):
    world = CorrectionWorld(tmp_path, capsys)
    with pytest.raises(correction.PreflightError) as exc:
        correction.preview(world.root, world.members, "gm-ruling", "Harper Seat", persist=False)
    assert set(exc.value.issues) == {"adrian", "cullen-sharpe", "harper-seat"}
    assert all("prepare custody" in message for message in exc.value.issues.values())
    assert world.head() == world.baseline
