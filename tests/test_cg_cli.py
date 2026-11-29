"""Command discovery and forwarding from the package's public inventory."""

from importlib import metadata
import sys

import pytest

from pipelines import cli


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
