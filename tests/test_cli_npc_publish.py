"""Standalone NPC publication goes through the reviewed delta service."""

from __future__ import annotations

import json

import pytest

from _delta_npc_support import copy_fixture, handoff_and_sign, install_fake, publication_branch
from _delta_us2 import M
from pipelines.summary_native.delta import plan as dplan
from pipelines.summary_native.delta.publication_remote import PublicationRemote
from tests.conftest_npc import run_cli


def _args(root, *extra):
    return ["npc-publish", "--config", str(root / "config/config.yaml"), "--json", *extra]


@pytest.mark.parametrize("flags", [
    ["--all"],
    ["--authored-all"],
    ["--source", "summary_native"],
    ["--force"],
    ["--npc-root", "docs/npcs/alternate"],
    ["--summaries-dir", "docs/alternate"],
    ["--since", "1", "--until", "3"],
])
def test_legacy_overrides_refuse_without_writing(tmp_path, flags):
    root = copy_fixture(tmp_path)
    before = (root / "docs/npcs/brannoc-ironvein.md").read_bytes()
    code, stdout, stderr = run_cli(_args(root, "--plan", "example", "--name", "Brannoc Ironvein", *flags))
    assert code == 1
    assert "delta review handoff" in stderr
    assert json.loads(stdout)["exit_code"] == 1
    assert (root / "docs/npcs/brannoc-ironvein.md").read_bytes() == before
    assert not (root / "docs/npcs/tobin-fenwick.md").exists()


def test_standalone_requires_reviewed_plan(tmp_path):
    root = copy_fixture(tmp_path)
    code, out, _ = run_cli(_args(root, "--name", "Brannoc Ironvein"))
    assert code == 2
    assert "reviewed delta plan" in json.loads(out)["error"]


def test_standalone_confirms_a_reviewed_explicit_selection(tmp_path, monkeypatch, capsys):
    root = copy_fixture(tmp_path)
    campaign_id, baseline = publication_branch(root, tmp_path / "publish.git")
    plan = dplan.create_plan(
        campaign_identity=campaign_id, products=["npc"], stopping_point="apply",
        source_paths=[root / "docs/summaries/003-the-new-fire.md"], campaign_root=root, models=M,
    )
    dplan.save_plan(plan, dplan.plans_dir(root))
    fake = install_fake(monkeypatch)
    common = ["--campaign-dir", str(root), "--plan", plan.plan_id, "--json"]
    assert run_cli(["delta", "census", *common])[0] == 0
    code, _, err = run_cli(["delta", "npc", "draft", *common])
    assert code == 0, err
    handoff_and_sign(root, capsys)
    args = _args(root, "--plan", plan.plan_id, "--name", "Brannoc Ironvein", "--name", "Tobin Fenwick")
    code, stdout, err = run_cli(args)
    assert code == 0, err
    preview = json.loads(stdout)
    assert preview["baseline"]["revision"] == baseline
    assert preview["destination"]["branch_ref"] == "refs/heads/published"
    assert not (root / "docs/npcs/tobin-fenwick.md").exists()
    code, stdout, err = run_cli([*args, "--preview-sha", preview["preview_sha256"]])
    assert code == 0, err
    result = json.loads(stdout)
    assert result["publication_status"] == "confirmed"
    assert {m["subject"] for m in result["members"]} == {"Brannoc Ironvein", "Tobin Fenwick"}
    assert set(result["receipt_refs"]) == {"Brannoc Ironvein", "Tobin Fenwick"}
    assert PublicationRemote.load(root).fetch_head() == result["remote_revision"]
    assert len(fake.prompts) == 2


def test_cli_and_server_share_one_summaries_dir_resolver(tmp_path):
    """#632: one rule: explicit, then configured, then <root>/docs/summaries if a directory."""
    from pipelines.summary_native.resolve import resolve_summaries_dir

    assert resolve_summaries_dir(tmp_path, "x", "y") == ("x", "")
    assert resolve_summaries_dir(tmp_path, "", "y") == ("y", "")
    value, why = resolve_summaries_dir(tmp_path, None, None)
    assert value is None and "docs/summaries" in why
    (tmp_path / "docs/summaries").mkdir(parents=True)
    assert resolve_summaries_dir(tmp_path, None, None) == ("docs/summaries", "")


# ── Spec 050: --lineage-plan ────────────────────────────────────────────────


def test_lineage_plan_flag_is_exclusive_with_a_delta_selection(tmp_path, capsys):
    from pipelines.summary_native.delta.cli_npc_publish import direct_publish
    import argparse

    args = argparse.Namespace(
        lineage_plan="0" * 16, plan="abc", name=["Jimjar"], all_=False, authored_all=False, source=None,
        force=False, preview_sha=None, json=False,
    )
    assert direct_publish(args, tmp_path) == 2
    assert "exactly one signed lineage plan" in capsys.readouterr().err
