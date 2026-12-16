"""Phase 5 P2/E3: anchored scene export and unified interaction scope."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from p2s.scene.assembly import _strip_freejoints
from p2s.scene.scan import is_movable_part, steady_state_scene


def _scene_xml() -> str:
    return """<mujoco><worldbody>
  <body name="cab__body" pos="0 0 0">
    <freejoint name="cab__free"/>
    <geom name="cab__geom" type="box" size="0.3 0.2 0.5"/>
    <body name="cab__door" pos="0 0 0">
      <joint name="cab__door_hinge" type="hinge" axis="0 0 1" range="0 1"/>
      <geom name="cab__door_geom" type="box" size="0.2 0.01 0.4"/>
    </body>
    <body name="cab__knob" pos="0 0 0">
      <joint name="cab__knob_hinge" type="hinge" axis="0 1 0" range="0 1"/>
      <geom name="cab__knob_geom" type="box" size="0.02 0.02 0.02"/>
    </body>
  </body>
  <body name="p3_free_box__body" pos="1 0 0">
    <freejoint name="p3_free_box__free"/>
    <geom name="p3_free_box__geom" type="box" size="0.02 0.02 0.03"/>
  </body>
</worldbody></mujoco>"""


def test_strip_freejoints_welds_fixture_and_freezes_decorative_joints(tmp_path: Path):
    xml = tmp_path / "scene.xml"
    xml.write_text(_scene_xml(), encoding="utf-8")
    removed, frozen = _strip_freejoints(xml, {"cab"})
    assert removed == 1
    assert frozen == ["cab__knob_hinge"]
    root = ET.parse(xml).getroot()
    bodies = {body.get("name"): body for body in root.iter("body")}
    assert bodies["cab__body"].find("freejoint") is None
    assert bodies["p3_free_box__body"].find("freejoint") is not None
    joints = [joint.get("name") for joint in root.iter("joint")]
    assert "cab__door_hinge" in joints
    assert "cab__knob_hinge" not in joints


def test_is_movable_part_only_doors_drawers_and_slides():
    assert is_movable_part("cab__door_hinge", "cab__door") is True
    assert is_movable_part("drawer_slide", "drawer") is True
    assert is_movable_part("left_slide", "left") is True
    assert is_movable_part("front_left_foot_screw", "foot_screw") is False
    assert is_movable_part("sink_faucet__lever_turn", "lever") is False
    assert is_movable_part("knob_hinge", "knob") is False


def test_steady_state_scene_accepts_anchored_flag(tmp_path: Path):
    # A simple welded box has no free body and is steady in anchored mode.
    xml = tmp_path / "scene.xml"
    xml.write_text(
        "<mujoco><option gravity='0 0 -9.81'/><worldbody>"
        "<body name='a__b' pos='0 0 0.5'>"
        "<geom name='g' type='box' size='0.1 0.1 0.1'/></body>"
        "</worldbody></mujoco>", encoding="utf-8")
    anchored = steady_state_scene(xml, anchored=True)
    assert anchored["ok"] is True
    assert "root_drift_1s_to_2s_m" not in (anchored.get("checks") or {})
