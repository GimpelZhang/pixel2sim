"""Subprocess runners for the perception models (P5 step 6)."""

from __future__ import annotations

import json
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
        proc = subprocess.run(
            [sys.executable, "-m", module, "--request", str(request_path)],
            capture_output=True, text=True, timeout=timeout,
            start_new_session=True)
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
