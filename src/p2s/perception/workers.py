"""Subprocess runners for the perception models (P5 step 6)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT_S = 1800.0


class PerceptionError(RuntimeError):
    pass


def _run_worker(module: str, request: dict[str, Any], timeout: float) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="p2s_perceive_") as tmp:
        request_path = Path(tmp) / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        cmd = [sys.executable, "-m", module, "--request",
               str(request_path)]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass
            try:
                proc.communicate(timeout=5.0)
            except Exception:
                pass
            raise
        proc = subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    if proc.returncode != 0:
        tail = ((proc.stdout or "") + (proc.stderr or ""))[-4000:]
        raise PerceptionError(f"{module} failed (exit {proc.returncode}):\n{tail}")
    result_path = Path(request["out"]) / "result.json"
    if not result_path.exists():
        raise PerceptionError(f"{module} produced no result.json")
    return json.loads(result_path.read_text(encoding="utf-8"))


def run_sam3(request: dict[str, Any], timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    return _run_worker("p2s.perception.sam3_worker", request, timeout)


def run_samhq(request: dict[str, Any], timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    return _run_worker("p2s.perception.samhq_worker", request, timeout)


def run_moge(request: dict[str, Any], timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    return _run_worker("p2s.perception.moge_worker", request, timeout)
