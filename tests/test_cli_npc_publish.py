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


# ── Issue #724: range-based bulk bootstrap & remote-authority latch ─────────


def _bootstrap_campaign(tmp_path, *, sign_names: tuple[str, ...] = ("Jimjar", "Eldeth")):
    """Build a fresh campaign with zero published NPCs, three drafted/verified/composed NPCs,
    and real native authority sign-offs for ``sign_names`` only (no delta plan, no remote destination)."""
    import yaml

    from pipelines.summary_native import npc_compose, npc_publish
    from pipelines.summary_native.authority import AuthorityLedger
    from pipelines.summary_native.authority_apply import initialize_ledger
    from pipelines.summary_native.cli import main
    from pipelines.summary_native.review.store import read_snapshot

    root = tmp_path / "todq_like"
    (root / "config").mkdir(parents=True)
    (root / "config/config.yaml").write_text("campaign:\n  name: todq-like\n", encoding="utf-8")
    (root / "config/grounding.yaml").write_text(
        "summary_native:\n  summaries_dir: docs/summaries\n", encoding="utf-8"
    )
    (root / "docs/summaries").mkdir(parents=True)
    for ch, slug in ((1, "first"), (2, "second"), (3, "third")):
        (root / f"docs/summaries/{ch:03d}-{slug}.md").write_text(
            f"# Chapter {ch}: {slug.title()}\n\n## Scenes\n\n### {ch:03d}.01 Opening\n\n"
            f"Jimjar, Eldeth, and Sarith cross the dark bridge.\n\n"
            f"## NPCs\n\n### Jimjar\n\nDeep gnome.\n\n### Eldeth\n\nShield dwarf.\n\n### Sarith\n\nDrow scout.\n",
            encoding="utf-8",
        )
    rdir = root / "docs/npcs/summary_native/ch001-003"
    (rdir / "draft").mkdir(parents=True)
    (rdir / "evidence").mkdir(parents=True)
    (root / "docs/npcs/authored").mkdir(parents=True)

    dossiers_spec = []
    for name in ("Jimjar", "Eldeth", "Sarith"):
        stem = f"npc_{name.lower()}"
        slug = name.lower()
        draft_path = rdir / "draft" / f"{stem}.md"
        draft_path.write_text(
            f"<!-- summary_native npc draft | npc: {name} | range: ch001-003 | run: 20261205T100000Z "
            f"| draft_key: k | manual sha256: m | model: x | backend: y -->\n"
            f"---\nsubject: {name}\n---\n\n"
            f"## Identity\n\n{name} crosses the dark bridge. [ch 001 / 001.01]\n\n"
            f"## Personality and Motivations\n\nSteady under pressure. [ch 001 / 001.01]\n\n"
            f"## History with the Party\n\n- Crossed the dark bridge with the party. [ch 001 / 001.01]\n\n"
            f"## Last Observed State\n\nAt the dark bridge. [ch 001 / 001.01]\n\n"
            f"## Relationships\n\n- Travels with the party. [ch 001 / 001.01]\n\n"
            f"## Notable Quotes\n\n_(none verified)_\n\n"
            f"## Arc-Score Candidates\n\n_(none verified)_\n",
            encoding="utf-8",
        )
        ev_path = rdir / "evidence" / f"{stem}.md"
        ev_path.write_text(
            f"---\nsubject: {name}\nglobal: true\n---\n\n# NPC — {name}\n\n"
            f"## Chapter 001\n\n### Scene 001.01 — Opening\n\n{name} crosses the dark bridge.\n",
            encoding="utf-8",
        )
        auth_path = root / "docs/npcs/authored" / f"{slug}.authored.yaml"
        auth_path.write_text(yaml.safe_dump({"subject": name, "manual": [], "secrets": ""}), encoding="utf-8")
        npc_compose.compose_gm(draft_path, auth_path, rdir / "gm" / f"{stem}.md", name, stem)
        (rdir / "draft" / f"{stem}.verify.md").write_text(
            f"# Verification: {name}\n\n**Verdict: pass**\n", encoding="utf-8"
        )
        dossiers_spec.append({
            "id": slug,
            "npc": name,
            "draft_path": draft_path.relative_to(root).as_posix(),
            "evidence_path": ev_path.relative_to(root).as_posix(),
            "summary_paths": ["docs/summaries/001-first.md"],
            "manual": [],
        })

    initialize_ledger(root, AuthorityLedger(version=2, campaign="todq-like", revision=1), actor="test")
    assert main(["review", "init", "--campaign-dir", str(root), "--json"]) == 0
    selection = root / "npc-selection.json"
    selection.write_text(json.dumps({"dossiers": dossiers_spec}), encoding="utf-8")
    code, out, err = run_cli([
        "review", "create", "--kind", "npc_verification", "--selection", str(selection),
        "--campaign-dir", str(root), "--json",
    ])
    assert code == 0, err
    review_id = json.loads(out)["data"]["review_id"]
    _m, _c, items = read_snapshot(root, review_id)
    for item in items:
        if item.proposed_action.action != "signoff_npc_draft":
            continue
        npc_name = item.proposed_action.details["npc"]
        if npc_name not in sign_names:
            continue
        draft_sha = item.proposed_action.details["draft_sha256"]
        sc, sout, serr = run_cli([
            "review", "npc", "sign", review_id, "--item", item.item_id,
            "--draft-sha256", draft_sha, "--expected-decision-revision", "0",
            "--reviewer", "GM", "--campaign-dir", str(root), "--json",
        ])
        assert sc == 0, (sout, serr)
    return root, review_id


def test_range_all_publishes_signed_and_refuses_unsigned(tmp_path):
    root, review_id = _bootstrap_campaign(tmp_path, sign_names=("Jimjar", "Eldeth"))
    code, out, err = run_cli([
        "npc-publish", "--config", str(root / "config/config.yaml"),
        "--since", "1", "--until", "3", "--all",
    ])
    assert code == 2, (out, err)
    assert (root / "docs/npcs/jimjar.md").is_file()
    assert (root / "docs/npcs/eldeth.md").is_file()
    assert not (root / "docs/npcs/sarith.md").exists()
    assert "Jimjar: published" in out and "Eldeth: published" in out
    assert "Sarith: refused" in out and "NPC_DRAFT_SIGNOFF_REQUIRED" in out
    assert "Summary: published 2, refused 1 (partial)" in out
    log = json.loads((root / "docs/npcs/summary_native/publish_log.json").read_text(encoding="utf-8"))
    assert sorted(log) == ["eldeth", "jimjar"]

    # Sign the remaining NPC and re-run: exits 0 and publishes all three.
    from pipelines.summary_native.review.store import read_snapshot

    _m, _c, items = read_snapshot(root, review_id)
    sarith_item = next(
        it for it in items
        if it.proposed_action.action == "signoff_npc_draft" and it.proposed_action.details["npc"] == "Sarith"
    )
    sc, _, serr = run_cli([
        "review", "npc", "sign", review_id, "--item", sarith_item.item_id,
        "--draft-sha256", sarith_item.proposed_action.details["draft_sha256"],
        "--expected-decision-revision", "0", "--reviewer", "GM", "--campaign-dir", str(root), "--json",
    ])
    assert sc == 0, serr
    code2, out2, err2 = run_cli([
        "npc-publish", "--config", str(root / "config/config.yaml"),
        "--since", "1", "--until", "3", "--all",
    ])
    assert code2 == 0, (out2, err2)
    assert "Summary: published 3, refused 0 (complete)" in out2
    assert (root / "docs/npcs/sarith.md").is_file()


def test_range_all_json_output_is_single_json_object(tmp_path):
    root, _ = _bootstrap_campaign(tmp_path, sign_names=("Jimjar", "Eldeth"))
    code, out, err = run_cli(_args(root, "--since", "1", "--until", "3", "--all"))
    assert code == 2, (out, err)
    payload = json.loads(out)
    assert payload["mode"] == "range"
    assert payload["range"] == "ch001-003"
    assert payload["publication_status"] == "partial"
    assert payload["all_published"] is False
    assert payload["published"] is True
    assert payload["published_count"] == 2
    assert payload["refused_count"] == 1
    assert payload["summary"] == "published 2, refused 1 (partial)"
    assert payload["exit_code"] == 2
    by_name = {r["name"]: r for r in payload["results"]}
    assert by_name["Jimjar"]["published"] is True
    assert by_name["Sarith"]["published"] is False and "NPC_DRAFT_SIGNOFF_REQUIRED" in by_name["Sarith"]["reason"]


def test_range_all_json_none_published_reports_none(tmp_path):
    root, _ = _bootstrap_campaign(tmp_path, sign_names=())
    code, out, err = run_cli(_args(root, "--since", "1", "--until", "3", "--all"))
    assert code == 2, (out, err)
    payload = json.loads(out)
    assert payload["publication_status"] == "none"
    assert payload["all_published"] is False
    assert payload["published"] is False
    assert payload["published_count"] == 0
    assert payload["refused_count"] == 3
    assert payload["summary"] == "published 0, refused 3 (none)"


@pytest.mark.parametrize("as_symlink", [False, True])
def test_range_publish_refuses_when_remote_destination_is_designated(tmp_path, as_symlink):
    from pipelines.summary_native.delta.publication_remote import DESTINATION_REL

    root, _ = _bootstrap_campaign(tmp_path, sign_names=("Jimjar", "Eldeth", "Sarith"))
    dest = root / DESTINATION_REL
    if as_symlink:
        target = tmp_path / "external-dest.json"
        target.write_text("{}", encoding="utf-8")
        dest.symlink_to(target)
    else:
        dest.write_text("{}", encoding="utf-8")

    code, out, err = run_cli(_args(root, "--since", "1", "--until", "3", "--all"))
    assert code == 1
    payload = json.loads(out)
    assert payload["exit_code"] == 1
    assert DESTINATION_REL in payload["error"]
    assert DESTINATION_REL in err
    assert not (root / "docs/npcs/jimjar.md").exists()


@pytest.mark.parametrize("extra", [
    ["--since", "1", "--all"],
    ["--until", "3", "--all"],
    ["--since", "1", "--until", "3", "--all", "--preview-sha", "0" * 64],
])
def test_range_publish_rejects_partial_range_and_preview_sha(tmp_path, extra):
    root, _ = _bootstrap_campaign(tmp_path, sign_names=("Jimjar", "Eldeth", "Sarith"))
    code, out, _err = run_cli(_args(root, *extra))
    assert code == 2
    assert json.loads(out)["exit_code"] == 2
    assert not (root / "docs/npcs/jimjar.md").exists()


def test_range_bootstrap_hands_off_cleanly_to_remote_destination(tmp_path):
    from _delta_npc_support import git
    from pipelines.summary_native.delta.publication_remote import DESTINATION_REL

    root, _ = _bootstrap_campaign(tmp_path, sign_names=("Jimjar", "Eldeth", "Sarith"))
    # Step 1: initial bulk publish locally (zero prior published dossiers).
    code, out, err = run_cli(_args(root, "--since", "1", "--until", "3", "--all"))
    assert code == 0, (out, err)
    assert json.loads(out)["published_count"] == 3

    # Step 2: commit & push the imported baseline to a shared remote.
    remote = tmp_path / "remote.git"
    git(root, "init", "--quiet", "-b", "main")
    git(root, "config", "user.name", "GM")
    git(root, "config", "user.email", "gm@example.test")
    git(root, "add", "config", "docs")
    git(root, "commit", "--quiet", "-m", "Initial bulk NPC import")
    git(root, "clone", "--quiet", "--bare", str(root), str(remote))
    git(root, "remote", "add", "origin", str(remote))

    # Step 3: hand authority over to the shared remote branch.
    dc, dout, derr = run_cli([
        "delta", "npc", "destination", "--campaign-dir", str(root),
        "--remote", "origin", "--branch-ref", "refs/heads/main", "--json",
    ])
    assert dc == 0, (dout, derr)
    assert (root / DESTINATION_REL).is_file()

    # Step 4: one-way latch — local range publish is now refused.
    lc, lout, _lerr = run_cli(_args(root, "--since", "1", "--until", "3", "--all"))
    assert lc == 1
    assert DESTINATION_REL in json.loads(lout)["error"]

