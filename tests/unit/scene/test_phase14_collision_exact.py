"""Phase 14 P3: exact-geometry collision solve and LP separation bounds."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def _box_xml(name: str, half: float) -> str:
    return (
        f'<mujoco model="{name}">\n'
        '  <compiler angle="radian" meshdir="meshes" autolimits="true"/>\n'
        '  <worldbody><body name="body" pos="0 0 0">\n'
        '    <freejoint name="body_free"/>\n'
        '    <inertial pos="0 0 0" mass="1" fullinertia="1 1 1 0 0 0"/>\n'
        f'    <geom name="c_box" type="box" pos="0 0 0" size="{half} {half} {half}" '
        'group="3" contype="1" conaffinity="1" friction="0.5 0.005 0.0001"/>\n'
        '  </body></worldbody>\n'
        '</mujoco>\n')


def _two_box_run(tmp_path: Path, xyz_b: list[float], half: float = 0.05) -> Path:
    from p2s.scene.assembly import integrate

    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    for oid, pose in (("obj_a", [0.0, 0.0, 1.0]), ("obj_b", xyz_b)):
        d = run / "objects" / oid
        d.mkdir(parents=True)
        (d / "object.xml").write_text(_box_xml(oid, half), encoding="utf-8")
        (d / "fit.json").write_text(json.dumps({
            "pose": {"xyz": pose, "rpy": [0.0, 0.0, 0.0]}}),
            encoding="utf-8")
        (d / "facts.json").write_text(json.dumps({
            "object_id": oid,
            "bbox": {"min": [pose[0] - half, pose[1] - half, pose[2] - half],
                     "max": [pose[0] + half, pose[1] + half, pose[2] + half],
                     "center": pose, "size": [2 * half] * 3}}),
            encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({
        "scene_id": "tiny", "objects": [
            {"object_id": "obj_a", "category": "box", "free": True},
            {"object_id": "obj_b", "category": "box", "free": True}]}),
        encoding="utf-8")
    (run / "scene" / "free_objects.json").write_text(json.dumps({
        "free_objects": ["obj_a", "obj_b"]}), encoding="utf-8")
    integrate(run)
    return run


def test_exact_distance_solver_separates_overlapping_boxes(tmp_path):
    from p2s.scene.collision_solve import solve_scene_distance
    from p2s.scene.scan import scene_scan

    # boxes overlap by 0.01 m along x (centres 0.09 apart with half 0.05)
    run = _two_box_run(tmp_path, [0.09, 0.0, 1.0])
    scan0 = scene_scan(str(run / "scene" / "scene.xml"))
    assert scan0["ppen_percent"] > 0.0
    res = solve_scene_distance(run, apply=True, max_iters=20)
    assert res["initial_violations"] >= 1
    assert res["final_violations"] == 0
    scan1 = scene_scan(str(run / "scene" / "scene.xml"))
    assert scan1["ppen_percent"] == 0.0
    fit = json.loads((run / "objects" / "obj_a" / "fit.json").read_text())
    fit_b = json.loads((run / "objects" / "obj_b" / "fit.json").read_text())
    da = np.asarray(fit["pose"]["xyz"]) - np.asarray([0.0, 0.0, 1.0])
    db = np.asarray(fit_b["pose"]["xyz"]) - np.asarray([0.09, 0.0, 1.0])
    # translations stay inside the frozen trust interval (0.025 m floor each)
    assert float(np.max(np.abs(da))) <= 0.025 + 1e-9
    assert float(np.max(np.abs(db))) <= 0.025 + 1e-9


def test_lp_translation_solver_infeasible_beyond_trust(tmp_path):
    from p2s.scene.collision_solve import (solve_translations_lp,
                                           solve_scene_lp)

    # centers coincide and overlap deeply (0.10 m) while trust allowance is
    # 0.025 m per object/axis -> LP must report infeasible, no pose changes
    run = _two_box_run(tmp_path, [0.0, 0.0, 1.0], half=0.05)
    res = solve_translations_lp(run)
    assert res["feasible"] is False
    rep = solve_scene_lp(run, apply=True, max_rounds=2)
    assert rep["after"]["n_pairs"] >= 1 or rep["rounds"][0]["feasible"] is False
    fit = json.loads((run / "objects" / "obj_b" / "fit.json").read_text())
    np.testing.assert_allclose(fit["pose"]["xyz"], [0.0, 0.0, 1.0], atol=1e-9)


def test_lp_translation_solver_finds_feasible_separation(tmp_path):
    from p2s.scene.collision_solve import solve_translations_lp

    run = _two_box_run(tmp_path, [0.09, 0.0, 1.0])
    res = solve_translations_lp(run)
    assert res["feasible"] is True
    assert res["l1_displacement_m"] > 0.0
    deltas = res["deltas"]
    assert abs(deltas["obj_a"][0]) + abs(deltas["obj_b"][0]) >= 0.014 - 1e-6
