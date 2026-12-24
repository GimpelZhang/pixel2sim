"""Phase 9 P4: parametric appearance materials/lighting stay clean."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from p2s.appearance.fit_materials import _apply_materials_and_lights
from tools.phase9.clean_render_audit import audit_run

SCENE_XML = """<mujoco model="t">
  <asset>
    <mesh name="m1" file="o/visual/body.obj"/>
    <texture name="old_baked" type="2d" file="baked.png"/>
    <material name="old_mat" texture="old_baked"/>
  </asset>
  <worldbody>
    <body name="o__body" pos="0 0 0">
      <geom name="g1" type="mesh" mesh="m1" contype="0" conaffinity="0" group="2" material="old_mat"/>
    </body>
  </worldbody>
</mujoco>
"""


def test_apply_materials_removes_textures_and_sets_per_geom_colour(tmp_path):
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    xml = run / "scene" / "scene.xml"
    xml.write_text(SCENE_XML, encoding="utf-8")
    colors = {"g1": [0.6, 0.3, 0.2]}
    lighting = {
        "headlight": {"ambient": [0.4, 0.4, 0.4],
                      "diffuse": [0.6, 0.6, 0.6],
                      "specular": [0.05, 0.05, 0.05]},
        "lights": [{"name": "p9_key_light", "directional": "true",
                    "dir": [0.3, 0.4, -1.0], "diffuse": [0.5, 0.5, 0.5],
                    "specular": [0.1, 0.1, 0.1], "castshadow": "false"}],
        "specular": 0.1, "shininess": 0.1,
    }
    _apply_materials_and_lights(xml, colors, lighting)
    root = ET.parse(xml).getroot()
    # No texture assets remain; procedural/parametric material declared.
    assert root.findall("./asset/texture") == []
    mats = {m.get("name"): m for m in root.findall("./asset/material")}
    assert "p9mat_g1" in mats
    assert mats["p9mat_g1"].get("rgba").startswith("0.600000 0.300000 0.200000")
    geom = root.find("./worldbody/body/geom")
    assert geom.get("material") == "p9mat_g1"
    assert root.find("./worldbody/light").get("name") == "p9_key_light"


def test_fitted_appearance_params_pass_clean_audit(tmp_path):
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    xml = run / "scene" / "scene.xml"
    xml.write_text(SCENE_XML, encoding="utf-8")
    lighting = {"headlight": {"ambient": [0.4, 0.4, 0.4],
                              "diffuse": [0.6, 0.6, 0.6],
                              "specular": [0.05, 0.05, 0.05]},
                "lights": [], "specular": 0.1, "shininess": 0.1}
    _apply_materials_and_lights(xml, {"g1": [0.5, 0.5, 0.5]}, lighting)
    (run / "appearance_params.json").write_text(json.dumps({
        "version": "p9_appearance_params_v1",
        "provenance": "param_fitted_from_observations",
        "procedural_textures": [],
        "observation_pixels_baked": False,
        "materials": {"g1": {"rgba": [0.5, 0.5, 0.5, 1.0]}},
    }), encoding="utf-8")
    audit = audit_run(run)
    assert audit["geometry_clean"] is True
    assert audit["texture_clean"] is True
    assert audit["passed"] is True
    assert audit["appearance_params_found"] is True
