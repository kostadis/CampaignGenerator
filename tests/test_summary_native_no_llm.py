"""No model call anywhere in the deterministic layer of summary_native (T011).

Walks the AST, so a name in a docstring cannot fool it. Modules that do not
exist yet are skipped by name, but the ones that exist are asserted checked.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "pipelines" / "summary_native"
GUARDED = [
    "parse", "validate", "corpus", "duplicates", "select", "context", "compare", "resolve",
    # spec 032: every NPC module except npc_draft, which is the one model step.
    "npc_forms", "npc_link", "npc_verify", "npc_compose", "npc_publish", "npc_slug", "npc_authored",
    "freshness",
    # chunked drafting's deterministic half and the shared quote/citation primitives (T062)
    "npc_check", "npc_chunked", "npc_config",
    # spec 033: the deterministic half of the chunked state documents. `extract`, `synth` and
    # `audit` are the model steps (map, prose, judge) and are deliberately not listed.
    "notes", "state_sections", "key_npcs", "annotate", "audit_select", "pointers",
    # spec 034: party attribution, the level line and the party reference files are code, not a model step.
    "party_notes",
    # spec 034 US3: attaching thread notes to ratified threads and checking a model's groupings are code.
    # `thread_propose` is the model step around them and is deliberately not listed.
    "thread_attach", "thread_check",
    # spec 034 US4: checking a model's arc-score candidates is code; the calls are made in `synth`.
    "arc_check",
    # spec 041: noise classification of the NPC number/status checks is code.
    "noise",
    # spec 050: renaming or retiring a published dossier is publication bookkeeping, never a model step.
    "npc_lineage", "npc_lineage_apply",
    # spec 060: the excerpt-miss diagnostic reads raw extraction output and prints counts.
    "excerpt_misses",
]
FORBIDDEN_MODULES = ("anthropic", "campaignlib.api", "openai", "pipelines.ensemble")
FORBIDDEN_CALLS = ("make_client", "stream_api", "call_api", "client_from_args")


def _existing():
    return [(n, PKG / f"{n}.py") for n in GUARDED if (PKG / f"{n}.py").is_file()]


def test_guard_covers_the_modules_that_exist():
    names = {n for n, _ in _existing()}
    assert {"parse", "validate", "corpus", "select", "context", "compare"} <= names
    # Modules from spec 032 that exist are checked; those still to come are skipped by name.
    assert {"npc_slug", "npc_authored", "freshness", "npc_check", "npc_chunked", "npc_config", "npc_verify"} <= names
    assert "noise" in names  # spec 041
    assert {"npc_lineage", "npc_lineage_apply"} <= names  # spec 050
    assert "excerpt_misses" in names  # spec 060
    assert "npc_draft" not in GUARDED  # the model step, deliberately not guarded
    # Spec 033: every deterministic module of the chunked state documents exists and is checked.
    assert {"notes", "state_sections", "key_npcs", "annotate", "audit_select"} <= names
    # The model steps are not guarded: they are where the calls are made.
    assert {"extract", "synth", "audit", "thread_propose"}.isdisjoint(GUARDED)
    assert {"party_notes", "thread_attach", "thread_check", "arc_check"} <= names


@pytest.mark.parametrize("name,path", _existing(), ids=lambda v: v if isinstance(v, str) else "")
def test_module_makes_no_model_call(name, path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        mods = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""]
            if node.module == "campaignlib":
                mods += [f"campaignlib.{a.name}" for a in node.names]
        for m in mods:
            assert not any(m == f or m.startswith(f + ".") for f in FORBIDDEN_MODULES), (
                f"{path.name} imports {m}"
            )
        if isinstance(node, ast.Call):
            f = node.func
            called = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            assert called not in FORBIDDEN_CALLS, f"{path.name} calls {called}"


def test_promotion_modules_have_no_model_call_boundary():
    """Every release gate stays model-free."""
    paths = sorted((PKG / "promotion").glob("*.py"))
    assert paths and all(path.is_file() for path in paths)
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not module.startswith("campaignlib.api"), path
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("campaignlib.api"), path
            elif isinstance(node, ast.Call):
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                assert called not in FORBIDDEN_CALLS, f"{path} calls {called}"


def test_review_package_makes_no_model_call():
    """Review records human decisions; nothing in it may ask a model (spec 036)."""
    paths = sorted((PKG / "review").rglob("*.py"))
    assert {"store.py", "cli.py", "identity.py", "app.py", "custody.py"} <= {path.name for path in paths}
    assert "cards.py" in {path.name for path in paths}  # spec 043
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
                if node.module == "campaignlib":
                    mods += [f"campaignlib.{alias.name}" for alias in node.names]
            for module in mods:
                assert not any(module == f or module.startswith(f + ".") for f in FORBIDDEN_MODULES), (
                    f"{path} imports {module}"
                )
            if isinstance(node, ast.Call):
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                assert called not in FORBIDDEN_CALLS, f"{path} calls {called}"


EPISTEMIC_DETERMINISTIC_MODULES = (
    "__init__.py",
    "errors.py",
    "models.py",
    "lean_assets.py",
    "locks.py",
    "lean_runner.py",
    "vocab.py",
    "transpile.py",
    "service.py",
    "query.py",
)
EPISTEMIC_CLI_ALLOWED_API_IMPORTS = frozenset({
    "add_backend_args",
    "resolve_cli_agy_effort",
    "resolve_cli_claude_effort",
    "resolve_cli_claude_thinking",
    "resolve_cli_model",
    "resolve_cli_reasoning",
})


def test_epistemic_kernel_modules_make_no_model_call():
    """Epistemic kernel, transpiler, and lock modules stay forever model-free (specs 073 & 074).

    `extract.py` is the single model-invocation seam (`client_from_args` + `call_api` / `run_single_batch`),
    and `cli.py` imports parser/model-intent helpers (`add_backend_args`, `resolve_cli_model`) without
    constructing a client or calling an LLM API directly.
    """
    ep_dir = PKG / "epistemic"
    actual_files = {p.name for p in ep_dir.glob("*.py")}
    assert actual_files == {*EPISTEMIC_DETERMINISTIC_MODULES, "cli.py", "extract.py"}

    paths = [ep_dir / name for name in EPISTEMIC_DETERMINISTIC_MODULES]
    assert all(path.is_file() for path in paths)
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
                if node.module == "campaignlib":
                    mods += [f"campaignlib.{alias.name}" for alias in node.names]
            for module in mods:
                assert not any(module == f or module.startswith(f + ".") for f in FORBIDDEN_MODULES), (
                    f"{path} imports {module}"
                )
            if isinstance(node, ast.Call):
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                assert called not in FORBIDDEN_CALLS, f"{path} calls {called}"

    # `cli.py` registers backend flags and resolves CLI model intent, but makes zero client/model calls.
    cli_path = ep_dir / "cli.py"
    cli_tree = ast.parse(cli_path.read_text(encoding="utf-8"), filename=str(cli_path))
    for node in ast.walk(cli_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not any(alias.name == f or alias.name.startswith(f + ".") for f in FORBIDDEN_MODULES), (
                    f"{cli_path} imports {alias.name}"
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod.startswith("campaignlib.api"):
                imported = {alias.name for alias in node.names}
                assert imported <= EPISTEMIC_CLI_ALLOWED_API_IMPORTS, (
                    f"{cli_path} imports disallowed symbols from {mod}: {sorted(imported - EPISTEMIC_CLI_ALLOWED_API_IMPORTS)}"
                )
            else:
                assert not any(mod == f or mod.startswith(f + ".") for f in FORBIDDEN_MODULES), (
                    f"{cli_path} imports {mod}"
                )
        elif isinstance(node, ast.Call):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            assert called not in FORBIDDEN_CALLS, f"{cli_path} calls {called}"

    # `extract.py` routes exclusively through `campaignlib` (`client_from_args`), never SDKs or `make_client`.
    extract_path = ep_dir / "extract.py"
    extract_tree = ast.parse(extract_path.read_text(encoding="utf-8"), filename=str(extract_path))
    for node in ast.walk(extract_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("anthropic", "openai", "pipelines.ensemble")), (
                    f"{extract_path} imports {alias.name} directly"
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith(("anthropic", "openai", "pipelines.ensemble")), (
                f"{extract_path} imports from {mod} directly"
            )
        elif isinstance(node, ast.Call):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            assert called != "make_client", f"{extract_path} calls make_client directly"
