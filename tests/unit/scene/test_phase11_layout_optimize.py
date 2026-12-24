"""Phase 11 P3: GT-free global layout relaxation (synthetic scene fixture)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from p2s.scene.layout_optimize import optimize_scene


def _make_run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "objects" / "a").mkdir(parents=True)
    (run / "objects" / "b").mkdir(parents=True)
    xml = """<mujoco model="t">
  <asset/>
  <worldbody>
    <body name="a__body" pos="0.1 0 0"><geom name="a_vis" type="box" size="0.05 0.05 0.05" group="2"/></body>
    <body name="b__body" pos="1.1 0 0"><geom name="b_vis" type="box" size="0.05 0.05 0.05" group="2"/></body>
  </worldbody>
</mujoco>
"""
    (run / "scene" / "scene.xml").write_text(xml, encoding="utf-8")
    plan = {"objects": [
        {"object_id": "a", "category": "small box", "free": True},
        {"object_id": "b", "category": "small box", "free": True},
    ]}
    (run / "scene" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    for oid, measured in (("a", [0.2, 0.0, 0.0]), ("b", [1.0, 0.0, 0.0])):
        facts = {"bbox": {"center": measured, "size": [0.1, 0.1, 0.1],
                          "min": [measured[0] - 0.05, -0.05, -0.05],
                          "max": [measured[0] + 0.05, 0.05, 0.05]},
                 "confidence": {"n_views": 4}}
        (run / "objects" / oid / "facts.json").write_text(
            json.dumps(facts), encoding="utf-8")
    return run


def test_optimize_scene_builds_solution_and_adjacency(tmp_path):
    run = _make_run(tmp_path)
    report = optimize_scene(
        run, structure_manifest=None,
        weights={"measurement": 1.0, "adjacency": 0.35,
                 "floor": 0.0, "counter": 0.0, "wall": 0.0},
        delta_scale=0.2, apply=False)
    assert report["n_objects"] == 2
    assert len(report["adjacency_pairs"]) == 1
    assert set(report["deltas"]) == {"a", "b"}
    for values in report["deltas"].values():
        assert np.all(np.isfinite(values))
    # measurement anchors pull towards measured centres (a -> 0.2, b -> 1.0)
    assert report["deltas"]["a"][0] > 0.0
    assert report["deltas"]["a"][0] < 0.1
    assert report["deltas"]["b"][0] < 0.0
    assert report["model_calls"] == 0


def test_delta_scale_zero_yields_zero_deltas(tmp_path):
    run = _make_run(tmp_path)
    report = optimize_scene(run, structure_manifest=None, delta_scale=0.0,
                            apply=False)
    assert all(float(np.linalg.norm(v)) < 1e-12
               for v in report["deltas"].values())
