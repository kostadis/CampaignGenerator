"""Test that suite startup rejects packages cached from another checkout."""

import subprocess
import sys
from pathlib import Path


def test_pytest_exits_on_preloaded_campaignlib_from_another_checkout(tmp_path, monkeypatch):
    repo = Path(__file__).resolve().parent.parent
    foreign = tmp_path / "campaignlib"
    foreign.mkdir()
    (foreign / "__init__.py").touch()
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")

    result = subprocess.run(
        [
            sys.executable, "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); import campaignlib; "
            "import pytest; sys.exit(pytest.main(['-q', 'tests/test_verify_quotes.py']))",
            str(tmp_path),
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 4
    assert "campaignlib resolved outside this checkout" in result.stderr
    assert str(foreign) in result.stderr
