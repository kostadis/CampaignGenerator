"""Trusted local review routes preserve the CLI contract and lifecycle."""

from __future__ import annotations

import json
import asyncio
from pathlib import Path
import subprocess
import sys
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.platform_config_service import PlatformConfigService
from server.routers import review_routes
from server.subprocess_runner import BoundedJSONError


BASE = "/api/reviews"


def decision(note: str = "") -> dict:
    return {
        "item_id": "item-1",
        "item_revision": 1,
        "review_digest": "a" * 64,
        "expected_decision_revision": 0,
        "verdict": "approve",
        "disposition": "accept_no_change",
        "note": note,
    }


@pytest.fixture
def route_app(tmp_path: Path, monkeypatch):
    config = tmp_path / "config"
    config.mkdir()
    (config / "config.yaml").write_text("{}\n", encoding="utf-8")
    app = FastAPI()
    app.include_router(review_routes.router, prefix=BASE)
    app.state.platform = PlatformConfigService(tmp_path)
    calls: list[tuple[list[str], dict]] = []

    async def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return {
            "ok": True,
            "code": "TEST_OK",
            "message": "completed",
            "artifacts": [],
            "data": {"command": cmd[2:4]},
        }

    monkeypatch.setattr(review_routes, "run_bounded_json", fake_run)
    return app, tmp_path, calls


def test_all_us1_actions_use_fixed_bounded_cli_arrays_and_preserve_defaults(route_app):
    app, campaign, calls = route_app
    selection = campaign / "selection.json"
    selection.write_text('{"items":["item-1"]}', encoding="utf-8")
    bundle = campaign / "bundle.json"
    bundle.write_text("{}", encoding="utf-8")
    client = TestClient(app)

    requests = [
        ("post", f"{BASE}/init", {}),
        ("post", f"{BASE}/migrate", {"dry_run": True}),
        ("post", f"{BASE}/migrate", {"plan_sha256": "a" * 64}),
        ("post", f"{BASE}/recover", {"transaction": "transaction-1"}),
        ("post", f"{BASE}/create", {"kind": "npc_verification", "selection": "selection.json"}),
        ("get", BASE, None),
        ("get", f"{BASE}/review-1?item=item-1&cursor=item-0&limit=25", None),
        ("get", f"{BASE}/review-1/status", None),
        ("post", f"{BASE}/review-1/decisions", {
            "request_id": "request-1", "review_generation": 1, "reviewer": "GM",
            "decisions": [decision()],
        }),
        ("get", f"{BASE}/review-1/history?item=item-1", None),
        ("post", f"{BASE}/review-1/retract", {
            "event": "event-1", "expected_decision_revision": 1, "reason": "Renew review",
            "reviewer": "GM Two",
        }),
        ("post", f"{BASE}/review-1/export", {"selection": "selection.json"}),
        ("post", f"{BASE}/import", {"bundle": "bundle.json", "expected_generation": 1}),
        ("post", f"{BASE}/review-1/service/start", {
            "host": "127.0.0.1", "port": 8766, "origin": "http://127.0.0.1:8766",
        }),
        ("get", f"{BASE}/review-1/service/status", None),
        ("post", f"{BASE}/review-1/service/stop", {}),
        ("post", f"{BASE}/review-1/access/issue", {}),
        ("post", f"{BASE}/review-1/access/revoke", {"grant": "grant-1"}),
    ]
    for method, url, body in requests:
        response = getattr(client, method)(url, json=body) if body is not None else getattr(client, method)(url)
        assert response.status_code == 200, (method, url, response.text)

    assert len(calls) == len(requests)
    for command, kwargs in calls:
        assert command[1] == "review"
        assert command[-3:] == ["--campaign-dir", str(campaign), "--json"]
        assert kwargs["cwd"] == str(campaign)
        assert kwargs["save_run_log"] is False
        assert kwargs["timeout_seconds"] == 30
        assert kwargs["max_output_bytes"] == 8 * 1024 * 1024

    commands = [command for command, _ in calls]
    assert commands[0][2:-3] == ["init"]
    assert commands[1][2:-3] == ["migrate", "--dry-run"]
    assert commands[2][2:-3] == ["migrate", "--plan-sha256", "a" * 64]
    assert commands[3][2:-3] == ["recover", "transaction-1"]
    assert commands[4][2:-3] == [
        "create", "--kind", "npc_verification", "--selection", str(selection)
    ]
    assert commands[5][2:-3] == ["list"]
    assert commands[6][2:-3] == [
        "show", "review-1", "--item", "item-1", "--cursor", "item-0", "--limit", "25"
    ]
    assert commands[7][2:-3] == ["status", "review-1"]
    assert commands[8][2:-3] == ["decide", "review-1", "--decisions", "-"]
    sent = json.loads(calls[8][1]["stdin_bytes"])
    assert sent["version"] == 1 and sent["request_id"] == "request-1"
    assert commands[9][2:-3] == ["history", "review-1", "--item", "item-1"]
    assert commands[10][2:-3] == [
        "retract", "review-1", "--event", "event-1",
        "--expected-decision-revision", "1", "--reason", "Renew review", "--reviewer", "GM Two",
    ]
    assert commands[11][2:-3] == ["export", "review-1", "--selection", str(selection)]
    assert commands[12][2:-3] == [
        "import", "--bundle", str(bundle), "--expected-generation", "1"
    ]
    assert commands[13][2:-3] == [
        "service", "start", "review-1", "--host", "127.0.0.1",
        "--origin", "http://127.0.0.1:8766", "--port", "8766",
    ]
    assert commands[14][2:-3] == ["service", "status", "review-1"]
    assert commands[15][2:-3] == ["service", "stop", "review-1"]
    assert commands[16][2:-3] == ["access", "issue", "review-1"]
    assert commands[17][2:-3] == ["access", "revoke", "review-1", "--grant", "grant-1"]


def test_paths_cannot_retarget_the_local_server_campaign(route_app, tmp_path: Path):
    app, _campaign, calls = route_app
    outside = tmp_path.parent / "outside-selection.json"
    outside.write_text("{}", encoding="utf-8")

    response = TestClient(app).post(
        f"{BASE}/create",
        json={"kind": "npc_verification", "selection": str(outside)},
    )

    assert response.status_code == 400
    assert calls == []


def _refusing(monkeypatch, message: str, payload: dict | None):
    async def refuse(_cmd, **kwargs):
        assert kwargs["save_run_log"] is False
        raise BoundedJSONError(message, returncode=3, category="nonzero_exit", payload=payload)

    monkeypatch.setattr(review_routes, "run_bounded_json", refuse)


def test_bounded_failures_keep_stable_http_classes_without_run_logs(route_app, monkeypatch):
    app, _campaign, _calls = route_app
    message = "REVIEW_STALE_DECISION: decision revision changed"
    _refusing(monkeypatch, message, {"ok": False, "code": "REVIEW_STALE_DECISION", "message": message})
    response = TestClient(app).get(f"{BASE}/review-1/status")
    assert response.status_code == 409
    assert response.json() == {"ok": False, "code": "REVIEW_STALE_DECISION", "message": message}


@pytest.mark.parametrize(
    "code,status",
    [
        ("AUTH_PENDING_TRANSACTION", 423),
        ("AUTH_RECOVERY", 423),
        ("REVIEW_UNKNOWN_ITEM", 404),
        ("REVIEW_ACTION_MISMATCH", 422),
        ("REVIEW_SERVICE_REQUIRED", 400),
        ("REVIEW_KIND_PENDING", 400),
    ],
)
def test_local_refusals_reach_the_gm_with_their_own_code_and_message(route_app, monkeypatch, code, status):
    """The trusted local surface relays what the CLI said, e.g. the transaction id recovery needs."""
    app, _campaign, _calls = route_app
    message = f"{code}: recover with `summary_native review recover tx-0123`"
    _refusing(monkeypatch, message, {"ok": False, "code": code, "message": message})
    response = TestClient(app).get(f"{BASE}/review-1/status")
    assert response.status_code == status
    assert response.json() == {"ok": False, "code": code, "message": message}


def test_a_child_that_dies_without_an_envelope_reads_as_a_command_failure(route_app, monkeypatch):
    app, _campaign, _calls = route_app
    _refusing(monkeypatch, "command timed out", None)
    response = TestClient(app).get(f"{BASE}/review-1/status")
    assert response.status_code == 503
    assert response.json()["code"] == "REVIEW_COMMAND_FAILED"


def test_campaign_review_config_owns_route_bounds(route_app):
    app, campaign, calls = route_app
    (campaign / "config" / "review.yaml").write_text(
        "max_page_items: 2\n"
        "max_batch_decisions: 1\n"
        "max_note_chars: 3\n"
        "max_response_bytes: 2048\n"
        "command_timeout_seconds: 1.25\n",
        encoding="utf-8",
    )
    client = TestClient(app)

    assert client.get(f"{BASE}/review-1?limit=3").status_code == 400
    assert client.post(
        f"{BASE}/review-1/decisions",
        json={
            "request_id": "request-1",
            "review_generation": 1,
            "reviewer": "GM",
            "decisions": [decision("yes"), {**decision("no"), "item_id": "item-2"}],
        },
    ).status_code == 400
    assert client.post(
        f"{BASE}/review-1/decisions",
        json={
            "request_id": "request-2",
            "review_generation": 1,
            "reviewer": "GM",
            "decisions": [decision("long")],
        },
    ).status_code == 400
    assert client.post(
        f"{BASE}/review-1/retract",
        json={"event": "event-1", "expected_decision_revision": 1, "reason": "long", "reviewer": "GM"},
    ).status_code == 400

    assert client.get(f"{BASE}/review-1?limit=2").status_code == 200
    _command, kwargs = calls[-1]
    assert kwargs["timeout_seconds"] == 1.25
    assert kwargs["max_output_bytes"] == 2048


def test_recovery_then_status_uses_cli_truth_after_interrupted_save(route_app, monkeypatch):
    app, _campaign, calls = route_app
    recovered = False

    async def stateful(cmd, **kwargs):
        nonlocal recovered
        calls.append((cmd, kwargs))
        action = cmd[2]
        if action == "status":
            return {"ok": True, "data": {"pending_transaction": not recovered, "settled": 1 if recovered else 0}}
        if action == "recover":
            recovered = True
            return {"ok": True, "data": {"state": "committed"}}
        raise AssertionError(cmd)

    monkeypatch.setattr(review_routes, "run_bounded_json", stateful)
    client = TestClient(app)
    assert client.get(f"{BASE}/review-1/status").json()["data"]["pending_transaction"] is True
    assert client.post(f"{BASE}/recover", json={"transaction": "tx-interrupted"}).status_code == 200
    visible = client.get(f"{BASE}/review-1/status").json()["data"]
    assert visible == {"pending_transaction": False, "settled": 1}


def test_capability_link_is_returned_once_without_argv_or_run_log(route_app, monkeypatch):
    app, _campaign, calls = route_app
    secret = "capability-secret-only-in-response"

    async def issue(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return {"ok": True, "data": {"grant_id": "grant-1", "url": f"http://private/r/{secret}/"}}

    monkeypatch.setattr(review_routes, "run_bounded_json", issue)
    response = TestClient(app).post(f"{BASE}/review-1/access/issue", json={})

    assert response.json()["data"]["url"].endswith(f"/{secret}/")
    command, kwargs = calls[-1]
    assert secret not in " ".join(command)
    assert kwargs["save_run_log"] is False


def test_service_survives_client_disconnect_and_new_client_reads_status(route_app, monkeypatch):
    app, _campaign, calls = route_app
    running = False

    async def lifecycle(cmd, **kwargs):
        nonlocal running
        calls.append((cmd, kwargs))
        action = cmd[2:5]
        if action[:2] == ["service", "start"]:
            running = True
            return {"ok": True, "data": {"running": True}}
        if action[:2] == ["service", "status"]:
            return {"ok": True, "data": {"running": running}}
        raise AssertionError(cmd)

    monkeypatch.setattr(review_routes, "run_bounded_json", lifecycle)
    with TestClient(app) as browser:
        assert browser.post(
            f"{BASE}/review-1/service/start",
            json={"host": "127.0.0.1", "port": 8766, "origin": "http://127.0.0.1:8766"},
        ).status_code == 200
    # Closing the browser/SSE client is not a service-stop command. A fresh
    # client sees the service created by the bounded lifecycle operation.
    assert TestClient(app).get(f"{BASE}/review-1/service/status").json()["data"]["running"] is True
    assert not any(command[2:4] == ["service", "stop"] for command, _ in calls)


def test_main_application_registers_the_review_router():
    from server.main import app

    paths = app.openapi()["paths"]
    assert f"{BASE}/init" in paths
    assert f"{BASE}/{{review_id}}/service/start" in paths
    assert f"{BASE}/{{review_id}}/access/issue" in paths


def test_us2_through_us4_actions_preserve_every_typed_cli_flag(route_app):
    app, campaign, calls = route_app
    operation = campaign / "operation.json"
    operation.write_text("{}", encoding="utf-8")
    summaries = campaign / "summaries"
    summaries.mkdir()
    selection_digest = "b" * 64
    artifact_digest = "c" * 64
    client = TestClient(app)

    requests = [
        (f"{BASE}/dependencies/migrate", {"dry_run": True}),
        (f"{BASE}/dependencies/migrate", {"plan_sha256": "a" * 64}),
        (f"{BASE}/review-1/refresh", {"expected_generation": 7}),
        (f"{BASE}/review-1/findings?expected_generation=7", {"selection": "operation.json"}),
        (f"{BASE}/review-1/rerun/preview", {"selection": "operation.json", "mode": "unresolved"}),
        (f"{BASE}/review-1/rerun/preview", {"selection": "operation.json", "mode": "selected"}),
        (f"{BASE}/review-1/rerun/run", {"selection_sha256": selection_digest}),
        (f"{BASE}/review-1/correction/prepare", {
            "item": "item-1", "target_kind": "source", "replacement": "Exact replacement",
            "expected_decision_revision": 0, "summaries_dir": "summaries",
        }),
        (f"{BASE}/review-1/correction/apply", {
            "proposal": "correction-1", "proposal_sha256": artifact_digest,
            "summaries_dir": "summaries",
        }),
        (f"{BASE}/review-1/npc/sign", {
            "item": "npc-signoff-1", "draft_sha256": artifact_digest,
            "expected_decision_revision": 0, "reviewer": "GM",
        }),
        (f"{BASE}/review-1/document/sign", {
            "item": "document-1", "document_sha256": artifact_digest,
            "expected_decision_revision": 0, "reviewer": "GM",
        }),
        (f"{BASE}/review-1/identity/prepare", {
            "item": "pair-1", "expected_decision_revision": 0, "scope_kind": "global",
        }),
        (f"{BASE}/review-1/identity/prepare", {
            "item": "pair-1", "expected_decision_revision": 0,
            "scope_kind": "chapter", "scope_value": "7",
        }),
        (f"{BASE}/review-1/identity/apply", {
            "proposal": "identity-1", "proposal_sha256": artifact_digest,
        }),
        (f"{BASE}/review-1/identity/regenerate", {
            "receipt": "receipt-identity-1", "selection": "operation.json",
        }),
        (f"{BASE}/review-1/identity/guard/prepare", {
            "proposal": "identity-blocked-1", "reviewer": "GM", "note": "Explicitly retire guard",
        }),
        (f"{BASE}/review-1/identity/guard/apply", {
            "resolution": "guard-resolution-1", "resolution_sha256": artifact_digest,
        }),
    ]
    for url, body in requests:
        response = client.post(url, json=body)
        assert response.status_code == 200, (url, response.text)
    detail = client.get(f"{BASE}/review-1/identity/identity-1")
    assert detail.status_code == 200, detail.text
    resolution = client.get(f"{BASE}/review-1/identity/identity-1/resolution")
    assert resolution.status_code == 200, resolution.text

    command_parts = [command[2:-3] for command, _kwargs in calls]
    assert command_parts == [
        ["dependencies", "migrate", "--dry-run"],
        ["dependencies", "migrate", "--plan-sha256", "a" * 64],
        ["refresh", "review-1", "--expected-generation", "7"],
        ["finding", "add", "review-1", "--finding", str(operation), "--expected-generation", "7"],
        ["rerun", "preview", "review-1", "--selection", str(operation), "--mode", "unresolved"],
        ["rerun", "preview", "review-1", "--selection", str(operation), "--mode", "selected"],
        ["rerun", "run", "review-1", "--selection-sha256", selection_digest],
        [
            "correction", "prepare", "review-1", "--item", "item-1", "--target-kind", "source",
            "--replacement", "Exact replacement", "--expected-decision-revision", "0",
            "--summaries-dir", str(summaries),
        ],
        [
            "correction", "apply", "review-1", "--proposal", "correction-1",
            "--proposal-sha256", artifact_digest, "--summaries-dir", str(summaries),
        ],
        [
            "npc", "sign", "review-1", "--item", "npc-signoff-1", "--draft-sha256",
            artifact_digest, "--expected-decision-revision", "0", "--reviewer", "GM",
        ],
        [
            "document", "sign", "review-1", "--item", "document-1", "--document-sha256",
            artifact_digest, "--expected-decision-revision", "0", "--reviewer", "GM",
        ],
        [
            "identity", "prepare", "review-1", "--item", "pair-1",
            "--expected-decision-revision", "0", "--scope-kind", "global",
        ],
        [
            "identity", "prepare", "review-1", "--item", "pair-1",
            "--expected-decision-revision", "0", "--scope-kind", "chapter", "--scope-value", "7",
        ],
        [
            "identity", "apply", "review-1", "--proposal", "identity-1",
            "--proposal-sha256", artifact_digest,
        ],
        [
            "identity", "regenerate", "review-1", "--receipt", "receipt-identity-1",
            "--selection", str(operation),
        ],
        [
            "identity", "guard-prepare", "review-1", "--proposal", "identity-blocked-1",
            "--reviewer", "GM", "--note", "Explicitly retire guard",
        ],
        [
            "identity", "guard-apply", "review-1", "--resolution", "guard-resolution-1",
            "--resolution-sha256", artifact_digest,
        ],
        ["identity", "detail", "review-1", "--proposal", "identity-1"],
        ["identity", "resolution", "review-1", "--proposal", "identity-1"],
    ]
    assert all(kwargs["save_run_log"] is False for _command, kwargs in calls)


def test_identity_regeneration_execution_uses_long_running_local_sse(route_app, monkeypatch):
    app, campaign, calls = route_app
    selection = campaign / "regeneration.json"
    selection.write_text('{"paths":["docs/npcs/example.md"]}\n', encoding="utf-8")
    streamed = []

    async def fake_stream(command, **kwargs):
        streamed.append((command, kwargs))
        yield 'event: done\ndata: {"returncode":0}\n\n'

    monkeypatch.setattr(review_routes, "stream_subprocess", fake_stream)
    response = TestClient(app).post(
        f"{BASE}/review-1/identity/regenerate",
        json={"receipt": "receipt-1", "selection": selection.name, "execute": True},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: done" in response.text
    assert calls == []
    command, kwargs = streamed[0]
    assert command[2:-3] == [
        "identity", "regenerate", "review-1", "--receipt", "receipt-1",
        "--selection", str(selection), "--execute",
    ]
    assert kwargs["cwd"] == str(campaign)


def test_service_tls_and_grant_lifecycle_flags_are_visible_in_argv(route_app):
    app, campaign, calls = route_app
    cert = campaign / "review.crt"
    key = campaign / "review.key"
    cert.write_text("certificate", encoding="utf-8")
    key.write_text("key", encoding="utf-8")
    client = TestClient(app)

    assert client.post(f"{BASE}/review-1/service/start", json={
        "host": "100.64.0.10", "port": 9443, "origin": "https://review.example:9443",
        "tls_cert": cert.name, "tls_key": key.name,
    }).status_code == 200
    assert client.post(
        f"{BASE}/review-1/access/issue", json={"expires_in": 3600}
    ).status_code == 200
    assert client.post(
        f"{BASE}/review-1/access/revoke", json={"grant": "grant-1"}
    ).status_code == 200

    assert calls[0][0][2:-3] == [
        "service", "start", "review-1", "--host", "100.64.0.10",
        "--origin", "https://review.example:9443", "--port", "9443",
        "--tls-cert", str(cert), "--tls-key", str(key),
    ]
    assert calls[1][0][2:-3] == ["access", "issue", "review-1", "--expires-in", "3600"]
    assert calls[2][0][2:-3] == ["access", "revoke", "review-1", "--grant", "grant-1"]


def test_correction_interruption_remains_visible_until_explicit_recovery(route_app, monkeypatch):
    app, _campaign, calls = route_app
    recovered = False

    async def interrupted(cmd, **kwargs):
        nonlocal recovered
        calls.append((cmd, kwargs))
        operation = cmd[2:4]
        if operation == ["correction", "apply"]:
            return {"ok": False, "code": "REVIEW_RECOVERY_REQUIRED", "data": {"transaction": "tx-correction"}}
        if cmd[2] == "status":
            return {"ok": True, "data": {"pending_transaction": None if recovered else "tx-correction"}}
        if cmd[2] == "recover":
            recovered = True
            return {"ok": True, "data": {"state": "committed"}}
        raise AssertionError(cmd)

    monkeypatch.setattr(review_routes, "run_bounded_json", interrupted)
    client = TestClient(app)
    digest = "d" * 64
    applied = client.post(f"{BASE}/review-1/correction/apply", json={
        "proposal": "correction-1", "proposal_sha256": digest,
    })
    assert applied.json()["data"]["transaction"] == "tx-correction"
    assert client.get(f"{BASE}/review-1/status").json()["data"]["pending_transaction"] == "tx-correction"
    assert client.post(f"{BASE}/recover", json={"transaction": "tx-correction"}).status_code == 200
    assert client.get(f"{BASE}/review-1/status").json()["data"]["pending_transaction"] is None


def test_retired_document_publication_routes_relay_the_cli_refusal(route_app, monkeypatch):
    """The retired per-document routes run the CLI and relay its own refusal.

    They used to answer with a hand-built DOCUMENT_PROMOTION_RETIRED/410 the CLI
    never emits (contracts/cli-ui.md: the endpoints return the CLI's
    PROMOTION_WHOLE_BUNDLE_REQUIRED).
    """
    app, campaign, calls = route_app
    message = "PROMOTION_WHOLE_BUNDLE_REQUIRED: use `summary_native promote --since N --until N --review REVIEW --check-report REPORT --dry-run`"

    async def refused(cmd, **kwargs):
        calls.append((cmd, kwargs))
        payload = {"ok": False, "code": "PROMOTION_WHOLE_BUNDLE_REQUIRED", "message": message, "artifacts": [], "data": None}
        raise BoundedJSONError(message, returncode=2, category="nonzero_exit", payload=payload)

    monkeypatch.setattr(review_routes, "run_bounded_json", refused)
    client = TestClient(app)
    for action, flag in (("prepare", "--documents"), ("promote", "--proposals")):
        response = client.post(f"{BASE}/review-1/document/{action}", json={"selection": "operation.json"})
        assert response.status_code == 400
        assert response.json() == {"ok": False, "code": "PROMOTION_WHOLE_BUNDLE_REQUIRED", "message": message}
        assert calls[-1][0][2:-3] == ["document", action, "review-1", flag, str(campaign / "operation.json")]
    assert len(calls) == 2


def test_review_launcher_exposes_every_trusted_cli_control_and_binding():
    source = (
        Path(__file__).parents[1] / "frontend" / "src" / "components" / "ReviewLauncher.vue"
    ).read_text(encoding="utf-8")
    setup = (
        Path(__file__).parents[1] / "frontend" / "src" / "components" / "ReviewSetup.vue"
    ).read_text(encoding="utf-8")
    assert "<ReviewSetup" in source
    assert "/api/reviews/init" in setup
    assert "/api/summary-native/authority/init" in setup
    required_routes = {
        "authority migration": "request('/migrate','POST',{dry_run:true})",
        "dependency migration": "request('/dependencies/migrate','POST',{dry_run:true})",
        "list": "request('','GET')",
        "status": "/status`,'GET'",
        "pagination limit": "limit=${pageLimit}",
        "section offset": "&section_offset=${sectionOffset}",
        "create kind": "{kind:createKind,selection}",
        "document create": "/document/create`,'POST'",
        "record decision": "/decisions`,'POST'",
        "correction summaries dir": "summaries_dir:summariesDir",
        "pagination cursor": "&cursor=${encodeURIComponent(cursor)}",
        "history": "/history${historyItem?",
        "retract": "/retract`,'POST'",
        "export": "/export`,'POST'",
        "import": "request('/import','POST'",
        "refresh": "/refresh`,'POST'",
        "finding add": "/findings?expected_generation=${generation}",
        "rerun preview": "/rerun/preview`,'POST'",
        "rerun execute": "/rerun/run`,'POST'",
        "correction preview": "/correction/prepare`,'POST'",
        "correction apply": "/correction/apply`,'POST'",
        "NPC signoff": "/npc/sign`,'POST'",
        "document signoff": "/document/sign`,'POST'",
        "whole-bundle guidance": "Go to whole-bundle promotion",
        "retired document actions": "per-document prepare and promote actions are retired",
        "identity prepare": "/identity/prepare`,'POST'",
        "identity detail": "/identity/${encodeURIComponent(proposalId)}`,'GET'",
        "identity apply": "/identity/apply`,'POST'",
        "identity resolution": "/resolution`,'GET'",
        "identity regeneration": "/identity/regenerate`,'POST'",
        "guard resolution prepare": "/identity/guard/prepare`,'POST'",
        "guard resolution apply": "/identity/guard/apply`,'POST'",
        "grant issue": "/access/issue`,'POST'",
        "grant revoke": "/access/revoke`,'POST'",
        "service start": "/service/start`,'POST'",
        "service status": "/service/status`,'GET'",
        "service stop": "/service/stop`,'POST'",
        "recovery": "request('/recover','POST'",
    }
    missing = [name for name, marker in required_routes.items() if marker not in source]
    assert missing == []
    for binding in (
        "expected_decision_revision:decisionRevision",
        "expected_generation:generation",
        "tls_cert:tlsCert",
        "tls_key:tlsKey",
        "expires_in:expiresIn",
        "reason:retractReason,reviewer",
        "grant_id",
        "selection_sha256:selectionSha",
        "proposal_sha256:proposalSha",
        "reviewer",
    ):
        assert binding in source


def test_service_process_identity_rejects_zombie_and_reaps_owned_child(tmp_path: Path):
    from pipelines.summary_native.review import service

    process = subprocess.Popen([sys.executable, "-c", "pass"])
    try:
        state = None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                state = Path(f"/proc/{process.pid}/stat").read_text(encoding="utf-8").split()[2]
            except FileNotFoundError:
                break
            if state == "Z":
                break
            time.sleep(0.01)

        assert state == "Z"
        assert service._process_identity(process.pid) is None

        key = (str(tmp_path.resolve()), "review-1")
        service._OWNED_PROCESSES[key] = process
        service._reap_owned(tmp_path.resolve(), "review-1")
        assert key not in service._OWNED_PROCESSES
        assert process.returncode == 0
    finally:
        process.wait()


def test_summaries_dir_is_contained_like_every_other_browser_path(route_app, tmp_path: Path):
    """summaries_dir sets the root the correction guard admits, so it may not widen it."""
    app, campaign, calls = route_app
    outside = tmp_path.parent / "outside-summaries"
    outside.mkdir(exist_ok=True)
    client = TestClient(app)
    body = {
        "item": "item-1", "target_kind": "source", "replacement": "Exact replacement",
        "expected_decision_revision": 0,
    }
    for value in (str(outside), ".", str(campaign), "../"):
        response = client.post(f"{BASE}/review-1/correction/prepare", json={**body, "summaries_dir": value})
        assert response.status_code == 400, (value, response.text)
        response = client.post(f"{BASE}/review-1/correction/apply", json={
            "proposal": "correction-1", "proposal_sha256": "d" * 64, "summaries_dir": value,
        })
        assert response.status_code == 400, (value, response.text)
    assert calls == []


def test_document_create_section_offset_and_config_defaults_reach_the_cli(route_app):
    app, campaign, calls = route_app
    (campaign / "documents.json").write_text("{}", encoding="utf-8")
    client = TestClient(app)
    assert client.post(f"{BASE}/review-1/document/create", json={"selection": "documents.json"}).status_code == 200
    assert client.get(f"{BASE}/review-1?item=document-1&section_offset=65536").status_code == 200
    # No port means config/review.yaml's port; the route does not restate a default.
    assert client.post(f"{BASE}/review-1/service/start", json={
        "host": "127.0.0.1", "origin": "http://127.0.0.1:8766",
    }).status_code == 200
    assert [command[2:-3] for command, _kwargs in calls] == [
        ["document", "create", "review-1", "--selection", str(campaign / "documents.json")],
        ["show", "review-1", "--item", "document-1", "--section-offset", "65536"],
        ["service", "start", "review-1", "--host", "127.0.0.1", "--origin", "http://127.0.0.1:8766"],
    ]


def test_noise_routes_build_the_fixed_cli_argv(route_app):
    app, campaign, calls = route_app
    client = TestClient(app)
    assert client.get(f"{BASE}/review-1/noise").status_code == 200
    body = {"noise_class": "label", "verdict": "approve", "reviewer": "GM", "note": "labels are not facts"}
    assert client.post(f"{BASE}/review-1/noise/decide", json=body).status_code == 200
    assert client.post(f"{BASE}/review-1/noise/decide", json={**body, "verdict": "reject", "write": True}).status_code == 200
    tail = ["--campaign-dir", str(campaign), "--json"]
    decide = ["review", "noise", "decide", "review-1", "--class", "label", "--verdict"]
    assert [c[0][1:] for c in calls] == [
        ["review", "noise", "review-1", *tail],
        [*decide, "approve", "--reviewer", "GM", "--note", "labels are not facts", *tail],
        [*decide, "reject", "--reviewer", "GM", "--note", "labels are not facts", "--write", *tail],
    ]


def test_noise_decide_rejects_an_unknown_class_and_blank_fields_before_the_cli(route_app):
    app, _campaign, calls = route_app
    client = TestClient(app)
    ok = {"noise_class": "label", "verdict": "approve", "reviewer": "GM", "note": "n"}
    for bad in ({"noise_class": "everything"}, {"verdict": "discuss"}, {"reviewer": ""}, {"note": ""}, {"extra": 1}):
        assert client.post(f"{BASE}/review-1/noise/decide", json={**ok, **bad}).status_code == 422
    missing = {k: v for k, v in ok.items() if k != "noise_class"}
    assert client.post(f"{BASE}/review-1/noise/decide", json=missing).status_code == 422
    assert calls == []


@pytest.mark.parametrize(
    "code,status",
    [
        ("REVIEW_NOISE_UNKNOWN_CLASS", 400),
        ("REVIEW_NOISE_NOTHING_TO_DECIDE", 409),
        ("REVIEW_NOISE_NOTE_REQUIRED", 400),
        ("REVIEW_NOISE_NOTE_TOO_LONG", 400),
    ],
)
def test_noise_refusals_map_to_http_statuses(route_app, monkeypatch, code, status):
    app, _campaign, _calls = route_app
    message = f"{code}: refused"
    _refusing(monkeypatch, message, {"ok": False, "code": code, "message": message})
    body = {"noise_class": "label", "verdict": "approve", "reviewer": "GM", "note": "n"}
    response = TestClient(app).post(f"{BASE}/review-1/noise/decide", json=body)
    assert response.status_code == status and response.json()["code"] == code


def test_noise_request_accepts_every_class_and_status_maps_by_exact_code():
    from pipelines.summary_native import noise
    from server.routers import review_routes
    for cls in noise.CLASSES:
        review_routes.NoiseDecideRequest(noise_class=cls, verdict="approve", reviewer="r", note="n")
    for code, status in (("REVIEW_NOISE_UNKNOWN_CLASS", 400), ("REVIEW_NOISE_NOTHING_TO_DECIDE", 409),
                         ("REVIEW_NOISE_NOTE_REQUIRED", 400), ("REVIEW_NOISE_NOTE_TOO_LONG", 400)):
        assert review_routes._status_for(code) == status


CUSTODY_DATA = {
    "version": 1, "operation": "decide", "review_id": "review-1", "review_generation": 5,
    "changed_files": [{"path": "docs/x.md", "source_id": "draft-1", "role": "draft", "state": "changed",
                       "items": [{"item_id": "i1", "npc": "nug", "action": "signoff_npc_draft"}]}],
    "stale_items": [{"item_id": "i1", "npc": "nug", "paths": ["docs/x.md"]}],
    "by_npc": [{"npc": "nug", "item_ids": ["i1"], "paths": ["docs/x.md"]}],
    "remedy": {"command": "summary_native review refresh review-1 --expected-generation 5"},
}


def test_stale_custody_refusal_relays_data(route_app, monkeypatch):
    app, _campaign, _calls = route_app
    message = "REVIEW_STALE_CUSTODY: 1 source file(s) changed; 1 submitted item(s) depend on them; nothing was saved"
    _refusing(monkeypatch, message, {"ok": False, "code": "REVIEW_STALE_CUSTODY", "message": message,
                                     "data": CUSTODY_DATA})
    response = TestClient(app).get(f"{BASE}/review-1/status")
    assert response.status_code == 409
    assert response.json() == {"ok": False, "code": "REVIEW_STALE_CUSTODY", "message": message, "data": CUSTODY_DATA}
    _refusing(monkeypatch, message, {"ok": False, "code": "REVIEW_STALE_CUSTODY", "message": message, "data": "x"})
    assert "data" not in TestClient(app).get(f"{BASE}/review-1/status").json()


def test_status_route_relays_stale_by_npc(route_app, monkeypatch):
    app, _campaign, _calls = route_app
    status = {"review_id": "review-1", "generation": 5, "item_count": 3,
              "counts": {"pending": 3, "approved": 0, "rejected": 0, "discussed": 0, "withdrawn": 0, "stale": 0},
              "changed_files": [{"path": "docs/x.md", "role": "draft", "state": "changed", "stale_item_count": 1}],
              "stale_by_npc": [{"npc": "nug", "npc_key": "docs/x.md", "stale_item_count": 1,
                                "stale_item_ids": ["i1"], "changed_files": [{"path": "docs/x.md", "state": "changed"}]}]}

    async def ok(_cmd, **_kwargs):
        return {"ok": True, "code": "REVIEW_STATUS", "message": "ok", "artifacts": [], "data": status}

    monkeypatch.setattr(review_routes, "run_bounded_json", ok)
    body = TestClient(app).get(f"{BASE}/review-1/status").json()
    assert body["data"] == status


# ---- spec 043 US6: card packet routes -------------------------------------------------------

def test_cards_export_builds_the_contract_argv(route_app):
    app, campaign, calls = route_app
    client = TestClient(app)
    response = client.post(f"{BASE}/review-1/cards/export", json={"items": ["a"], "actions": ["review_presentation"]})
    assert response.status_code == 200
    assert calls[-1][0][2:] == [
        "cards", "export", "review-1", "--item", "a", "--action", "review_presentation",
        "--campaign-dir", str(campaign), "--json",
    ]
    assert calls[-1][1]["save_run_log"] is False
    assert client.post(f"{BASE}/review-1/cards/export", json={}).status_code == 200
    assert calls[-1][0][2:] == ["cards", "export", "review-1", "--campaign-dir", str(campaign), "--json"]


def test_cards_decide_builds_the_contract_argv(route_app):
    app, campaign, calls = route_app
    decisions = campaign / "decisions.json"
    decisions.write_text("{}", encoding="utf-8")
    client = TestClient(app)
    body = {"decisions_path": "decisions.json", "reviewer": "GM", "write": False, "plan_sha256": None}
    assert client.post(f"{BASE}/review-1/cards/decide", json=body).status_code == 200
    assert calls[-1][0][2:] == [
        "cards", "decide", "review-1", "--decisions", str(decisions), "--reviewer", "GM",
        "--campaign-dir", str(campaign), "--json",
    ]
    body = {**body, "write": True, "plan_sha256": "b" * 64}
    assert client.post(f"{BASE}/review-1/cards/decide", json=body).status_code == 200
    assert calls[-1][0][2:] == [
        "cards", "decide", "review-1", "--decisions", str(decisions), "--reviewer", "GM",
        "--write", "--plan-sha256", "b" * 64, "--campaign-dir", str(campaign), "--json",
    ]
    # The route does not police write-without-plan; the CLI refuses it (one home for the rule).
    assert client.post(f"{BASE}/review-1/cards/decide", json={**body, "plan_sha256": None}).status_code == 200
    assert "--write" in calls[-1][0] and "--plan-sha256" not in calls[-1][0]


def test_cards_decide_refuses_a_path_outside_or_missing_before_any_run(route_app, tmp_path: Path):
    app, _campaign, calls = route_app
    outside = tmp_path.parent / "outside-decisions.json"
    outside.write_text("{}", encoding="utf-8")
    client = TestClient(app)
    for path in (str(outside), "missing.json"):
        response = client.post(f"{BASE}/review-1/cards/decide", json={"decisions_path": path, "reviewer": "GM", "write": False})
        assert response.status_code == 400
    assert calls == []


def test_cards_bodies_forbid_extra_fields(route_app):
    app, campaign, calls = route_app
    (campaign / "d.json").write_text("{}", encoding="utf-8")
    client = TestClient(app)
    assert client.post(f"{BASE}/review-1/cards/export", json={"items": [], "bogus": 1}).status_code == 422
    assert client.post(f"{BASE}/review-1/cards/decide",
                       json={"decisions_path": "d.json", "reviewer": "GM", "write": False, "bogus": 1}).status_code == 422
    assert calls == []


@pytest.mark.parametrize(
    "code,status",
    [
        ("REVIEW_CARDS_PACKET_UNKNOWN", 404),
        ("REVIEW_CARDS_PACKET_STALE", 409),
        ("REVIEW_CARDS_MEMBER_STALE", 409),
        ("REVIEW_CARDS_PACKET_CONFLICT", 409),
        ("REVIEW_CARDS_REVIEW_MISMATCH", 422),
        ("REVIEW_CARDS_MEMBER_MISMATCH", 422),
        ("REVIEW_CARDS_FINGERPRINT_MISMATCH", 422),
        ("REVIEW_CARDS_PLAN_CHANGED", 409),
        ("REVIEW_CARDS_PLAN_REQUIRED", 400),
        ("REVIEW_CARDS_NOTHING_TO_EXPORT", 400),
    ],
)
def test_cards_codes_map_to_the_contract_statuses(route_app, monkeypatch, code, status):
    app, _campaign, _calls = route_app
    message = f"{code}: refused"
    _refusing(monkeypatch, message, {"ok": False, "code": code, "message": message, "data": {"x": 1}})
    response = TestClient(app).post(f"{BASE}/review-1/cards/export", json={})
    assert response.status_code == status
    assert response.json() == {"ok": False, "code": code, "message": message, "data": {"x": 1}}


def test_fresh_campaign_exposes_ordered_review_setup(route_app, monkeypatch):
    import contextlib
    import io

    import httpx

    from pipelines.summary_native.cli import main
    from server.routers import summary_native

    app, root, _calls = route_app
    app.include_router(summary_native.router, prefix="/api/summary-native")

    async def run_cli(argv, **kwargs):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(argv[1:])
        payload = json.loads(stdout.getvalue())
        if code:
            raise BoundedJSONError(payload["message"], returncode=code, category="nonzero_exit", payload=payload)
        return payload

    monkeypatch.setattr(review_routes, "run_bounded_json", run_cli)
    monkeypatch.setattr(summary_native, "run_bounded_json", run_cli)
    (root / "selection.json").write_text('{"dossiers": [{"id": "npc"}]}')

    async def ordered_setup():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            response = await client.get(f"{BASE}/setup")
            assert response.json() == {"authority_initialized": False, "review_initialized": False}
            assert not (root / "docs").exists()
            response = await client.post(f"{BASE}/create", json={"kind": "npc_verification", "selection": "selection.json"})
            assert response.status_code == 409
            assert response.json()["code"] == "REVIEW_NOT_INITIALIZED"
            assert "run review init" in response.json()["message"]
            response = await client.post(f"{BASE}/init", json={})
            assert response.status_code == 409
            assert response.json()["code"] == "REVIEW_AUTHORITY_REQUIRED"
            assert "initialize authority" in response.json()["message"]
            response = await client.post("/api/summary-native/authority/init", json={}, headers={"Accept": "application/json"})
            assert response.status_code == 200, response.text
            response = await client.get(f"{BASE}/setup")
            assert response.json() == {"authority_initialized": True, "review_initialized": False}
            response = await client.post(f"{BASE}/init", json={})
            assert response.status_code == 200, response.text
            response = await client.get(f"{BASE}/setup")
            assert response.json() == {"authority_initialized": True, "review_initialized": True}

    asyncio.run(ordered_setup())


def test_review_route_reverifies_the_dossier_after_history_evidence_and_prose_edits(route_app, monkeypatch):
    from contextlib import redirect_stdout
    from io import StringIO

    from pipelines.summary_native.authority import AuthorityLedger
    from pipelines.summary_native.authority_apply import initialize_ledger
    from pipelines.summary_native.cli import main
    from pipelines.summary_native.review.store import read_snapshot

    app, campaign, _calls = route_app

    async def local_cli(cmd, **_kwargs):
        stream = StringIO()
        with redirect_stdout(stream):
            main(cmd[1:])
        return json.loads(stream.getvalue())

    monkeypatch.setattr(review_routes, "run_bounded_json", local_cli)
    initialize_ledger(campaign, AuthorityLedger(version=2, campaign="review-routes", revision=1), actor="test")
    client = TestClient(app)
    assert client.post(f"{BASE}/init", json={}).status_code == 200
    draft = campaign / "warden.md"
    evidence = campaign / "evidence.md"
    summary = campaign / "summary.md"
    draft.write_text("""## Identity

The third simulacrum guarded the vault. [ch 002 / entry]

## History with the Party

- The second simulacrum guarded the vault. [ch 002 / entry]
""")
    evidence.write_text("""## Chapter 002

### Entry — Warden

The second simulacrum guarded the vault.
""")
    summary.write_text("# Chapter 2\n")
    (campaign / "selection.json").write_text(json.dumps({"dossiers": [{
        "id": "warden", "npc": "Warden", "draft_path": draft.name,
        "evidence_path": evidence.name, "summary_paths": [summary.name],
    }]}))

    def verify_in_launcher():
        response = client.post(f"{BASE}/create", json={
            "kind": "npc_verification", "selection": "selection.json",
        })
        assert response.status_code == 200, response.text
        review_id = response.json()["data"]["review_id"]
        _manifest, _custody, items = read_snapshot(campaign, review_id)
        return review_id, [item for item in items if item.diagnostics[0].legacy_code == "ordinal-inconsistency"]

    review_id, items = verify_in_launcher()
    finding, = items
    assert finding.diagnostics[0].details["checked_bullet"].startswith("- The second")
    assert finding.locator.display_line == 3

    draft.write_text(draft.read_text().replace("second simulacrum guarded the vault", "second simulacrum waited nearby"))
    refreshed = client.post(f"{BASE}/{review_id}/refresh", json={"expected_generation": 1})
    assert refreshed.status_code == 200, refreshed.text
    assert finding.item_id in refreshed.json()["data"]["stale_item_ids"]
    _, items = verify_in_launcher()
    finding, = items
    assert not finding.diagnostics[0].details["checked_bullet"]

    evidence.write_text(evidence.read_text().replace("second simulacrum guarded the vault", "third simulacrum guarded the vault"))
    _, items = verify_in_launcher()
    finding, = items
    assert finding.locator.display_line == 7

    draft.write_text(draft.read_text().replace("second simulacrum waited nearby", "third simulacrum guarded the vault"))
    assert verify_in_launcher()[1] == []
