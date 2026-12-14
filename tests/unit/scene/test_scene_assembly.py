"""Unit tests for scene integration and the P-Pen scan (P6)."""

from __future__ import annotations

import json

import mujoco
import pytest

from p2s.scene.assembly import export_scene, integrate
from p2s.scene.scan import scene_scan


def _object(root, object_id, x=0.0, half=0.05, freejoint=True, mesh_asset=False):
    directory = root / "objects" / object_id
    directory.mkdir(parents=True)
    asset = ('<asset><mesh name="m" file="visual/body.obj"/></asset>'
             if mesh_asset else "<asset/>")
    joint = '<freejoint name="free"/>' if freejoint else ""
    xml = f"""<mujoco model="{object_id}">
  <compiler angle="radian" meshdir="meshes" autolimits="true"/>
  {asset}
  <worldbody>
    <body name="body" pos="0 0 {half}">
      {joint}
      <geom name="col" type="box" size="{half} {half} {half}"
            contype="1" conaffinity="1"/>
    </body>
  </worldbody>
</mujoco>
"""
    (directory / "object.xml").write_text(xml, encoding="utf-8")
    (directory / "fit.json").write_text(json.dumps(
        {"pose": {"rpy": [0, 0, 0], "xyz": [x, 0, 0]}}), encoding="utf-8")
    return directory


def test_integrate_prefixes_names_and_loads(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.2)
    result = integrate(tmp_path)
    xml = (tmp_path / "scene" / "scene.xml").read_text(encoding="utf-8")
    for token in ("alpha__body", "beta__body", "alpha__col", "beta__col",
                  "alpha__free", "beta__free"):
        assert token in xml
    assert 'name="beta__body" pos="0.2 0 0.05"' in xml
    assert result["n_objects"] == 2
    model = mujoco.MjModel.from_xml_path(result["scene_xml"])
    assert model.nbody >= 3
    bodies = {mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, i) for i in range(model.nbody)}
    assert "alpha__body" in bodies and "beta__body" in bodies


def test_mesh_assets_are_rewritten_and_prefixed(tmp_path):
    _object(tmp_path, "alpha", mesh_asset=True)
    _object(tmp_path, "beta", x=0.2)
    integrate(tmp_path)
    xml = (tmp_path / "scene" / "scene.xml").read_text(encoding="utf-8")
    assert 'name="alpha__m"' in xml
    assert 'file="alpha/meshes/visual/body.obj"' in xml


def test_scene_scan_separated_boxes_have_zero_penetration(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.2)
    result = integrate(tmp_path)
    scan = scene_scan(result["scene_xml"])
    assert scan["total_pairs"] == 1
    assert scan["penetrating_pairs"] == 0
    assert scan["ppen_percent"] == 0.0


def test_scene_scan_counts_cross_object_overlap(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.05)  # 5 cm overlap
    result = integrate(tmp_path)
    scan = scene_scan(result["scene_xml"])
    assert scan["penetrating_pairs"] == 1
    assert scan["ppen_percent"] == 100.0
    assert scan["details"][0]["body_a"].endswith("__body")


def test_scene_scan_tolerance_excludes_millimetre_overlap(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.099)  # 1 mm overlap, below 2 mm tolerance
    result = integrate(tmp_path)
    scan = scene_scan(result["scene_xml"], gates={"penetration_tol_m": 0.002})
    assert scan["penetrating_pairs"] == 0


def test_scene_scan_checks_free_object_pairs(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.05)  # 5 cm overlap
    result = integrate(tmp_path)
    scan = scene_scan(result["scene_xml"], exempt_objects={
        frozenset({"alpha", "beta"})}, free_objects={"beta"})
    assert scan["total_pairs"] == 1
    assert scan["exempt_pairs"] == 0
    assert scan["checked_pairs"] == 1
    assert scan["penetrating_pairs"] == 1
    assert scan["ppen_percent"] == 100.0


def test_export_scene_never_exempts_free_object_pairs(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.05)  # 5 cm overlap
    (tmp_path / "scene").mkdir()
    (tmp_path / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": ["beta"]}), encoding="utf-8")
    report = export_scene(tmp_path)
    assert report["scan"]["exempt_pairs"] == 0
    assert report["scan"]["penetrating_pairs"] == 1


def test_export_scene_exempts_fixture_pairs(tmp_path):
    _object(tmp_path, "alpha", x=0.0)
    _object(tmp_path, "beta", x=0.05)  # 5 cm overlap
    (tmp_path / "scene").mkdir()
    (tmp_path / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": []}), encoding="utf-8")
    report = export_scene(tmp_path)
    assert report["scan"]["exempt_pairs"] == 1
    assert report["scan"]["penetrating_pairs"] == 0
    assert report["scan"]["exempt_by_reason"] == {
        "cross_object_fixture_contact_exempt": 1}
    assert report["scan"]["ppen_percent_no_exempt"] == 100.0
    assert report["scan"]["max_penetration_all_m"] < 0.0


def test_export_scene_writes_report(tmp_path):
    _object(tmp_path, "alpha", x=0.0, freejoint=False)
    _object(tmp_path, "beta", x=0.2, freejoint=False)
    report = export_scene(tmp_path)
    assert report["scan"]["ppen_percent"] == 0.0
    assert "steady" in report and "joint_sweep" in report
    assert (tmp_path / "scene" / "scene_report.json").exists()


def test_integrate_requires_object_xml(tmp_path):
    with pytest.raises(FileNotFoundError):
        integrate(tmp_path)
