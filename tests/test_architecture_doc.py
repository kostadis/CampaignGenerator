"""Guardrails preventing docs/core/architecture.md from drifting into broken links or retired artifacts (issue #215)."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCH_DOC = REPO_ROOT / "docs" / "core" / "architecture.md"

# Matches standard markdown links [label](target), skipping code fences handled below.
_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _strip_fenced_code(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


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
