import json

from pipelines.summary_native.cli import main
from tests._npc_correction_support import CorrectionWorld


def test_selection_custody_preview_show_and_confirm_through_cli(tmp_path, capsys):
    world = CorrectionWorld(tmp_path, capsys)
    member_args = [f"--member={member}" for member in world.members]

    def run(*args, expected=0):
        result = main(["npc-correction", *args, "--campaign-dir", str(world.root), "--json"])
        data = json.loads(capsys.readouterr().out)
        assert result == expected, data
        return data

    selection = (*member_args, "--cause-kind", "gm-ruling", "--cause-ref", "Harper Seat")
    assert run("preflight", *selection, expected=1)["issues"]
    assert run("custody-prepare", *member_args)["custody_prepared"]
    preview = run("preview", *selection)
    digest = preview["preview_sha256"]
    assert run("show", "--preview-sha", digest) == preview
    assert run("confirm", "--preview-sha", digest)["published"]
