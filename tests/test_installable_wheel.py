"""Release smoke for the artifact users actually install (issue #494)."""

from __future__ import annotations

import hashlib
import json
import re
from configparser import ConfigParser
from dataclasses import replace
from pathlib import Path

import pytest

from helpers.installed_distribution import InstalledDistribution, build_installed_distribution


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> InstalledDistribution:
    return build_installed_distribution(tmp_path_factory.mktemp("installed-wheel"))


def _installed_files(installed: InstalledDistribution) -> dict[str, str]:
    result = installed.run(
        str(installed.python), "-c",
        "import campaignlib; print(campaignlib.__file__)",
    )
    site = Path(result.stdout.strip()).resolve().parent.parent
    package_names = (
        "campaignlib", "session_doc", "server", "pipelines", "entity_registry",
        "scabard_sdk", "provenance",
    )
    return {
        str(path.relative_to(site)): hashlib.sha256(path.read_bytes()).hexdigest()
        for name in package_names
        for path in (site / name).rglob("*")
        if path.is_file()
    }


def test_wheel_contains_shipped_resources(installed: InstalledDistribution) -> None:
    members = installed.members()
    assert "session_doc/review/reviewer.html" in members
    assert "campaignlib/resources/system_prompt.md" in members
    assert "campaignlib/resources/agents/citation_rules_extract.md" in members
    assert not any(member.startswith("frontend/") for member in members)


def test_imports_and_commands_work_away_from_checkout(installed: InstalledDistribution) -> None:
    installed.run(
        str(installed.python), "-c",
        "import campaignlib, session_doc, pipelines, entity_registry, provenance",
    )
    installed.run(
        str(installed.python), "-c",
        "import pipelines.ensemble.ensemble, pipelines.ensemble.ensemble_batch, "
        "pipelines.ensemble.ensemble_extract, pipelines.grounding.grounding_sections, "
        "pipelines.grounding.event_spine, pipelines.grounding.thread_registry, "
        "pipelines.grounding.build_recent_events, server.routers.connections, "
        "server.routers.scene_editor",
    )
    for command in ("registry", "distill", "sd_verify_quotes"):
        installed.run(str(installed.scripts / command), "--help")
    for command in ("ensemble", "ensemble_batch", "grounding_sections"):
        installed.run(str(installed.scripts / command), "--help")
    installed.run(str(installed.scripts / "migrate"), "wiring", "--help")


def test_installed_command_writes_only_to_workspace(installed: InstalledDistribution) -> None:
    before = _installed_files(installed)
    workspace = installed.away / "workspace"
    installed.run(str(installed.scripts / "new_workspace"), str(workspace))
    assert (workspace / "config" / "config.yaml").is_file()
    assert _installed_files(installed) == before


def test_installed_campaign_prompt_override_and_fallback(installed: InstalledDistribution) -> None:
    prompt = installed.away / "config" / "agents" / "citation_rules_extract.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("LOCAL OVERRIDE\n", encoding="utf-8")
    probe = (
        "from campaignlib import load_agent_prompt; "
        "print(load_agent_prompt('citation_rules_extract').strip())"
    )
    assert installed.run(str(installed.python), "-c", probe).stdout.strip() == "LOCAL OVERRIDE"
    prompt.unlink()
    assert installed.run(str(installed.python), "-c", probe).stdout.strip() != "LOCAL OVERRIDE"


def test_installed_copy_reads_explicit_external_wiring(installed: InstalledDistribution) -> None:
    wiring = installed.away / "wiring.yaml"
    wiring.write_text("dgx_endpoint: http://example.invalid:8000\n", encoding="utf-8")
    result = installed.run(
        str(installed.python), "-c",
        "from campaignlib import wiring_get; print(wiring_get('dgx_endpoint'))",
        env_extra={"MNEME_WIRING": str(wiring)},
    )
    assert result.stdout.strip() == "http://example.invalid:8000"


def test_installed_migrator_moves_temporary_legacy_wiring(installed: InstalledDistribution) -> None:
    checkout = installed.away / "old-checkout"
    source = checkout / "config" / "wiring.yaml"
    source.parent.mkdir(parents=True)
    source.write_text("dgx_endpoint: http://example.invalid:9000\n", encoding="utf-8")
    target = installed.away / "new-config" / "wiring.yaml"
    installed.run(
        str(installed.scripts / "migrate"),
        "wiring",
        "--source-checkout", str(checkout), "--target", str(target),
    )
    assert not source.exists() and target.is_file()
    result = installed.run(
        str(installed.python), "-c",
        "from campaignlib import wiring_get; print(wiring_get('dgx_endpoint'))",
        env_extra={"MNEME_WIRING": str(target)},
    )
    assert result.stdout.strip() == "http://example.invalid:9000"


def test_cg_index_matches_declared_and_installed_commands(
    installed: InstalledDistribution, tmp_path: Path
) -> None:
    isolated = replace(installed, away=tmp_path)
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    scripts = re.search(
        r"^\[project\.scripts\][ \t]*\n[^\[]*", pyproject.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert scripts is not None
    # Read just the flat script declarations to keep the test compatible with
    # Python 3.10 without adding a TOML dependency to the installed CLI.
    declarations = ConfigParser(interpolation=None)
    declarations.optionxform = str
    declarations.read_string(scripts[0])
    declared_names = sorted(name.strip("'\"") for name in declarations["project.scripts"])
    assert "cg" in declared_names

    probe = (
        "from importlib.metadata import distribution; import json; "
        "print(json.dumps(sorted(e.name for e in distribution('campaigngenerator').entry_points "
        "if e.group == 'console_scripts')))"
    )
    installed_names = json.loads(isolated.run(str(isolated.python), "-c", probe).stdout)
    assert installed_names == declared_names
    assert all((isolated.scripts / name).is_file() for name in declared_names)

    cg = str(isolated.scripts / "cg")
    help_output = isolated.run(cg, "--help", timeout=10).stdout
    assert isolated.run(cg, timeout=10).stdout == help_output
    listed_names = re.findall(r"^  (\S+) {2,}\S", help_output, re.MULTILINE)
    assert sorted(listed_names) == [name for name in declared_names if name != "cg"]


@pytest.mark.parametrize(
    "command, arguments",
    [
        ("prep", ("--help",)),
        ("registry", ("check", "--help")),
        ("story_decision", ("answered", "--help")),
    ],
)
def test_cg_installed_help_matches_standalone(
    installed: InstalledDistribution, command: str, arguments: tuple[str, ...]
) -> None:
    standalone = installed.run(str(installed.scripts / command), *arguments, timeout=10)
    umbrella = installed.run(str(installed.scripts / "cg"), command, *arguments, timeout=10)
    assert (umbrella.returncode, umbrella.stdout, umbrella.stderr) == (
        standalone.returncode, standalone.stdout, standalone.stderr
    )


def test_cg_installed_execution_and_rejected_arguments_match_standalone(
    installed: InstalledDistribution, tmp_path: Path
) -> None:
    isolated = replace(installed, away=tmp_path)
    registry = str(isolated.scripts / "registry")
    cg = str(isolated.scripts / "cg")
    campaign = "campaign with spaces"
    isolated.run(registry, "init", campaign)

    standalone = isolated.run(registry, "check", campaign)
    umbrella = isolated.run(cg, "registry", "check", campaign)
    assert "Summary:" in standalone.stdout
    assert (umbrella.returncode, umbrella.stdout, umbrella.stderr) == (
        standalone.returncode, standalone.stdout, standalone.stderr
    )

    arguments = (
        "answered", "--campaign-dir", campaign, "--move-id", "m1",
        "--prep-date", "2026-11-28", "--unknown-flag",
    )
    standalone = isolated.run(str(isolated.scripts / "story_decision"), *arguments, check=False)
    umbrella = isolated.run(cg, "story_decision", *arguments, check=False)
    assert standalone.returncode == 2
    assert "unrecognized arguments: --unknown-flag" in standalone.stderr
    assert (umbrella.returncode, umbrella.stdout, umbrella.stderr) == (
        standalone.returncode, standalone.stdout, standalone.stderr
    )


@pytest.mark.parametrize("command", ["registry_mcp", "provenance_mcp", "mcp_server", "kanka_mcp"])
def test_cg_installed_mcp_help_returns_without_starting_server(
    installed: InstalledDistribution, command: str
) -> None:
    result = installed.run(str(installed.scripts / "cg"), command, "--help", timeout=10)
    assert f"cg {command}" in result.stdout
    assert "MCP" in result.stdout


def test_cg_installed_unknown_command_points_to_index(installed: InstalledDistribution) -> None:
    cg = str(installed.scripts / "cg")
    result = installed.run(cg, "does-not-exist", check=False, timeout=10)
    assert result.returncode != 0
    assert "does-not-exist" in result.stderr
    assert "cg --help" in result.stderr
    assert "registry" in installed.run(cg, "--help", timeout=10).stdout
