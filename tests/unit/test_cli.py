"""CLI smoke test (T0 acceptance)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from p2s.cli import main


def test_version_flag() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0


def test_console_script_reports_version() -> None:
    proc = subprocess.run([sys.executable, "-m", "p2s.cli", "--version"],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0
    assert proc.stdout.strip().startswith("p2s ")
