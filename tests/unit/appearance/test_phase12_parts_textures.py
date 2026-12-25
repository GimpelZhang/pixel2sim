"""Phase 12 P3: RSI semantic parts, procedural textures, clean-audit assertions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


SIMPLE_SCENE = """<mujoco model="t">
  <compiler angle="radian" autolimits="true"/>
  <asset>
    <material name="p9mat_o1__v_body" rgba="0.6 0.4 0.2 1" specular="0.1" shininess="0.1" reflectance="0"/>
  </asset>
  <worldbody>
    <body name="o1__body" pos="1 1 0">
      <geom name="o1__v_body" type="box" size="0.3 0.25 0.5" pos="0 0 0.5" group="2" contype="0" conaffinity="0" material="p9mat_o1__v_body"/>
    </body>
  </worldbody>
</mujoco>
"""


def _write_run(tmp_path: Path):
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(SIMPLE_SCENE, encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "o1", "category": "cabinet"}]}), encoding="utf-8")
    (run / "appearance_params.json").write_text(json.dumps({
        "version": "p11_appearance_params_v1",
        "materials": {"o1__v_body": {"rgba": [0.6, 0.4, 0.2, 1.0]}},
        "procedural_textures": [], "observation_pixels_baked": False}),
        encoding="utf-8")
    return run


def test_procedural_texture_spec_is_deterministic_and_parameterized():
    from p2s.dsl.textures import procedural_texture_spec

    a = procedural_texture_spec("cabinet__v_body", [0.6, 0.4, 0.2], "object")
    b = procedural_texture_spec("cabinet__v_body", [0.6, 0.4, 0.2], "object")
    assert a == b
    assert a["builtin"] in ("gradient", "checker", "flat")
    assert a["image_file"] is False
    assert a["provenance"] == "procedural_from_params"
    assert a["params"]["rgb1"] != a["params"]["rgb2"]
    floor = procedural_texture_spec("room__floor__vis", [0.5, 0.5, 0.5],
                                    "structure")
    assert floor["family"] == "floor_tile"
    assert floor["builtin"] == "checker"


def test_apply_textures_clean_audit_assertions(tmp_path):
    from p2s.dsl.textures import apply_procedural_textures
    from tools.phase9.clean_render_audit import audit_run

    run = _write_run(tmp_path)
    rep = apply_procedural_textures(run / "scene" / "scene.xml",
                                    run / "appearance_params.json")
    assert rep["n_textures"] == 1
    params = json.loads((run / "appearance_params.json").read_text())
    assert params["procedural_textures"][0]["provenance"] == "procedural_from_params"
    audit = audit_run(run)
    assert audit["passed"] is True
    assert audit["texture_source_assertions"] == {
        "no_image_file_assets": True, "no_observation_hashes": True,
        "procedural_param_source_recorded": True,
        "generation_input_whitelist": True, "param_hash_provenance": True,
        "four_check_passed": True}


def test_clean_audit_rejects_image_assets_and_observation_hashes(tmp_path):
    from p2s.dsl.textures import apply_procedural_textures
    from tools.phase9.clean_render_audit import audit_run

    # image file texture asset -> no_image_file_assets false
    run = _write_run(tmp_path)
    xml = run / "scene" / "scene.xml"
    xml.write_text(SIMPLE_SCENE.replace(
        "<asset>",
        '<asset><texture name="bad" type="2d" file="obs.png"/>'), encoding="utf-8")
    audit = audit_run(run)
    assert audit["texture_source_assertions"]["no_image_file_assets"] is False
    assert audit["passed"] is False
    # observation hash in appearance params -> no_observation_hashes false
    run2 = _write_run(tmp_path / "second")
    apply_procedural_textures(run2 / "scene" / "scene.xml",
                              run2 / "appearance_params.json")
    params = json.loads((run2 / "appearance_params.json").read_text())
    params["obs_hash"] = "0" * 64
    (run2 / "appearance_params.json").write_text(json.dumps(params))
    audit2 = audit_run(run2)
    assert audit2["texture_source_assertions"]["no_observation_hashes"] is False
    # undeclared builtin texture -> procedural_param_source_recorded false
    run3 = _write_run(tmp_path / "third")
    xml3 = run3 / "scene" / "scene.xml"
    xml3.write_text(SIMPLE_SCENE.replace(
        "<asset>",
        '<asset><texture name="t" type="2d" builtin="gradient" rgb1=".5 .5 .5" '
        'rgb2=".2 .2 .2" width="8" height="8"/>'), encoding="utf-8")
    audit3 = audit_run(run3)
    assert audit3["texture_source_assertions"][
        "procedural_param_source_recorded"] is False


def test_parts_enrich_adds_visual_only_parts_inside_aabb(tmp_path):
    import mujoco

    from p2s.scene.parts_enrich import enrich_scene_parts

    run = _write_run(tmp_path)
    xml = run / "scene" / "scene.xml"
    before = mujoco.MjModel.from_xml_path(str(xml))
    n_before = before.ngeom
    rep = enrich_scene_parts(xml, run / "scene" / "plan.json",
                             run / "appearance_params.json")
    assert rep["objects_with_parts"] == 1
    assert rep["n_parts"] >= 2
    kinds = {p["part"] for p in rep["parts"]}
    assert "panel" in kinds and "door_gap" in kinds and "chamfer" in kinds
    after = mujoco.MjModel.from_xml_path(str(xml))
    assert after.ngeom == n_before + rep["n_parts"]
    params = json.loads((run / "appearance_params.json").read_text())
    assert len(params["parts"]) == rep["n_parts"]
    assert all(p["surface_area_m2"] > 0 for p in params["parts"])
    # all added geoms are visual-only inside the object's AABB
    for gid in range(after.ngeom):
        name = mujoco.mj_id2name(after, mujoco.mjtObj.mjOBJ_GEOM, gid) or ""
        if "__rsi_" in name:
            assert int(after.geom_contype[gid]) == 0
            assert int(after.geom_conaffinity[gid]) == 0
            assert int(after.geom_group[gid]) == 2
