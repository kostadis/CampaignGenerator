"""Tests for the unified `cg migrate <name>` dispatcher (`server/migrate_cli.py`)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from server import migrate_cli


def test_help_lists_all_5_live_migrations_without_importing_children(monkeypatch, capsys):
    imported: list[str] = []

    def fail_import(name: str):
        imported.append(name)
        raise AssertionError(f"unexpected eager import of {name}")

    monkeypatch.setattr(importlib, "import_module", fail_import)

    for argv in ([], ["--help"], ["-h"]):
        assert migrate_cli.main(argv) == 0
        out = capsys.readouterr().out
        assert "Usage: cg migrate <name> [args]" in out
        for name in (
            "grounding_bundle",
            "narrate_genre",
            "npc_dossiers",
            "players_config",
            "wiring",
        ):
            assert name in out
    assert imported == []


def test_forwards_args_including_help_and_preserves_argv_on_return_and_exit(
    monkeypatch, capsys, tmp_path: Path
):
    original_argv = ["/bin/migrate", "outer"]
    monkeypatch.setattr(sys, "argv", original_argv)
    monkeypatch.chdir(tmp_path)
    seen: list[list[str]] = []

    def child_main():
        seen.append(list(sys.argv))
        assert Path.cwd() == tmp_path
        print("child-help")
        return 7

    def fake_import(name: str):
        assert name == "server.migrate_wiring"
        return SimpleNamespace(main=child_main)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    assert migrate_cli.main(["wiring", "--help", "--flag", "val"]) == 7
    assert sys.argv is original_argv
    assert seen == [["cg migrate wiring", "--help", "--flag", "val"]]
    assert capsys.readouterr().out == "child-help\n"

    # Also restores sys.argv when a child raises SystemExit
    def child_exits():
        raise SystemExit(2)

    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name: SimpleNamespace(main=child_exits),
    )
    with pytest.raises(SystemExit) as exc:
        migrate_cli.main(["wiring", "--source-checkout", "/tmp/x"])
    assert exc.value.code == 2
    assert sys.argv is original_argv


def test_unknown_migration_refuses_nonzero_with_hint(monkeypatch, capsys):
    def fail_import(name: str):
        raise AssertionError(f"unexpected import {name}")

    monkeypatch.setattr(importlib, "import_module", fail_import)
    assert migrate_cli.main(["unknown_mig"]) == 2
    err = capsys.readouterr().err
    assert "unknown_mig" in err
    assert "cg migrate --help" in err


@pytest.mark.parametrize("name", sorted(migrate_cli.MIGRATIONS))
def test_every_registered_migration_dispatches_real_child_help(
    name: str, monkeypatch, capsys
):
    original_argv = ["/bin/migrate", "outer"]
    monkeypatch.setattr(sys, "argv", original_argv)
    with pytest.raises(SystemExit) as exc:
        migrate_cli.main([name, "--help"])
    assert exc.value.code == 0
    assert sys.argv is original_argv
    out = capsys.readouterr().out
    assert f"cg migrate {name}" in out
