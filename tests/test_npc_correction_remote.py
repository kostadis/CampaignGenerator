from pathlib import Path

import pytest

from pipelines.summary_native.delta import publication_correction as correction
from pipelines.summary_native.delta.npc_baseline import baseline_for
from pipelines.summary_native.delta.publication_remote import PublicationRemote
from tests._npc_correction_support import CorrectionWorld
from tests.test_npc_lineage_remote import git


def test_three_already_signed_corrections_without_chapter_reads(tmp_path, capsys, monkeypatch):
    world = CorrectionWorld(tmp_path, capsys)
    before = world.log()
    original_local = Path.read_bytes
    original_remote = PublicationRemote.read_at

    def local(self):
        assert self != world.root / world.summary
        return original_local(self)

    def remote(self, revision, path):
        assert path != world.summary
        return original_remote(self, revision, path)

    with monkeypatch.context() as strict:
        strict.setattr(Path, "read_bytes", local)
        strict.setattr(PublicationRemote, "read_at", remote)
        with pytest.raises(correction.DeltaRefusal, match="custody"):
            correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    correction.prepare_custody(world.root, world.members)
    with monkeypatch.context() as strict:
        strict.setattr(Path, "read_bytes", local)
        strict.setattr(PublicationRemote, "read_at", remote)
        prepared = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
        assert world.head() == world.baseline
        assert sorted(m["approval"]["review_id"] for m in prepared["members"]) == sorted(world.approvals)
        result = correction.confirm(world.root, prepared["preview_sha256"])
        assert result["publication_status"] == "confirmed", result
        assert not result["local_reconciliation_pending"]
        assert correction.confirm(world.root, prepared["preview_sha256"])["request_id"] == result["request_id"]
    assert git(world.bare, "rev-list", "--count", f"{world.baseline}..{world.head()}") == "1"
    assert world.log()["jimjar"] == before["jimjar"]
    for slug in ("harper-seat", "adrian", "cullen-sharpe"):
        assert world.log()[slug]["range"] == before[slug]["range"]
        assert "the Harper Seat" in (world.npcs / f"{slug}.md").read_text()
        baseline = baseline_for(world.root, slug, require_evidence=True)
        assert baseline.ok and baseline.horizon == 70
