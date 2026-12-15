"""Phase 4 P7: process-group identity lifecycle."""

from __future__ import annotations

import sys
import time

import pytest

from p2s.agents.process_group import ManagedProcess, ProcessIdentityError


def test_spawn_verify_and_terminate_group():
    process = ManagedProcess.spawn(
        [sys.executable, "-c", "import time; time.sleep(30)"])
    stat = process.verify()
    assert stat["pgid"] == process.pgid
    code = process.terminate(grace_s=3.0)
    assert code in (0, -15, None)


def test_recycled_start_time_is_rejected():
    process = ManagedProcess.spawn(
        [sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        process.starttime += 1
        with pytest.raises(ProcessIdentityError):
            process.verify()
    finally:
        process.starttime -= 1
        process.terminate(grace_s=3.0)


def test_missing_process_is_rejected():
    process = ManagedProcess.spawn(
        [sys.executable, "-c", "import time; time.sleep(0.01)"])
    process.popen.wait(timeout=5)
    time.sleep(0.05)
    with pytest.raises(ProcessIdentityError):
        process.verify()
