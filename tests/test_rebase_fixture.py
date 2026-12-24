"""T002: the rebase fixture reproduces corrected chapters on top of a published baseline."""

from __future__ import annotations

from tests import _rebase_fixture as rf  # noqa: E402


def test_fixture_state(tmp_path, capsys, monkeypatch):
    fx = rf.build(tmp_path, capsys, monkeypatch)
    assert fx.corrected == [2, 3, 4, 5]
    assert fx.pending_plan_id and fx.staged["range"] == "ch006-006"
    # old bytes are in git history; current bytes are the corrections
    for c in fx.corrected:
        old = rf.git_show_bytes(fx.root, fx.original_commit, fx.paths[c].relative_to(fx.root).as_posix())
        assert rf.sha(old) == fx.old_sha[c] != fx.new_sha[c]
    assert rf.git(fx.root, "status", "--porcelain") == ""


def test_whitespace_variant_changes_only_chapter_one(tmp_path, capsys, monkeypatch):
    fx = rf.build(tmp_path, capsys, monkeypatch, whitespace_ch1=True)
    assert fx.corrected == [1]
