"""Tests for CLI view extensions on ``summary_native npc-lineage`` (#697):
- ``show --json``: rendered old->new unified diff (before sign-off) and predecessor lineage_preview
- ``status --json``: unfiltered published_slugs & saved plans, destination_configured, and --slug matching retired/predecessor slugs
- ``run()``: structured JSON error output on PublishRefusal / AuthorityError / ReviewStoreError
"""

from __future__ import annotations

import json

from pipelines.summary_native import cli as sn_cli
from pipelines.summary_native import npc_lineage_apply
from tests._lineage_support import DRAFT_OK, NEW_NAME, NEW_SLUG, OLD_SLUG, LineageWorld


def _run_json(capsys, argv: list[str]) -> tuple[int, dict]:
    rc = sn_cli.main(argv)
    out = capsys.readouterr().out.strip()
    return rc, json.loads(out) if out else {}


def test_show_json_includes_rendered_rename_diff_before_signoff_and_lineage_preview(tmp_path, capsys):
    w = LineageWorld(tmp_path, live_patch=True)
    plan = w.plan_rename(reason="canonical spelling ruling")

    rc, data = _run_json(capsys, [
        "npc-lineage", "show", "--campaign-dir", str(w.root), "--plan", plan.plan_id, "--json",
    ])
    assert rc == 0
    assert data["plan_id"] == plan.plan_id
    assert data["old"]["live_patched"] is True
    assert data["lineage_preview"] == []
    assert data["diff_error"] is None
    diff = data["diff"]
    assert isinstance(diff, str) and diff
    assert f"--- docs/npcs/{OLD_SLUG}.md" in diff
    assert f"+++ docs/npcs/{NEW_SLUG}.md" in diff
    # Rendered published dossier comparison: should show the live-patch removal and name change,
    # NOT falsely delete `## Secrets` as a raw draft/<stem>.md diff would.
    assert "-Live-patched after publication" in diff
    assert "-## Secrets" not in diff


def test_show_json_retire_diff_and_missing_old_after_publish(tmp_path, capsys):
    w = LineageWorld(tmp_path)
    plan = w.plan_retire(slug="jimjar", reason="duplicate entry")

    rc, before = _run_json(capsys, [
        "npc-lineage", "show", "--campaign-dir", str(w.root), "--plan", plan.plan_id, "--json",
    ])
    assert rc == 0
    assert before["diff_error"] is None
    assert "--- docs/npcs/jimjar.md" in before["diff"]
    assert "+++ /dev/null" in before["diff"]
    assert "-subject: Jimjar" in before["diff"]

    w.sign(plan)
    npc_lineage_apply.apply_local(w.root, plan.plan_id)

    rc, after = _run_json(capsys, [
        "npc-lineage", "show", "--campaign-dir", str(w.root), "--plan", plan.plan_id, "--json",
    ])
    assert rc == 0
    assert after["diff"] is None
    assert after["diff_error"]


def test_status_json_lists_published_slugs_plans_and_filters_retired_slug(tmp_path, capsys):
    w = LineageWorld(tmp_path, live_patch=True)
    rename_plan = w.plan_rename(reason="spelling")
    retire_plan = w.plan_retire(slug="jimjar", reason="duplicate")
    w.sign(retire_plan)
    npc_lineage_apply.apply_local(w.root, retire_plan.plan_id)

    rc, status = _run_json(capsys, [
        "npc-lineage", "status", "--campaign-dir", str(w.root), "--json",
    ])
    assert rc == 0
    assert status["destination_configured"] is False
    slugs = {s["slug"]: s for s in status["published_slugs"]}
    assert OLD_SLUG in slugs
    assert slugs[OLD_SLUG]["live_patched"] is True
    assert "jimjar" not in slugs

    plans = {p["plan_id"]: p for p in status["plans"]}
    assert plans[rename_plan.plan_id]["applied"] is False
    assert plans[rename_plan.plan_id]["kind"] == "rename"
    assert plans[rename_plan.plan_id]["new_slug"] == NEW_SLUG
    assert plans[rename_plan.plan_id]["new_name"] == NEW_NAME
    assert plans[retire_plan.plan_id]["applied"] is True
    assert plans[retire_plan.plan_id]["kind"] == "retire"

    # Filtering by a retired slug succeeds and keeps published_slugs/plans unfiltered.
    rc, filtered = _run_json(capsys, [
        "npc-lineage", "status", "--campaign-dir", str(w.root), "--slug", "jimjar", "--json",
    ])
    assert rc == 0
    assert len(filtered["retired"]) == 1
    assert filtered["retired"][0]["slug"] == "jimjar"
    assert [s["slug"] for s in filtered["published_slugs"]] == [OLD_SLUG]
    assert len(filtered["plans"]) == 2

    # Filtering by an unknown slug still refuses with structured JSON.
    rc, err = _run_json(capsys, [
        "npc-lineage", "status", "--campaign-dir", str(w.root), "--slug", "no-such-npc", "--json",
    ])
    assert rc == 1
    assert "NPC_LINEAGE_NOT_PUBLISHED" in err["error"]


def test_status_json_slug_matches_predecessor_in_rename_chain(tmp_path, capsys):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename(reason="spelling")
    w.sign(plan)
    npc_lineage_apply.apply_local(w.root, plan.plan_id, _draft_signoff_checker=DRAFT_OK)

    rc, filtered = _run_json(capsys, [
        "npc-lineage", "status", "--campaign-dir", str(w.root), "--slug", OLD_SLUG, "--json",
    ])
    assert rc == 0
    assert NEW_SLUG in filtered["lineage"]
    assert any(c["slug"] == OLD_SLUG for c in filtered["lineage"][NEW_SLUG])


def test_cli_json_emits_structured_error_on_review_store_error(tmp_path, capsys, monkeypatch):
    from pipelines.summary_native import cli_lineage
    from pipelines.summary_native.review.store import ReviewStoreError

    w = LineageWorld(tmp_path)
    plan = w.plan_retire(slug="jimjar", reason="duplicate")

    def _boom(_root, _args):
        raise ReviewStoreError("review store corrupt")

    monkeypatch.setitem(cli_lineage._LEAVES, "review", _boom)
    rc, err = _run_json(capsys, [
        "npc-lineage", "review", "--campaign-dir", str(w.root), "--plan", plan.plan_id, "--json",
    ])
    assert rc == 1
    assert err["error"] == "review store corrupt"
    assert err["exit_code"] == 1

