"""What ``/api/setup/run/dnd-sheet`` puts on the command line (feature 008).

The router is a forwarder: it must pass ``--party-config`` through and, more
importantly, must **not** invent an output location. Under FR-017 an explicit
output path suppresses roster naming and archival, so a synthesised default
would leave the whole feature unreachable from the browser while looking like
it worked (D11). That is the single highest-risk line in the change, and it is
a negative property no manual click-through reliably catches.
"""

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.main import app  # noqa: E402

client = TestClient(app)

SETUP_ROUTER = Path(__file__).resolve().parent.parent / "server" / "routers" / "setup.py"


@pytest.fixture(autouse=True)
def _platform(tmp_path, monkeypatch):
    """The router reads ``app.state.platform`` (boot normally sets it). Wire a real one
    onto a scratch campaign so the file passes alone and in any order, instead of
    leaning on whichever earlier test happened to leave one on the global app."""
    from server.platform_config_service import PlatformConfigService

    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "config.yaml").write_text(
        "documents:\n  - label: world_state\n    path: docs/world_state.md\n", encoding="utf-8"
    )
    monkeypatch.setattr(app.state, "platform", PlatformConfigService(tmp_path), raising=False)


@pytest.fixture
def captured_cmd(monkeypatch):
    """The argv the router built, without running anything."""
    box = {}

    async def fake_stream_subprocess(cmd, cwd=None, env_extra=None, on_complete=None):
        box["cmd"] = cmd
        if on_complete:
            on_complete(0)
        return
        yield  # pragma: no cover

    monkeypatch.setattr("server.routers.setup.stream_subprocess", fake_stream_subprocess)
    return box


def _run(params: dict) -> list[str]:
    r = client.get("/api/setup/run/dnd-sheet", params=params)
    assert r.status_code == 200, r.text
    _ = r.text  # drain the stream so the generator actually runs
    return r


def test_party_config_is_forwarded(captured_cmd):
    _run({"pdfs": ["Soma.pdf"], "party_config": "config/party.yaml"})
    cmd = captured_cmd["cmd"]
    assert cmd[cmd.index("--party-config") + 1] == "config/party.yaml"


def test_no_output_location_is_sent_when_the_operator_set_none(captured_cmd):
    """The whole feature hinges on this: roster mode is only reachable when the
    router stays silent about where the file goes."""
    _run({"pdfs": ["Soma.pdf"], "party_config": "config/party.yaml"})
    cmd = captured_cmd["cmd"]
    assert "--output" not in cmd
    assert "--output-dir" not in cmd


def test_blank_output_fields_are_not_forwarded(captured_cmd):
    """An untouched form field arrives as an empty string, not as absent."""
    _run({"pdfs": ["Soma.pdf"], "party_config": "config/party.yaml",
          "output": "", "output_dir": "   "})
    cmd = captured_cmd["cmd"]
    assert "--output" not in cmd
    assert "--output-dir" not in cmd


def test_an_explicit_output_is_still_forwarded(captured_cmd):
    """FR-017 remains reachable — the operator can still override."""
    _run({"pdfs": ["Soma.pdf"], "output": "/tmp/soma.md"})
    cmd = captured_cmd["cmd"]
    assert cmd[cmd.index("--output") + 1] == "/tmp/soma.md"


def test_output_dir_is_forwarded_for_multiple_pdfs(captured_cmd):
    _run({"pdfs": ["A.pdf", "B.pdf"], "output_dir": "/tmp/out"})
    cmd = captured_cmd["cmd"]
    assert cmd[cmd.index("--output-dir") + 1] == "/tmp/out"
    assert "--output" not in cmd


def test_omitting_party_config_leaves_the_flag_off(captured_cmd):
    _run({"pdfs": ["Soma.pdf"], "output_dir": "/tmp/out"})
    assert "--party-config" not in captured_cmd["cmd"]


def test_the_router_contains_no_path_literals():
    """FR-020/Constitution VI: the router forwards flags. A default sheet
    directory here would be a second place the naming rule lives."""
    tree = ast.parse(SETUP_ROUTER.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "run_dnd_sheet"):
            literals = [
                n.value for n in ast.walk(node)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            ]
            for lit in literals:
                assert not lit.endswith(".md"), f"path literal in the router: {lit!r}"
                assert "docs/" not in lit, f"path literal in the router: {lit!r}"
                assert lit != "doc", "the CLI owns the legacy output-dir default"
            break
    else:  # pragma: no cover
        pytest.fail("run_dnd_sheet not found in server/routers/setup.py")


@pytest.fixture
def command_reference(monkeypatch):
    calls = []

    async def fake_stream_subprocess(cmd, *, cwd, save_run_log):
        calls.append((cmd, cwd, save_run_log))
        yield 'data: "Available CampaignGenerator commands\\n"\n\n'
        yield 'event: done\ndata: {"returncode":0}\n\n'

    monkeypatch.setattr("server.routers.setup.console_script", lambda name: f"/installed/{name}")
    monkeypatch.setattr("server.routers.setup.stream_subprocess", fake_stream_subprocess)
    return calls


def test_command_index_streams_fixed_cg_help_without_platform(monkeypatch, command_reference):
    monkeypatch.delattr(app.state, "platform", raising=False)
    response = client.get("/api/setup/command-index")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "Available CampaignGenerator commands" in response.text
    assert 'event: done\ndata: {"returncode":0}' in response.text
    assert command_reference == [(["/installed/cg", "--help"], str(Path.cwd()), False)]


@pytest.mark.parametrize(
    "options",
    [
        {"params": {"command": "prep"}},
        {"params": {"args": "--output /tmp/unexpected"}},
        {"json": {"command": "prep"}},
    ],
)
def test_command_index_rejects_invocation_overrides(command_reference, options):
    response = client.request("GET", "/api/setup/command-index", **options)

    assert response.status_code == 400
    assert not command_reference


def test_sheet_route_preserves_order_and_relays_cli_outcomes(monkeypatch, tmp_path):
    import json
    import subprocess

    party = tmp_path / "party"
    party.mkdir()
    roster = tmp_path / "config/party.yaml"
    roster.write_text(
        "characters:\n- name: Soma\n  sheet: party/Soma.md\n  dndbeyond_id: '4271883'\n"
    )
    valid = tmp_path / "account with spaces_4271883.PDF"
    renamed = tmp_path / "Soma.pdf"
    unknown = tmp_path / "account_123.PDF"
    for pdf in (valid, renamed, unknown):
        pdf.touch()
    monkeypatch.chdir(tmp_path)
    calls = []

    async def run_stubbed_cli(cmd, cwd=None):
        calls.append(cmd)
        script = (
            f"import sys; sys.path.insert(0, {str(SETUP_ROUTER.parents[2])!r}); "
            "from pipelines.content_ingest import dnd_sheet as cli; "
            "cli.client_from_args = lambda args: None; "
            "cli.pdf_to_markdown = lambda *a, **k: '# Other Character\\n'; "
            "cli.main()"
        )
        result = subprocess.run(
            [sys.executable, "-c", script, *cmd[1:]], cwd=cwd,
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 1, result.stderr
        yield f"data: {json.dumps(result.stderr)}\n\n"
        yield f'event: done\ndata: {{"returncode":{result.returncode}}}\n\n'

    monkeypatch.setattr("server.routers.setup.stream_subprocess", run_stubbed_cli)
    response = _run({"pdfs": list(map(str, (valid, renamed, unknown))), "party_config": str(roster)})

    assert calls[0][-4:] == ["--", str(valid), str(renamed), str(unknown)]
    assert f"Matched roster entry: Soma ({valid.name}" in response.text
    assert f"REFUSED {renamed.name}: use the original" in response.text
    assert f"REFUSED {unknown.name}: D&D Beyond ID 123 has no mapping" in response.text
    assert f"Saved to: {party / 'Soma.md'}" in response.text
    assert '"returncode":1' in response.text
    assert "# Soma\n" in (party / "Soma.md").read_text()
    assert not (tmp_path / "doc").exists()


def test_sheet_route_leaves_invalid_output_combination_for_cli_validation(captured_cmd):
    _run({"pdfs": ["A.pdf", "B.pdf"], "output": "soma.md"})
    cmd = captured_cmd["cmd"]
    assert cmd[cmd.index("--output") + 1] == "soma.md"
    assert cmd[-3:] == ["--", "A.pdf", "B.pdf"]


def test_empty_sheet_selection_never_launches_cli(captured_cmd):
    response = client.get("/api/setup/run/dnd-sheet", params={"pdfs": [" "]})
    assert response.status_code == 400
    assert "Select at least one PDF." in response.text
    assert captured_cmd == {}
