"""Phase 5 P1: deterministic repeat comparison (E2 tolerances)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_tool():
    path = ROOT / "tools" / "phase5" / "determinism_verify.py"
    spec = importlib.util.spec_from_file_location("determinism_verify", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _fit(parameters: dict[str, float], framed: float, *,
         admitted: bool = True, kept: bool = False) -> dict:
    bounds = {name: [0.0, 1.0] for name in parameters}
    return {
        "parameters": parameters,
        "bounds": bounds,
        "search_ranges": bounds,
        "framed_iou": framed,
        "admitted": admitted,
        "kept_initial": kept,
        "pose": {"rpy": [0.0, 0.0, 0.0], "xyz": [0.0, 0.0, 0.0]},
    }


def test_identical_repeats_pass_at_1e4():
    tool = _load_tool()
    a = _fit({"W": 0.5, "D": 0.25}, 0.9)
    b = _fit({"W": 0.5, "D": 0.25}, 0.9)
    result = tool.compare_fits(a, b, 1e-4, 1e-4)
    assert result["ok"] is True
    assert result["max_param_fraction"] == 0.0


def test_param_drift_at_1e4_boundary_is_rejected():
    tool = _load_tool()
    a = _fit({"W": 0.5}, 0.9)
    b = _fit({"W": 0.5002}, 0.9)  # 2e-4 of the width 1.0 > 1e-4
    result = tool.compare_fits(a, b, 1e-4, 1e-4)
    assert result["ok"] is False
    assert result["parameters"]["W"]["ok"] is False


def test_framed_and_decision_changes_are_rejected():
    tool = _load_tool()
    a = _fit({"W": 0.5}, 0.9, admitted=True)
    b = _fit({"W": 0.5}, 0.9002, admitted=False)
    result = tool.compare_fits(a, b, 1e-4, 1e-4)
    assert result["ok"] is False
    assert result["framed_iou"]["ok"] is False
    assert result["admitted_same"] is False
