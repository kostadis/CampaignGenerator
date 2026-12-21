import pytest

from pipelines.summary_native.delta import publication_correction as correction
from tests._npc_correction_support import CorrectionWorld
from tests.test_npc_lineage_remote import BRANCH, git


@pytest.mark.parametrize("invalid", ["empty", "duplicate", "wrong-subject", "source"])
def test_invalid_selection_does_not_submit(tmp_path, capsys, invalid):
    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    values = list(world.members)
    if invalid == "empty":
        values.clear()
    elif invalid == "duplicate":
        values.append(values[0])
    elif invalid == "wrong-subject":
        values[0] = "jimjar=" + values[0].split("=", 1)[1]
    else:
        (world.root / world.summary).write_text("A changed summary")
        git(world.root, "commit", "-qam", "Changed bound chapter")
        git(world.root, "push", "-q", "origin", f"HEAD:{BRANCH}")
    head = world.head()
    with pytest.raises(correction.DeltaRefusal):
        correction.preview(world.root, values, "gm-ruling", "Harper Seat")
    assert world.head() == head
