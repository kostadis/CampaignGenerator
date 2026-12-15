"""Guardrails enforcing Constitution Principle XV: docs/core/architecture.md moves with the code.

Statically checks that:
- Every relative markdown link in docs/core/architecture.md resolves on disk.
- Retired artifacts (../../campaignlib.py, ui_config.yaml, /api/experimental) do not reappear.
- Every FastAPI router mounted via app.include_router(...) in server/main.py is represented.
- Every pipeline subpackage under pipelines/ is represented.
- Every top-level Vue route group in frontend/src/router.ts is represented.
- Core subsystems and entry docs remain linked.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCH_DOC = REPO_ROOT / "docs" / "core" / "architecture.md"
SERVER_MAIN = REPO_ROOT / "server" / "main.py"
PIPELINES_DIR = REPO_ROOT / "pipelines"
FRONTEND_ROUTER = REPO_ROOT / "frontend" / "src" / "router.ts"

# Matches standard markdown links [label](target), skipping code fences handled below.
_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_TOP_LEVEL_ROUTE_RE = re.compile(r"^ {4}path:\s*'(/[^']*)'", re.MULTILINE)


def _strip_fenced_code(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def _mounted_router_prefixes() -> list[str]:
    tree = ast.parse(SERVER_MAIN.read_text(encoding="utf-8"), filename=str(SERVER_MAIN))
    prefixes: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "include_router"):
            continue
        for kw in node.keywords:
            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                prefixes.append(kw.value.value)
    return prefixes


def test_all_relative_links_in_architecture_doc_resolve():
    text = _strip_fenced_code(ARCH_DOC.read_text(encoding="utf-8"))
    missing: list[tuple[str, Path]] = []
    for raw_target in _LINK_RE.findall(text):
        if raw_target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        rel_path = raw_target.split("#", 1)[0]
        if not rel_path:
            continue
        resolved = (ARCH_DOC.parent / rel_path).resolve()
        if not resolved.exists():
            missing.append((raw_target, resolved))
    assert not missing, (
        "Broken relative links in docs/core/architecture.md:\n"
        + "\n".join(f"  - {raw} -> {res}" for raw, res in missing)
    )


def test_architecture_doc_does_not_reference_retired_artifacts():
    text = ARCH_DOC.read_text(encoding="utf-8")
    assert "../../campaignlib.py" not in text
    assert "ui_config.yaml" not in text
    assert "/api/experimental" not in text


def test_every_mounted_router_in_server_main_is_documented():
    text = ARCH_DOC.read_text(encoding="utf-8")
    prefixes = _mounted_router_prefixes()
    assert prefixes, "Failed to parse any app.include_router(..., prefix=...) calls from server/main.py"
    missing = [prefix for prefix in prefixes if prefix not in text]
    assert not missing, (
        "Mounted FastAPI router prefix(es) in server/main.py missing from docs/core/architecture.md "
        f"(Constitution Principle XV): {missing}"
    )


def test_every_pipeline_subpackage_is_documented():
    text = ARCH_DOC.read_text(encoding="utf-8")
    subpackages = sorted(
        p.name
        for p in PIPELINES_DIR.iterdir()
        if p.is_dir() and not p.name.startswith("_") and (p / "__init__.py").exists()
    )
    assert subpackages, "Failed to discover pipeline subpackages under pipelines/"
    missing = [pkg for pkg in subpackages if pkg not in text]
    assert not missing, (
        "Pipeline subpackage(s) under pipelines/ missing from docs/core/architecture.md "
        f"(Constitution Principle XV): {missing}"
    )


def test_every_top_level_frontend_route_is_documented():
    text = ARCH_DOC.read_text(encoding="utf-8")
    routes = [
        r for r in _TOP_LEVEL_ROUTE_RE.findall(FRONTEND_ROUTER.read_text(encoding="utf-8"))
        if r != "/"
    ]
    assert routes, "Failed to parse top-level routes from frontend/src/router.ts"
    missing = [route for route in routes if route not in text]
    assert not missing, (
        "Top-level frontend route(s) in frontend/src/router.ts missing from docs/core/architecture.md "
        f"(Constitution Principle XV): {missing}"
    )


def test_architecture_doc_references_core_subsystems_and_entry_docs():
    text = ARCH_DOC.read_text(encoding="utf-8")
    expected = [
        "campaignlib/",
        "entity_registry",
        "event_spine",
        "thread_registry",
        "grounding_sections",
        "selection.py",
        "pipelines/ensemble",
        "pipelines/summary_native",
        "pipelines/cli.py",
        "docs/system/index.md",
        "flow-state-projections.md",
        "flow-ensemble.md",
        "ensemble_workflow.md",
        "mcp_servers.md",
    ]
    missing = [token for token in expected if token not in text]
    assert not missing, f"Missing expected subsystem/doc references: {missing}"
