"""#342 — nothing may gate a run on whether a credential is *present*.

The deleted predicate was ``bool(os.environ["ANTHROPIC_API_KEY"])``, published
as ``api_key_present`` on ``GET /api/config/status`` and consumed by ten sites
in four Vue components. It could not be right, because it asked a global
question whose only true answer is per-run:

* four of the five supported backends (``dgx``, ``openrouter``,
  ``claude-code``, ``codex-cli``) never read that variable;
* ``claude-code`` wants it **absent** — ``campaignlib/api/backends.py`` strips
  it from the child env so billing lands on the subscription, not the API;
* any non-empty string satisfied it, so it measured presence, not validity.

Credentials are now checked by the backend that needs one, at call time. These
tests fail the build if the pre-flight predicate returns by copy-paste.
"""

from __future__ import annotations

import ast
import os
import re
from argparse import Namespace
from pathlib import Path

import pytest

import conftest

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"

# The env var may still be *named* — in a comment explaining why it is stripped,
# in a backend that legitimately reads it, in a docstring. What may not come
# back is a boolean about its presence being computed for the UI to branch on.
BANNED_IDENTIFIERS = ("apiKeyPresent", "api_key_present")


def _frontend_sources() -> list[Path]:
    files = [
        p
        for ext in ("*.vue", "*.ts")
        for p in FRONTEND_SRC.rglob(ext)
        if "node_modules" not in p.parts
    ]
    assert files, f"no frontend sources found under {FRONTEND_SRC}"
    return files


def test_frontend_holds_no_credential_presence_flag() -> None:
    offenders = [
        f"{p.relative_to(REPO_ROOT)}:{i}"
        for p in _frontend_sources()
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if any(name in line for name in BANNED_IDENTIFIERS)
    ]
    assert not offenders, (
        "#342: the UI must not carry a credential-presence flag. Found: "
        + ", ".join(offenders)
        + ". A backend that needs a credential refuses at call time — see "
        "campaignlib/api/client.py and backends.py."
    )


def test_no_component_branches_on_the_env_var_name() -> None:
    """A component may not re-derive the flag under a different name either."""
    pattern = re.compile(r"""["']ANTHROPIC_API_KEY["']""")
    offenders = [
        f"{p.relative_to(REPO_ROOT)}:{i}"
        for p in _frontend_sources()
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, (
        "#342: no frontend source may test ANTHROPIC_API_KEY as a value. "
        "Found: " + ", ".join(offenders)
    )


def test_server_config_exposes_no_api_key_probe() -> None:
    tree = ast.parse((REPO_ROOT / "server" / "config.py").read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "api_key_present" not in names, (
        "#342: server/config.py must not reintroduce api_key_present. "
        "Credential checks belong to the backend that needs them."
    )


def test_status_route_returns_no_credential_field() -> None:
    src = (REPO_ROOT / "server" / "routers" / "config_routes.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    status = next(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name == "get_status"
        ),
        None,
    )
    assert status is not None, "get_status disappeared from config_routes.py"
    keys = {
        k.value
        for node in ast.walk(status)
        if isinstance(node, ast.Dict)
        for k in node.keys
        if isinstance(k, ast.Constant) and isinstance(k.value, str)
    }
    assert "api_key_present" not in keys, (
        "#342: GET /api/config/status must not publish api_key_present — one "
        "global boolean cannot answer a per-backend, per-run question."
    )


def test_call_without_a_key_refuses_in_a_sentence(monkeypatch) -> None:
    """Deleting the UI gate is only safe because the call refuses cleanly.

    Without this the failure is an SDK authentication error raised mid-run —
    a traceback where the deleted button-disable used to be a message.
    """
    from campaignlib.api.client import _require_anthropic_credential

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    class NotOneOfOurAdapters:
        """Stands in for the real anthropic.Anthropic client."""

    with pytest.raises(SystemExit) as excinfo:
        _require_anthropic_credential(NotOneOfOurAdapters())
    message = str(excinfo.value)
    assert "ANTHROPIC_API_KEY" in message
    # It must name the way out, not just the problem — that is the whole
    # difference between this and the SDK's own error.
    assert "claude-code" in message and "dgx" in message


def test_keyless_backends_are_never_refused(monkeypatch) -> None:
    """The five adapters need no Anthropic credential and must not be asked."""
    from campaignlib.api.agy_cli import _AgyCliClient
    from campaignlib.api.backends import (
        _ClaudeCodeClient,
        _OpenAICompatClient,
        _OpenRouterClient,
    )
    from campaignlib.api.client import _require_anthropic_credential
    from campaignlib.api.codex_cli import _CodexCliClient

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for cls in (_ClaudeCodeClient, _OpenAICompatClient, _OpenRouterClient,
                _CodexCliClient, _AgyCliClient):
        # __new__ without __init__: this asserts the *dispatch*, not the
        # constructors, which reach endpoints and registries.
        _require_anthropic_credential(object.__new__(cls))


def test_codex_is_not_thinking_capable() -> None:
    """Keyless classification must not accidentally forward Anthropic extras."""
    from campaignlib.api.agy_cli import _AgyCliClient
    from campaignlib.api.client import _THINKING_EXTRA_CLIENTS
    from campaignlib.api.codex_cli import _CodexCliClient

    assert _CodexCliClient not in _THINKING_EXTRA_CLIENTS
    assert _AgyCliClient not in _THINKING_EXTRA_CLIENTS


def test_make_client_still_constructs_without_a_key(monkeypatch) -> None:
    """A client that is built and never used must not refuse (#342).

    Every ``--dump-only`` path in the grounding and ensemble CLIs constructs a
    client before it knows whether it will call one — that is the documented
    keyless subscription workflow. The check belongs at the call, not here.
    """
    from campaignlib.api.client import make_client

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("DGX_ENDPOINT", raising=False)
    monkeypatch.delenv("CG_BACKEND", raising=False)
    assert make_client() is not None


def test_every_anthropic_entry_point_is_guarded() -> None:
    """All four ways to reach the metered API call the guard.

    A fifth entry point added without it would restore the old failure mode
    silently, which is exactly how the deleted predicate accumulated ten
    inconsistent copies in the first place.
    """
    guarded = {"call_api", "call_api_with_tools", "stream_api", "submit_batch"}
    found = set()
    for rel in ("campaignlib/api/client.py", "campaignlib/api/batch.py"):
        tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name not in guarded:
                continue
            calls = {
                c.func.id
                for c in ast.walk(node)
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
            }
            if "_require_anthropic_credential" in calls:
                found.add(node.name)
    assert found == guarded, f"unguarded Anthropic entry points: {guarded - found}"


@pytest.mark.parametrize(
    "family,relative_path",
    [
        ("session-document", "session_doc/check_consistency.py"),
        ("prep-ingest-search", "pipelines/session_prep/prep.py"),
        ("grounding", "pipelines/grounding/planning.py"),
        ("ensemble", "pipelines/ensemble/extract_facts.py"),
    ],
)
def test_four_family_codex_child_receives_no_metered_credentials(
    monkeypatch, tmp_path, family, relative_path
):
    """The fake child path is keyless for every command family."""
    # Keep the family inventory import-safe while exercising the actual
    # process-backed adapter.  The representative source is intentionally
    # read, not imported, because DGX-only dependencies are optional.
    source = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
    assert "resolve_cli_model" in source

    from campaignlib.api.client import client_from_args
    from tests.helpers.fake_codex_cli import FakeCodexCli

    fake = FakeCodexCli(tmp_path, response=FakeCodexCli.direct(f"{family} ok"))
    fake.install(monkeypatch)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY"):
        monkeypatch.setenv(key, f"metered-{key.lower()}")

    args = Namespace(
        backend="codex-cli", endpoint=None, batch=False, model=None
    )
    client = client_from_args(args)
    response = client.messages.create(
        model=None,
        max_tokens=64,
        system=f"Credential gate for {family}",
        messages=[{"role": "user", "content": "return ok"}],
    )
    assert response.content[0].text == f"{family} ok"
    assert fake.last_call is not None
    assert all(key not in fake.last_call.env for key in (
        "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY"
    ))


def test_codex_child_failure_is_not_retried_as_anthropic(monkeypatch, tmp_path):
    """A Codex failure remains a Codex error even when no key is present."""
    from campaignlib.api.client import client_from_args
    from campaignlib.api.codex_cli import CodexCliError
    from tests.helpers.fake_codex_cli import FakeCodexCli

    fake = FakeCodexCli(
        tmp_path,
        response=FakeCodexCli.direct(
            "must not be used", returncode=31, stderr="subscription unavailable"
        ),
    )
    fake.install(monkeypatch)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CODEX_API_KEY", raising=False)

    client = client_from_args(
        Namespace(backend="codex-cli", endpoint=None, batch=False, model=None)
    )
    with pytest.raises(CodexCliError, match="exited 31"):
        client.messages.create(
            model=None,
            max_tokens=64,
            system="No provider fallback",
            messages=[{"role": "user", "content": "fail"}],
        )
    assert len(fake.calls) == 1


# =========================================================================
# #426 — the suite supplies its own credential, and absence stays testable
#
# 28 tests failed purely because the shell running pytest had no
# ANTHROPIC_API_KEY. They already mock the client; they just did not mock far
# enough up to clear the metered-API refusal. `tests/conftest.py` now sets a
# dummy value for every test.
#
# That default is only safe while the tests in THIS file — the ones that assert
# the refusal still exists — can still take it away. These pin both halves.
# =========================================================================

def test_the_suite_supplies_a_credential_by_default():
    """A test that manages nothing sees a key, so it cannot fail for the
    machine's lack of one."""
    assert os.environ.get("ANTHROPIC_API_KEY") == conftest.DUMMY_ANTHROPIC_KEY


def test_the_supplied_credential_cannot_be_a_real_one():
    """It must be recognisable as a test artifact if it ever surfaces in an
    error message or a recorded argv, and useless if it escapes."""
    value = conftest.DUMMY_ANTHROPIC_KEY
    assert "dummy" in value and "test" in value
    assert os.environ.get("ANTHROPIC_API_KEY") == value


def test_a_test_can_still_take_the_credential_away(monkeypatch):
    """The escape hatch the whole #342 guard depends on. Four tests above use
    it; if autouse ever won over `delenv`, they would silently stop asserting
    the refusal and this file would pass while guarding nothing."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert "ANTHROPIC_API_KEY" not in os.environ

    from campaignlib.api import client as client_mod
    with pytest.raises(SystemExit) as excinfo:
        client_mod._require_anthropic_credential(object())
    assert "ANTHROPIC_API_KEY" in str(excinfo.value)


def test_a_test_can_still_pin_its_own_credential(monkeypatch):
    """Three files already set their own value; the default must not fight
    them."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-something-else")
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-something-else"


# =========================================================================
# Spec 033 (T041) — the chunked grounding steps hold no credential gate
#
# `extract`, `synth` and `audit` each choose their own backend (a Spark for
# extraction, a subscription or hosted model for prose). Neither may ask
# whether an Anthropic key exists: each backend refuses for itself, at the call.
# =========================================================================

SUMMARY_NATIVE_MODEL_STEPS = ("extract", "synth", "audit")


@pytest.mark.parametrize("module", SUMMARY_NATIVE_MODEL_STEPS)
def test_summary_native_model_steps_check_no_credential_and_import_no_sdk(module) -> None:
    path = REPO_ROOT / "pipelines" / "summary_native" / f"{module}.py"
    assert path.exists(), f"{path.name}: a model step the list names must exist"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not any(a.name.split(".")[0] == "anthropic" for a in node.names), path.name
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] != "anthropic", path.name
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "ANTHROPIC_API_KEY" not in node.value, f"{path.name} names the credential: {node.value[:60]!r}"
        if isinstance(node, ast.Attribute):
            assert node.attr != "_require_anthropic_credential", path.name
        if isinstance(node, ast.Name):
            assert node.id not in BANNED_IDENTIFIERS, path.name


def test_extract_and_synth_run_with_no_anthropic_key(monkeypatch, tmp_path) -> None:
    from tests.conftest_state import extract_args, fake_models, run_cli, state_campaign

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    camp = state_campaign(tmp_path)
    fake_models(monkeypatch)
    rc, _, err = run_cli(extract_args(camp))
    assert rc == 0, err
    rc, _, err = run_cli(["synth", "campaign_state", "--config", str(camp / "config" / "config.yaml"),
                          "--summaries-dir", str(camp / "docs" / "summaries"), "--since", "2", "--until", "5"])
    assert rc == 0, err


def test_audit_runs_with_no_anthropic_key(monkeypatch, tmp_path) -> None:
    from tests.conftest_state import audit_args, fake_models, run_cli, state_campaign

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    camp = state_campaign(tmp_path)
    fake_models(monkeypatch)
    rc, out, err = run_cli(audit_args(camp))
    assert rc == 0, err
    assert "audit: 2 items" in out
