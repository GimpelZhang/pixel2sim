"""Process-group lifecycle helper for modeled processes (Phase 4 P7, paper C.2).

A modeled process runs in its own process group.  Every lifecycle action first
re-verifies the process identity (pid + kernel start time from /proc) and its
process-group id, so a recycled pid or a replaced process is never killed by a
stale handle.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence


class ProcessIdentityError(RuntimeError):
    """The recorded process identity no longer matches /proc."""

    def __init__(self, message: str, *, detail: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "process_identity_mismatch", "message": self.message,
                "detail": self.detail}


def read_proc_stat(pid: int) -> dict[str, Any] | None:
    """Parse /proc/<pid>/stat: state, pgid, starttime (clock ticks since boot)."""
    try:
        text = Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    # The comm field may contain spaces/parentheses; split after the last ')'.
    try:
        head, tail = text.rsplit(")", 1)
        fields = tail.split()
        state = fields[0]
        ppid = int(fields[1])
        pgid = int(fields[2])
        starttime = int(fields[19])
    except (IndexError, ValueError):
        return None
    return {"pid": int(pid), "state": state, "ppid": ppid, "pgid": pgid,
            "starttime": starttime}


@dataclass
class ManagedProcess:
    pid: int
    pgid: int
    starttime: int
    popen: Any = None

    @classmethod
    def spawn(cls, command: Sequence[str], *, cwd: str | Path | None = None,
              stdout: Any = subprocess.PIPE, stderr: Any = subprocess.STDOUT,
              env: dict[str, str] | None = None) -> "ManagedProcess":
        process = subprocess.Popen(
            list(command), cwd=str(cwd) if cwd else None, stdout=stdout,
            stderr=stderr, env=env, start_new_session=True)
        stat = read_proc_stat(process.pid)
        if stat is None:
            raise ProcessIdentityError(
                "spawned process vanished before its identity could be recorded")
        return cls(pid=process.pid, pgid=stat["pgid"],
                   starttime=stat["starttime"], popen=process)

    def verify(self) -> dict[str, Any]:
        stat = read_proc_stat(self.pid)
        if stat is None:
            raise ProcessIdentityError(
                "process no longer exists", detail={"pid": self.pid})
        if stat["starttime"] != self.starttime:
            raise ProcessIdentityError(
                "pid was recycled by a different process",
                detail={"pid": self.pid, "expected_start": self.starttime,
                        "actual_start": stat["starttime"]})
        if stat["pgid"] != self.pgid:
            raise ProcessIdentityError(
                "process group changed",
                detail={"expected_pgid": self.pgid, "actual_pgid": stat["pgid"]})
        if stat["state"] == "Z":
            raise ProcessIdentityError("process is a zombie",
                                       detail={"pid": self.pid})
        return stat

    def signal_group(self, sig: int) -> None:
        self.verify()
        os.killpg(self.pgid, sig)

    def terminate(self, *, grace_s: float = 10.0) -> int | None:
        try:
            self.signal_group(signal.SIGTERM)
        except ProcessIdentityError:
            raise
        deadline = time.monotonic() + float(grace_s)
        while time.monotonic() < deadline:
            if self.popen is not None and self.popen.poll() is not None:
                return int(self.popen.returncode)
            stat = read_proc_stat(self.pid)
            if stat is None or stat["state"] == "Z":
                return None
            time.sleep(0.05)
        try:
            self.signal_group(signal.SIGKILL)
        except ProcessIdentityError:
            pass
        if self.popen is not None:
            try:
                return int(self.popen.wait(timeout=5.0))
            except subprocess.TimeoutExpired:
                return None
        return None
