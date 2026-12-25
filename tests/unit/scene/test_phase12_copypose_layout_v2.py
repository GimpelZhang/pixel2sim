"""Phase 12 P4: copypose-full rules and trust-aware layout v2."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def test_same_class_rows_detects_regular_row_and_rejects_scatter():
    from p2s.scene.copypose_full import same_class_rows

    members = [
        {"object_id": f"c{i}", "category": "cabinet",
         "center": [float(i) * 1.0, 0.0, 0.5]} for i in range(3)
    ]
    rows = same_class_rows(members)
    assert len(rows) == 1
    row = rows[0]
    assert row["members"] == ["c0", "c1", "c2"]
    assert row["spacing_m"] == pytest.approx(1.0)
    assert len(row["pairs"]) == 2
    assert row["pairs"][0]["a"] == "c0"
    assert row["pairs"][0]["b"] == "c1"
    scatter = [
        {"object_id": "a", "category": "cabinet", "center": [0.0, 0.0, 0.5]},
        {"object_id": "b", "category": "cabinet", "center": [1.0, 0.9, 0.5]},
        {"object_id": "c", "category": "cabinet", "center": [2.0, -0.8, 0.5]},
    ]
    assert same_class_rows(scatter, max_off_axis_m=0.2) == []


def test_wall_and_counter_snap_targets():
    from p2s.scene.copypose_full import counter_snap_target, wall_snap_target

    walls = [{"kind": "wall", "center": [0.0, 0.0, 1.0],
              "plane": {"normal": [1.0, 0.0, 0.0]}}]
    snap = wall_snap_target([0.5, 0.0, 0.5], [0.4, 0.4, 1.0], walls)
    assert snap is not None
    assert snap["rule"] == "wall_snap"
    assert snap["direction"] == pytest.approx([1.0, 0.0, 0.0])
    assert snap["target"] == pytest.approx(0.22)  # half extent 0.2 + 0.02
    counters = [{"kind": "counter", "center": [1.0, 2.0, 0.9],
                 "plane": {"normal": [0.0, 0.0, 1.0]}}]
    csnap = counter_snap_target([1.0, 2.0, 1.2], [0.5, 0.5, 0.6], counters,
                                [0.0, 0.0, 1.0])
    assert csnap is not None
    assert csnap["rule"] == "counter_snap"
    assert csnap["target"] == pytest.approx(1.2)
    # far away -> no snap
    assert wall_snap_target([3.0, 0.0, 0.5], [0.4, 0.4, 1.0], walls) is None


def _minimal_run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "objects" / "o1").mkdir(parents=True)
    (run / "objects" / "o2").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(
        '<mujoco model="t"><asset/>'
        '<worldbody>'
        '<body name="o1__b" pos="0 0 0">'
        '<geom name="o1__v_b" type="box" size="0.2 0.2 0.5" pos="0 0 0.5" '
        'group="2" contype="0" conaffinity="0"/></body>'
        '<body name="o2__b" pos="1 0 0">'
        '<geom name="o2__v_b" type="box" size="0.2 0.2 0.5" pos="0 0 0.5" '
        'group="2" contype="0" conaffinity="0"/></body>'
        "</worldbody></mujoco>", encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "o1", "category": "cabinet"},
                    {"object_id": "o2", "category": "cabinet"}]}),
        encoding="utf-8")
    for oid, cx in (("o1", 0.0), ("o2", 1.0)):
        (run / "objects" / oid / "facts.json").write_text(json.dumps({
            "category": "cabinet",
            "confidence": {"n_views": 4},
            "bbox": {"center": [cx, 0.0, 0.5], "size": [0.4, 0.4, 1.0],
                     "min": [cx - 0.2, -0.2, 0.0],
                     "max": [cx + 0.2, 0.2, 1.0]}}), encoding="utf-8")
    return run


def test_rule_placement_constraints_logs_rules(tmp_path):
    from p2s.scene.copypose_full import rule_placement_constraints

    run = _minimal_run(tmp_path)
    manifest = {"entities": [], "up": [0.0, 0.0, 1.0]}
    out = rule_placement_constraints(run, manifest, priors=None)
    assert out["log"]["rules"] == ["same_class_tiling", "wall_snap",
                                   "counter_snap"]
    # two same-category cabinets form a tiling pair
    assert len(out["pairs"]) == 1
    assert out["pairs"][0]["rule"] == "same_class_tiling"


def test_layout_v2_trust_aware_relaxation_writes_reports(tmp_path):
    from p2s.scene.layout_optimize import optimize_scene_v2
    from p2s.scene.copypose_full import rule_placement_constraints

    run = _minimal_run(tmp_path)
    manifest = {"entities": [], "up": [0.0, 0.0, 1.0]}
    rules = rule_placement_constraints(run, manifest, priors=None)
    assert len(rules["pairs"]) == 1
    report = optimize_scene_v2(run, structure_manifest=None, delta_scale=0.5,
                               rounds=2, max_step_m=0.2, apply=False)
    assert report["n_objects"] == 2
    assert len(report["round_log"]) == 2
    assert "o1" in report["deltas"] and "o2" in report["deltas"]
    assert all(v <= 0.2 + 1e-9 for v in report["delta_norms"].values())
    assert report["trust"]["o1"] == pytest.approx(1.0)  # 4 views -> max trust
    assert report["rule_constraints"]["n_tiling_pairs"] == 1
    # the solver wrote the per-scene reports
    assert (run / "scene" / "layout_v2_report.json").exists()
    assert (run / "scene" / "copypose_full_report.json").exists()
    # low-trust objects get a larger relaxation gain than high-trust ones
    from p2s.scene.layout_optimize import _trust_weight

    assert _trust_weight({"n_views": 0}) < _trust_weight({"n_views": 4})
    assert _trust_weight({"n_views": 4}) == pytest.approx(1.0)
