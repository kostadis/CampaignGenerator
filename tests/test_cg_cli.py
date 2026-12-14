"""Command discovery and forwarding from the package's public inventory."""

from importlib import metadata
import ast
from pathlib import Path
import sys
import tomllib

import pytest

from pipelines import cli
from server import migrate_cli

REPO_ROOT = Path(__file__).resolve().parent.parent
_CLI_SCAN_DIRS = (
    "pipelines",
    "session_doc",
    "entity_registry",
    "provenance",
    "server",
    "scabard_sdk",
)
_NON_CLI_ALLOWLIST = frozenset({
    "server.main",
    "pipelines.summary_native.claims.cli",
    "pipelines.rlm.mempalace_client",
    "pipelines.integrations.kanka.kanka_client",
})


class Entry:
    def __init__(
        self,
        name,
        target=None,
        module="pipelines.workspace.test",
        group="console_scripts",
    ):
        self.name = name
        self.target = target
        self.module = module
        self.group = group
        self.loads = 0

    def load(self):
        self.loads += 1
        assert self.target is not None, f"unexpected import of {self.name}"
        return self.target


class Distribution:
    def __init__(self, entries):
        self.entry_points = entries


def install_inventory(monkeypatch, *entries):
    def distribution(name):
        assert name == "campaigngenerator"
        return Distribution(entries)

    monkeypatch.setattr(metadata, "distribution", distribution)


def test_index_lists_exact_names_without_loading_children(monkeypatch, capsys):
    entries = [
        Entry("cg"),
        Entry("z_new_tool"),
        Entry("a-new-tool"),
        Entry("prep", module="pipelines.session_prep.prep"),
        Entry("unrelated", group="pytest11"),
    ]
    install_inventory(monkeypatch, *entries)
    assert cli.main([]) == 0
    first = capsys.readouterr().out
    for flag in ("--help", "-h"):
        assert cli.main([flag]) == 0
        assert capsys.readouterr().out == first
    rows = [
        line.strip().split(maxsplit=1)
        for line in first.splitlines()
        if line.startswith("  ")
    ]
    assert {name for name, _ in rows} == {"a-new-tool", "z_new_tool", "prep"}
    assert len(rows) == 3
    assert first.index("a-new-tool") < first.index("z_new_tool")
    assert all(entry.loads == 0 for entry in entries)


@pytest.mark.parametrize("name", ["prep", "cg"])
def test_duplicate_registration_is_diagnosed(monkeypatch, capsys, name):
    install_inventory(monkeypatch, Entry(name), Entry(name))
    assert cli.main(["--help"]) != 0
    assert f"Duplicate CampaignGenerator command: {name}" in capsys.readouterr().err


def test_forwarding_preserves_arguments_streams_cwd_and_return(
    monkeypatch, capsys, tmp_path
):
    original = ["/wheel/bin/cg", "before"]
    monkeypatch.setattr(sys, "argv", original)
    monkeypatch.chdir(tmp_path)
    from pathlib import Path

    out, err, stdin = sys.stdout, sys.stderr, sys.stdin
    tokens = [
        "child",
        "nested",
        "--flag",
        "with spaces",
        "--flag",
        "-dash",
        "--",
        "--help",
    ]

    def selected():
        assert sys.argv == ["/wheel/bin/child", *tokens[1:]]
        assert Path.cwd() == tmp_path
        assert sys.stdout is out and sys.stderr is err and sys.stdin is stdin
        print("stdout")
        print("stderr", file=sys.stderr)
        return 7

    other = Entry("other")
    chosen = Entry("child", selected)
    install_inventory(monkeypatch, other, chosen)
    assert cli.main(tokens) == 7
    assert sys.argv is original
    assert other.loads == 0 and chosen.loads == 1
    output = capsys.readouterr()
    assert output.out == "stdout\n"
    assert output.err == "stderr\n"


def test_child_system_exit_and_import_failures_preserve_state(monkeypatch, capsys):
    original = ["/bin/cg", "outer"]
    monkeypatch.setattr(sys, "argv", original)

    def exits():
        raise SystemExit(4)

    class MissingBackend(Entry):
        def load(self):
            raise ModuleNotFoundError("No module named 'optional_backend'")

    install_inventory(monkeypatch, Entry("child", exits), MissingBackend("optional"))
    with pytest.raises(SystemExit) as exited:
        cli.main(["child", "nested", "--help"])
    assert exited.value.code == 4
    assert sys.argv is original
    with pytest.raises(ModuleNotFoundError, match="optional_backend"):
        cli.main(["optional"])
    assert sys.argv is original
    assert cli.main([]) == 0
    assert "optional" in capsys.readouterr().out


@pytest.mark.parametrize(
    "name", ["kanka_mcp", "mcp_server", "provenance_mcp", "registry_mcp"]
)
@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_server_help_exits_before_loading(monkeypatch, capsys, name, flag):
    def launch():
        assert sys.argv[1:] == ["--", "--help"]
        return 13

    server = Entry(name, launch)
    install_inventory(monkeypatch, server)
    assert cli.main([name, flag]) == 0
    output = capsys.readouterr().out
    assert f"cg {name}" in output and "MCP" in output
    assert server.loads == 0
    assert cli.main([name, "--", "--help"]) == 13
    assert server.loads == 1


@pytest.mark.parametrize("name", ["unknown", "--version", "cg"])
def test_unknown_hub_names_do_not_select_any_child(monkeypatch, capsys, name):
    entries = [Entry("cg"), Entry("prep")]
    install_inventory(monkeypatch, *entries)
    assert cli.main([name]) != 0
    error = capsys.readouterr().err
    assert name in error and "cg --help" in error
    assert all(entry.loads == 0 for entry in entries)


def test_missing_distribution_has_install_diagnostic(monkeypatch, capsys):
    def missing(_name):
        raise metadata.PackageNotFoundError("campaigngenerator")

    monkeypatch.setattr(metadata, "distribution", missing)
    assert cli.main(["--help"]) != 0
    assert "Install CampaignGenerator" in capsys.readouterr().err


def test_index_explains_commands_beyond_their_names(monkeypatch, capsys):
    install_inventory(
        monkeypatch,
        *(
            Entry(name)
            for name in (
                "players",
                "dnd_sheet",
                "make_tracking",
                "sd_agent",
            )
        ),
    )
    assert cli.main(["--help"]) == 0
    index = capsys.readouterr().out
    assert "Inspect player records and report roster drift." in index
    assert "Convert a D&D Beyond character sheet PDF to Markdown." in index
    assert (
        "Extract a progress tracking list from an adventure or campaign document."
        in index
    )
    assert (
        "Run a session document stage, check its output, and stop for review." in index
    )


def _pyproject_scripts() -> dict[str, str]:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return dict(data["project"]["scripts"])


def _has_cli_entrypoint(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            if len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Eq) and len(node.test.comparators) == 1:
                sides = (node.test.left, node.test.comparators[0])
                has_name = any(isinstance(s, ast.Name) and s.id == "__name__" for s in sides)
                has_main = any(isinstance(s, ast.Constant) and s.value == "__main__" for s in sides)
                if has_name and has_main:
                    return True
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "ArgumentParser":
                return True
            if isinstance(func, ast.Attribute) and func.attr == "ArgumentParser":
                return True
    return False


def _module_name(path: Path) -> str:
    rel = path.relative_to(REPO_ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def test_every_registered_script_has_explicit_description_and_named_group():
    """Constitution Principle XIV: every cg command has an explicit description and named group."""
    scripts = {name: target for name, target in _pyproject_scripts().items() if name != "cg"}
    missing_desc = sorted(
        name for name in scripts
        if name not in cli._DESCRIPTIONS and name not in cli._SERVER_HELP
    )
    stale_desc = sorted(name for name in cli._DESCRIPTIONS if name not in scripts)
    stale_server_help = sorted(name for name in cli._SERVER_HELP if name not in scripts)
    ungrouped = sorted(
        name for name, target in scripts.items()
        if cli._group(Entry(name, module=target.partition(":")[0])) == "Other commands"
    )
    assert not missing_desc, f"Registered commands missing from pipelines/cli.py _DESCRIPTIONS: {missing_desc}"
    assert not stale_desc, f"Stale _DESCRIPTIONS entries not in pyproject.toml [project.scripts]: {stale_desc}"
    assert not stale_server_help, f"Stale _SERVER_HELP entries not in pyproject.toml [project.scripts]: {stale_server_help}"
    assert not ungrouped, f"Registered commands falling into 'Other commands': {ungrouped}"


def test_every_standalone_cli_module_is_registered_in_cg_or_migrate():
    """Constitution Principle XIV: every standalone CLI module is discoverable via cg or cg migrate."""
    scripts = _pyproject_scripts()
    registered_modules = {
        target.partition(":")[0] for target in scripts.values()
    } | {
        module_name for module_name, _ in migrate_cli.MIGRATIONS.values()
    }
    discovered: set[str] = set()
    for root_name in _CLI_SCAN_DIRS:
        root = REPO_ROOT / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            if _has_cli_entrypoint(path):
                discovered.add(_module_name(path))

    unregistered = sorted(discovered - registered_modules - _NON_CLI_ALLOWLIST)
    stale_allowlist = sorted(_NON_CLI_ALLOWLIST - discovered)
    assert not unregistered, (
        "Standalone CLI modules not registered in pyproject.toml [project.scripts] "
        f"or server.migrate_cli.MIGRATIONS: {unregistered}"
    )
    assert not stale_allowlist, f"Stale entries in _NON_CLI_ALLOWLIST: {stale_allowlist}"
