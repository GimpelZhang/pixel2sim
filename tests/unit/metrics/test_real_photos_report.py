"""Phase 6 P3: real-photo report compiler tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load():
    path = ROOT / "tools" / "phase6" / "real_photos_v2_report.py"
    spec = importlib.util.spec_from_file_location("real_photos_v2_report", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_report_aggregates_c4_c5_dual_columns():
    module = _load()
    payload = {
        "run_id": "test",
        "scenes": [{
            "scene_id": "000050", "planned_count": 5,
            "exported_objects": ["a", "b", "c"], "executable_rate": 0.6,
            "total_calls": 100, "time": {"elapsed_s": 50.0},
            "ppen_percent": 0.0, "checked_pairs": 3,
            "max_penetration_m": 0.0, "interaction_ok": True,
            "scene_passed": True, "c5_ok": True,
            "recovered_from_scene_xml": True, "rounds": 1,
        }],
    }
    agg = module._aggregate(payload)
    assert agg["executable_rate"] == 0.6
    assert agg["c5_pass"] == 1
    assert agg["recovered"] == 1
    text = module.compile_report(None, payload, None)
    assert "YCB 复评 v2" in text
    assert "000050" in text
    assert "dual" not in text.lower()  # Chinese dual-criteria prose present
    assert "C5" in text
