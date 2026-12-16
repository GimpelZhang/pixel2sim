"""Phase 4 P0: regression run comparison (B8 tolerances) unit tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_compare():
    path = ROOT / "tests" / "regression" / "compare.py"
    spec = importlib.util.spec_from_file_location("regression_compare", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _run(root: Path, *, framed: float, param: float, unit_passed: int = 3,
         parity_iou: float = 0.99) -> Path:
    _write_json(root / "unit" / "collected.json", ["tests/unit/test_a.py::test_x"])
    _write_json(root / "summary.json", {
        "layers": {
            "unit": {"returncode": 0,
                     "counts": {"passed": unit_passed, "skipped": 0,
                                "failed": 0, "errors": 0}},
            "benchmark": {"n": 1, "records": [{
                "object_id": "obj", "build_ok": True, "export_ok": True,
                "spec_sha256": "a" * 64,
                "parity": {"passed": True, "mean_iou": parity_iou},
            }]},
            "scenes": {"n": 1, "records": [{
                "scene_id": "scene", "load_ok": True, "object_bodies": 3,
                "free_objects_present": [], "scene_scan": {"ppen_percent": 0.0},
                "interaction": {"ok": True},
            }]},
            "objects": {"n": 1, "records": [{
                "object_id": "obj", "build_ok": True, "export_ok": True,
                "validate_ok": True, "physics_passed": True,
                "fit": {"parameters": {"W": param}, "bounds": {"W": [0.8, 1.2]},
                        "framed_iou": framed},
            }]},
        },
    })
    return root


def test_identical_runs_pass(tmp_path):
    compare = _load_compare()
    a = _run(tmp_path / "a", framed=0.9, param=1.0)
    b = _run(tmp_path / "b", framed=0.9, param=1.0)
    result = compare.compare_runs(a, b)
    assert result["ok"] is True


def test_fit_within_b8_tolerances_passes(tmp_path):
    compare = _load_compare()
    a = _run(tmp_path / "a", framed=0.9, param=1.0)
    b = _run(tmp_path / "b", framed=0.90001, param=1.00003)
    assert compare.compare_runs(a, b)["ok"] is True


def test_fit_outside_b8_tolerance_fails(tmp_path):
    compare = _load_compare()
    a = _run(tmp_path / "a", framed=0.9, param=1.0)
    b = _run(tmp_path / "b", framed=0.9002, param=1.0002)
    result = compare.compare_runs(a, b)
    assert result["ok"] is False
    assert result["checks"]["object_records"]["objects"]["obj"]["fit"]["framed_iou"]["ok"] is False


def test_non_fit_output_difference_fails(tmp_path):
    compare = _load_compare()
    a = _run(tmp_path / "a", framed=0.9, param=1.0, parity_iou=0.99)
    b = _run(tmp_path / "b", framed=0.9, param=1.0, parity_iou=0.98)
    result = compare.compare_runs(a, b)
    assert result["ok"] is False
    assert result["checks"]["benchmark_records"]["ok"] is False
