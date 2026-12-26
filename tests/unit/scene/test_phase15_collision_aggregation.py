"""Phase 15 P5: object-pair aggregation fix for solve_scene_distance.

Reproduces the multi-body overwrite defect exposed by v11 000057: object A
has two child bodies (``arm_lower`` penetrating, ``arm_upper`` clear) against
object B; the old last-write aggregation reported 0 violations because the
clear later body pair overwrote the penetrating one.  After the fix the
object-pair minimum is -0.036 m and one violation is detected.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _object_xml(path: Path, xml: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(xml, encoding="utf-8")


def test_merge_object_pair_distance_takes_minimum():
    from p2s.scene.collision_solve import _merge_object_pair_distance
    out: dict = {}
    _merge_object_pair_distance(out, "a__arm_lower", "b__body", -0.0362)
    _merge_object_pair_distance(out, "a__arm_upper", "b__body", 0.002)
    assert out[("a", "b")] == pytest.approx(-0.0362)
    # reversed order still keeps the minimum
    out2: dict = {}
    _merge_object_pair_distance(out2, "a__upper", "b__body", 0.002)
    _merge_object_pair_distance(out2, "a__lower", "b__body", -0.0362)
    assert out2[("a", "b")] == pytest.approx(-0.0362)
    # None handling: a missing measurement never erases a finite minimum
    out3: dict = {}
    _merge_object_pair_distance(out3, "a__l", "b__body", None)
    _merge_object_pair_distance(out3, "a__u", "b__body", -0.01)
    _merge_object_pair_distance(out3, "a__v", "b__body", None)
    assert out3[("a", "b")] == pytest.approx(-0.01)


def test_multi_body_object_pair_reproduces_v11_000057_penetration(tmp_path):
    from p2s.scene.assembly import integrate
    from p2s.scene.collision_solve import solve_scene_distance

    run = tmp_path / "run"
    a_xml = """<mujoco model="a">
  <compiler angle="radian" autolimits="true"/>
  <worldbody>
    <body name="root" pos="0 0 0">
      <freejoint name="root_free"/>
      <body name="arm_lower" pos="0 0 0.10">
        <geom name="low" type="box" size="0.05 0.05 0.05"/>
      </body>
      <body name="arm_upper" pos="0 0 0.40">
        <geom name="up" type="box" size="0.05 0.05 0.05"/>
      </body>
    </body>
  </worldbody>
</mujoco>"""
    b_xml = """<mujoco model="b">
  <compiler angle="radian" autolimits="true"/>
  <worldbody>
    <body name="body" pos="0 0 0">
      <freejoint name="body_free"/>
      <geom name="can" type="box" size="0.05 0.05 0.05"/>
    </body>
  </worldbody>
</mujoco>"""
    _object_xml(run / "objects" / "a" / "object.xml", a_xml)
    _object_xml(run / "objects" / "b" / "object.xml", b_xml)
    for oid, pose, center, size in (
            ("a", [0.0, 0.0, 0.0], [0.0, 0.0, 0.25], [0.10, 0.10, 0.40]),
            ("b", [0.064, 0.0, 0.10], [0.064, 0.0, 0.10], [0.10, 0.10, 0.10])):
        od = run / "objects" / oid
        (od / "fit.json").write_text(json.dumps(
            {"pose": {"xyz": pose, "rpy": [0.0, 0.0, 0.0]}}))
        (od / "facts.json").write_text(json.dumps(
            {"bbox": {"center": center, "size": size,
                      "min": [c - s / 2 for c, s in zip(center, size)],
                      "max": [c + s / 2 for c, s in zip(center, size)]}}))
        (od / "object.json").write_text(json.dumps(
            {"object_id": oid, "category_name": "box"}))
    integrate(run)
    report = solve_scene_distance(run, apply=False, max_iters=0)
    assert report["initial_violations"] >= 1
    assert report["initial_min_distance_m"] == pytest.approx(-0.036, abs=0.003)


def test_intra_object_pairs_are_exempt_from_distance_solver(tmp_path):
    from p2s.scene.assembly import integrate
    from p2s.scene.collision_solve import solve_scene_distance
    run = tmp_path / "run"
    a_xml = """<mujoco model="a">
  <compiler angle="radian" autolimits="true"/>
  <worldbody>
    <body name="root" pos="0 0 0">
      <freejoint name="root_free"/>
      <body name="arm_lower" pos="0 0 0.10">
        <geom name="low" type="box" size="0.05 0.05 0.05"/>
      </body>
      <body name="arm_upper" pos="0 0 0.12">
        <geom name="up" type="box" size="0.05 0.05 0.05"/>
      </body>
    </body>
  </worldbody>
</mujoco>"""
    b_xml = """<mujoco model="b">
  <compiler angle="radian" autolimits="true"/>
  <worldbody>
    <body name="body" pos="0 0 0">
      <freejoint name="body_free"/>
      <geom name="can" type="box" size="0.05 0.05 0.05"/>
    </body>
  </worldbody>
</mujoco>"""
    _object_xml(run / "objects" / "a" / "object.xml", a_xml)
    _object_xml(run / "objects" / "b" / "object.xml", b_xml)
    for oid, pose, center, size in (
            ("a", [0.0, 0.0, 0.0], [0.0, 0.0, 0.11], [0.10, 0.10, 0.12]),
            ("b", [5.0, 5.0, 5.0], [5.0, 5.0, 5.0], [0.10, 0.10, 0.10])):
        od = run / "objects" / oid
        (od / "fit.json").write_text(json.dumps(
            {"pose": {"xyz": pose, "rpy": [0.0, 0.0, 0.0]}}))
        (od / "facts.json").write_text(json.dumps(
            {"bbox": {"center": center, "size": size,
                      "min": [c - s / 2 for c, s in zip(center, size)],
                      "max": [c + s / 2 for c, s in zip(center, size)]}}))
        (od / "object.json").write_text(json.dumps(
            {"object_id": oid, "category_name": "box"}))
    integrate(run)
    report = solve_scene_distance(run, apply=False, max_iters=0)
    assert report["initial_violations"] == 0
    assert report["pair_fallback"] == []
    assert "cumulative_from_anchor_m" in report
