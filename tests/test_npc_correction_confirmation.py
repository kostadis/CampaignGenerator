import pytest

from pipelines.summary_native.delta import publication_correction as correction
from tests._npc_correction_support import CorrectionWorld
from tests.test_npc_lineage_remote import BRANCH, git


@pytest.mark.parametrize("change", ["draft", "composition", "verification", "branch"])
def test_changed_inputs_hold_the_entire_confirmed_preview(tmp_path, capsys, change):
    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "summary", world.summary)
    initial = world.log()
    draft = world.root / world.members[0].split("=", 1)[1]
    if change == "branch":
        git(world.root, "commit", "--allow-empty", "-qm", "Remote advance")
        git(world.root, "push", "-q", "origin", f"HEAD:{BRANCH}")
    else:
        path = {"draft": draft, "composition": draft.parent.parent / "gm" / draft.name,
                "verification": draft.with_suffix(".verify.md")}[change]
        path.write_text("Changed")
    observed = world.head()
    result = correction.confirm(world.root, preview["preview_sha256"])
    assert result["publication_status"] == "stale", result
    assert world.head() == observed
    assert world.log() == initial


def test_branch_advancing_after_preflight_cannot_publish_partial_batch(tmp_path, capsys, monkeypatch):
    from pipelines.summary_native.delta.publication_remote import PublicationRemote

    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    initial = world.log()
    original_push = PublicationRemote.push_candidate

    def advance_then_push(remote, head, candidate):
        git(world.root, "commit", "--allow-empty", "-qm", "Concurrent branch advance")
        git(world.root, "push", "-q", "origin", f"HEAD:{BRANCH}")
        return original_push(remote, head, candidate)

    monkeypatch.setattr(PublicationRemote, "push_candidate", advance_then_push)
    outcome = correction.confirm(world.root, preview["preview_sha256"])
    assert outcome["publication_status"] == "stale"
    assert world.log() == initial
    assert git(world.bare, "rev-list", "--count", f"{world.baseline}..{world.head()}") == "1"
