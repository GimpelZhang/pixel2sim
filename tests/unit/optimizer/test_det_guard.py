"""Phase 7 P7: det guard comparisons do not alter D1 comparison semantics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from p2s.optimizer.det_guard import (compare_runs, guard_check_regression,
                                     load_config)


def test_compare_runs_reports_framed_param_and_admission_flip():
    a = {"parameters": {"W": 0.10}, "bounds": {"W": [0.0, 1.0]},
         "framed_iou": 0.7371, "admitted": False}
    b = {"parameters": {"W": 0.30}, "bounds": {"W": [0.0, 1.0]},
         "framed_iou": 0.7519, "admitted": True}
    diff = compare_runs(a, b)
    assert diff["max_param_fraction"] == pytest.approx(0.2)
    assert diff["framed_delta"] == pytest.approx(0.0148)
    assert diff["admission_flip"] is True


def test_compare_runs_zero_when_identical():
    a = {"parameters": {"W": 0.10}, "bounds": {"W": [0.0, 1.0]},
         "framed_iou": 0.5, "admitted": True}
    diff = compare_runs(a, dict(a))
    assert diff["max_param_fraction"] == 0.0
    assert diff["framed_delta"] == 0.0
    assert diff["admission_flip"] is False


def test_guard_record_is_diagnostic_only(tmp_path: Path):
    for name, framed in (("run_a", 0.7371), ("run_b", 0.7371)):
        layer = tmp_path / name / "objects20"
        layer.mkdir(parents=True)
        (layer / "records.json").write_text(json.dumps([
            {"object_id": "ind_portable_tire_inflator-5359af4b95--00003",
             "fit": {"parameters": {"r": 0.1}, "bounds": {"r": [0.0, 1.0]},
                     "framed_iou": framed, "admitted": True}},
        ]), encoding="utf-8")
    record = guard_check_regression(tmp_path / "run_a", tmp_path / "run_b",
                                    out_dir=tmp_path / "guard")
    assert record["entries"][0]["diagnostic_only"] is True
    assert record["entries"][0]["comparison_untouched"] is True
    assert record["entries"][0]["diff"]["framed_delta"] == 0.0
    saved = json.loads((tmp_path / "guard" / "regression_guard_record.json")
                       .read_text(encoding="utf-8"))
    assert saved["entries"][0]["object_id"].startswith("ind_portable_tire")
    config = load_config()
    assert config["rules"]["comparison_untouched"] is True
    assert config["rules"]["comparison_tolerance"] == 1e-4
