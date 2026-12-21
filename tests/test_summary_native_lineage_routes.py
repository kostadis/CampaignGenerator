"""Tests for ``/api/summary-native/npc-lineage`` subprocess router and
``/api/summary-native/delta/npc/destination`` ``lineage_plan`` forwarding (#697).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.routers import summary_native_delta, summary_native_lineage
from server.subprocess_runner import BoundedJSONError
from tests._lineage_support import NEW_NAME, NEW_SLUG, OLD_SLUG, LineageWorld


def _make_client(campaign_dir: Path, *, config_yaml: Path | None = None) -> TestClient:
    app = FastAPI()

    class _FakePlatform:
        def __init__(self):
            self.campaign_dir = campaign_dir
            self.config_path = config_yaml or (campaign_dir / "config" / "config.yaml")

    app.state.platform = _FakePlatform()
    app.include_router(summary_native_lineage.router, prefix="/api/summary-native/npc-lineage")
    app.include_router(summary_native_delta.router, prefix="/api/summary-native/delta")
    return TestClient(app)


def test_router_imports_nothing_from_pipelines():
    """Principle VI: CLI is the Engine, UI is a Face — zero pipelines imports in router."""
    src = Path(summary_native_lineage.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("pipelines"), f"forbidden import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("pipelines"), f"forbidden import: from {mod}"


def test_build_argv_flag_order_and_remote_uses_config():
    argv = summary_native_lineage.build_lineage_argv(
        ["plan", "rename"],
        campaign_dir="/tmp/camp",
        old="khalessa-draga",
        name="Khelessa Draga",
        since=2,
        until=70,
        npc_root=None,
        reason="ruling",
        json=True,
    )
    assert argv[1:4] == ["npc-lineage", "plan", "rename"]
    assert "--campaign-dir" in argv
    assert "--npc-root" not in argv
    assert argv[-1] == "--json"

    remote = summary_native_lineage.build_remote_publish_argv(
        config="/tmp/camp/config/config.yaml",
        lineage_plan="p-123",
        preview_sha="abc123",
        json=True,
    )
    assert remote[1] == "npc-publish"
    assert "--campaign-dir" not in remote
    assert remote[2:] == [
        "--config", "/tmp/camp/config/config.yaml",
        "--lineage-plan", "p-123",
        "--preview-sha", "abc123",
        "--json",
    ]
    # Verify emitted argv parses cleanly against the real summary_native CLI parser.
    from pipelines.summary_native import cli as sn_cli

    parsed = sn_cli.build_parser().parse_args(remote[1:])
    assert parsed.command == "npc-publish"
    assert parsed.config == "/tmp/camp/config/config.yaml"
    assert parsed.lineage_plan == "p-123"
    assert parsed.preview_sha == "abc123"
    assert parsed.json is True


def test_sign_requires_reviewer_and_remote_confirm_requires_preview_sha(tmp_path):
    client = _make_client(tmp_path)
    r = client.post("/api/summary-native/npc-lineage/plans/p1/sign", json={"reviewer": "   "})
    assert r.status_code == 400
    assert "reviewer" in r.json()["detail"].lower()

    r2 = client.post("/api/summary-native/npc-lineage/plans/p1/remote/confirm", json={"preview_sha": "  "})
    assert r2.status_code == 400
    assert "preview_sha" in r2.json()["detail"].lower()


def test_full_local_retire_lifecycle_via_http(tmp_path, monkeypatch):
    """End-to-end HTTP test using the real ``summary_native`` CLI in this worktree."""
    w = LineageWorld(tmp_path, live_patch=True)
    # Ensure subprocess invokes this worktree's module rather than a stale installed console_script.
    monkeypatch.setattr(
        summary_native_lineage,
        "_cli_prefix",
        lambda: [sys.executable, "-m", "pipelines.summary_native.cli"],
    )
    client = _make_client(w.root)

    st = client.get("/api/summary-native/npc-lineage/status")
    assert st.status_code == 200, st.text
    body = st.json()
    assert body["destination_configured"] is False
    assert {s["slug"] for s in body["published_slugs"]} == {OLD_SLUG, "jimjar"}

    created = client.post(
        "/api/summary-native/npc-lineage/plans/retire",
        json={"old": "jimjar", "reason": "duplicate entry"},
    )
    assert created.status_code == 200, created.text
    plan_id = created.json()["plan_id"]

    shown = client.get(f"/api/summary-native/npc-lineage/plans/{plan_id}")
    assert shown.status_code == 200, shown.text
    assert "--- docs/npcs/jimjar.md" in shown.json()["diff"]

    rev = client.post(f"/api/summary-native/npc-lineage/plans/{plan_id}/review")
    assert rev.status_code == 200, rev.text

    signed = client.post(
        f"/api/summary-native/npc-lineage/plans/{plan_id}/sign",
        json={"reviewer": "Kostadis"},
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["signed"] is True

    pub = client.post(f"/api/summary-native/npc-lineage/plans/{plan_id}/publish")
    assert pub.status_code == 200, pub.text
    assert pub.json()["retired"]["slug"] == "jimjar"

    after = client.get("/api/summary-native/npc-lineage/status?slug=jimjar")
    assert after.status_code == 200, after.text
    assert len(after.json()["retired"]) == 1
    assert after.json()["retired"][0]["slug"] == "jimjar"


def test_remote_confirm_409_unconfirmed_preserves_payload(tmp_path, monkeypatch):
    client = _make_client(tmp_path)

    async def _fake_run(argv, *, cwd=None, timeout_seconds=30.0):
        raise BoundedJSONError(
            "push ack lost",
            returncode=5,
            payload={"publication_status": "unconfirmed", "request_id": "req-42", "message": "push ack lost"},
        )

    monkeypatch.setattr(summary_native_lineage, "run_bounded_json", _fake_run)
    r = client.post(
        "/api/summary-native/npc-lineage/plans/p1/remote/confirm",
        json={"preview_sha": "deadbeef"},
    )
    assert r.status_code == 409
    data = r.json()
    assert data["publication_status"] == "unconfirmed"
    assert data["request_id"] == "req-42"


def test_delta_destination_forwards_lineage_plan(tmp_path, monkeypatch):
    argv = summary_native_delta.build_delta_argv(
        ["npc", "destination"],
        remote="origin",
        branch_ref="refs/heads/main",
        lineage_plan="plan-abc",
        json=True,
    )
    assert "--lineage-plan" in argv
    assert argv[argv.index("--lineage-plan") + 1] == "plan-abc"

    captured: list[list[str]] = []

    async def _fake_run(cmd, *, cwd=None, timeout_seconds=30.0):
        captured.append(cmd)
        return {"ok": True, "code": "OK", "message": "ok", "data": {"designated": True}}

    monkeypatch.setattr(summary_native_delta, "run_bounded_json", _fake_run)
    client = _make_client(tmp_path)
    r = client.post(
        "/api/summary-native/delta/npc/destination",
        json={"remote": "origin", "branch_ref": "refs/heads/main", "lineage_plan": "plan-abc"},
    )
    assert r.status_code == 200, r.text
    assert captured and "--lineage-plan" in captured[0]
    assert captured[0][captured[0].index("--lineage-plan") + 1] == "plan-abc"


def test_cli_preview_can_be_loaded_and_confirmed_via_http(tmp_path, monkeypatch, capsys):
    from pipelines.summary_native.delta import publication_correction
    from tests._npc_correction_support import CorrectionWorld

    world = CorrectionWorld(tmp_path, capsys)
    monkeypatch.setattr(summary_native_lineage, "_cli_prefix",
                        lambda: [sys.executable, "-m", "pipelines.summary_native.cli"])
    # The editable installation can point at the main checkout when a subprocess
    # starts in the campaign instead of the feature worktree.
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    client = _make_client(world.root)
    base = "/api/summary-native/npc-lineage/corrections"
    members = [dict(zip(("slug", "draft"), member.split("=", 1))) for member in world.members]
    selection = {"members": members, "cause_kind": "gm-ruling", "cause_ref": "Harper Seat"}
    refused = client.post(base + "/preflight", json=selection)
    assert refused.status_code == 422 and refused.json()["issues"]
    prepared = client.post(base + "/custody", json={"members": members})
    assert prepared.status_code == 200, prepared.text
    record = publication_correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    digest = record["preview_sha256"]
    assert client.get(f"{base}/preview/{digest}").json() == record
    assert client.post(base + "/preview", json=selection).json() == record
    confirmed = client.post(base + "/confirm", json={"preview_sha": digest})
    assert confirmed.status_code == 200 and confirmed.json()["published"], confirmed.text
