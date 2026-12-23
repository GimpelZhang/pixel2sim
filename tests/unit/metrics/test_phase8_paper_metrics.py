"""Phase 8 P1: paper metric stack (E.3.3 / E.6 / E.7) unit tests."""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path

import numpy as np
import pytest


# --------------------------------------------------------------------------
# E.3.3 placement
# --------------------------------------------------------------------------

def test_obj_at_25_tolerance_formula_and_center_vs_size():
    from p2s.metrics.placement import obj_at_25, obj_tolerance

    # Large object: diagonal = sqrt(3), 25% = 0.433 > 0.10 floor.
    gt = [{"id": "a", "center": [0, 0, 0],
           "bbox_min": [0, 0, 0], "bbox_max": [1, 1, 1]}]
    assert obj_tolerance(gt[0]) == pytest.approx(0.25 * math.sqrt(3))
    # Same center but wildly wrong bbox size still passes (center error only).
    pred = [{"id": "a", "center": [0.4, 0, 0]}]
    assert obj_at_25(gt, pred)["obj_at_25"] == 1.0
    pred = [{"id": "a", "center": [0.45, 0, 0]}]
    assert obj_at_25(gt, pred)["obj_at_25"] == 0.0
    # Size mismatch does not matter when the center matches.
    small_pred = [{"id": "a", "center": [0, 0, 0],
                   "bbox_min": [0, 0, 0], "bbox_max": [0.01, 0.01, 0.01]}]
    assert obj_at_25(gt, small_pred)["obj_at_25"] == 1.0
    # Small object: 25% diagonal < 10 cm, so floor = 10 cm applies.
    small_gt = [{"id": "s", "center": [0, 0, 0],
                 "bbox_min": [0, 0, 0], "bbox_max": [0.1, 0.1, 0.1]}]
    assert obj_tolerance(small_gt[0]) == pytest.approx(0.10)
    assert obj_at_25(small_gt, [{"id": "s", "center": [0.09, 0, 0]}])[
        "obj_at_25"] == 1.0
    assert obj_at_25(small_gt, [{"id": "s", "center": [0.11, 0, 0]}])[
        "obj_at_25"] == 0.0


def test_obj_at_25_unmatched_counts_as_failure():
    from p2s.metrics.placement import obj_at_25

    gt = [
        {"id": "a", "center": [0, 0, 0], "diagonal": 1.0},
        {"id": "b", "center": [2, 0, 0], "diagonal": 1.0},
    ]
    pred = [{"id": "a", "center": [0.05, 0, 0]}]  # b unmatched
    result = obj_at_25(gt, pred)
    assert result["passed"] == 1 and result["total"] == 2
    assert result["obj_at_25"] == 0.5


def test_pair_at_10cm_neighbor_criterion_and_unmatched_failure():
    from p2s.metrics.placement import pair_at_10cm

    gt = [
        {"id": "a", "center": [0.0, 0.0, 0.0]},
        {"id": "b", "center": [1.4, 0.0, 0.0]},     # horizontal 1.4 <= 1.5
        {"id": "c", "center": [1.4, 1.6, 0.0]},     # horizontal 1.6 > 1.5 from a
    ]
    # b-c horizontal distance is 1.6 too, so only pair (a,b) is eligible.
    pred = [
        {"id": "a", "center": [0.0, 0.0, 0.0]},
        {"id": "b", "center": [1.49, 0.0, 0.0]},    # offset error 0.09 (pass)
        {"id": "c", "center": [1.4, 1.6, 0.0]},
    ]
    result = pair_at_10cm(gt, pred)
    assert result["total"] == 1
    assert result["pair_at_10cm"] == 1.0
    # Just above 10 cm fails; unmatched endpoint fails; common shift passes.
    pred_fail = [{"id": "a", "center": [0.0, 0.0, 0.0]},
                 {"id": "b", "center": [1.52, 0.0, 0.0]}]
    assert pair_at_10cm(gt, pred_fail)["pair_at_10cm"] == 0.0
    shifted = [{"id": "a", "center": [3.0, -2.0, 0.5]},
               {"id": "b", "center": [4.4, -2.0, 0.5]}]
    assert pair_at_10cm(gt, shifted)["pair_at_10cm"] == 1.0
    unmatched = [{"id": "a", "center": [0.0, 0.0, 0.0]}]
    assert pair_at_10cm(gt, unmatched)["pair_at_10cm"] == 0.0


def test_pair_at_10cm_vertical_offset_counts_as_offset_error():
    from p2s.metrics.placement import pair_at_10cm

    gt = [{"id": "a", "center": [0, 0, 0]}, {"id": "b", "center": [1, 0, 0]}]
    pred = [{"id": "a", "center": [0, 0, 0]},
            {"id": "b", "center": [1, 0, 0.20]}]  # 20 cm vertical offset
    assert pair_at_10cm(gt, pred)["pair_at_10cm"] == 0.0


def test_ocd_cm_matches_and_unmatched_policy():
    from p2s.metrics.placement import ocd_cm

    gt = [
        {"id": "a", "center": [0, 0, 0], "diagonal": 1},
        {"id": "b", "center": [1, 0, 0], "diagonal": 1},
        {"id": "c", "center": [2, 0, 0], "diagonal": 1},
    ]
    pred = [
        {"id": "a", "center": [0.03, 0, 0]},
        {"id": "b", "center": [1.0, 0.04, 0]},
    ]
    result = ocd_cm(gt, pred)
    assert result["matched"] == 2 and result["total_gt"] == 3
    assert result["unmatched"] == ["c"]
    assert result["ocd_cm"] == pytest.approx(3.5)
    assert ocd_cm(gt[:1], [])["ocd_cm"] is None


def test_aggregation_policies_differ_for_failed_scenes():
    from p2s.metrics.aggregation import (valid_equal_mean, worst_fill_mean,
                                         relative_reduction)

    values = [0.2, 0.4, None]  # third scene failed
    valid = valid_equal_mean(values)
    assert valid["mean"] == pytest.approx(0.3)
    assert valid["n_valid"] == 2 and valid["n_missing_or_undelivered"] == 1
    worst = worst_fill_mean(values, fill=1.0)
    assert worst["mean"] == pytest.approx((0.2 + 0.4 + 1.0) / 3)
    assert worst["median"] == pytest.approx(0.4)
    assert relative_reduction(0.4, 0.2) == pytest.approx(0.5)


def test_assign_components_merges_same_object_and_respects_category():
    from p2s.metrics.placement import assign_components_to_gt

    gt = [
        {"id": "a", "category": "box", "center": [0, 0, 0], "diagonal": 1},
        {"id": "b", "category": "can", "center": [1, 0, 0], "diagonal": 1},
    ]
    components = [
        {"id": "p1", "category": "box", "center": [0.0, 0, 0]},
        {"id": "p2", "category": "box", "center": [0.2, 0, 0]},
        {"id": "p3", "category": "can", "center": [0.9, 0, 0]},
    ]
    merged = assign_components_to_gt(
        gt, components, compatible={"box": ["box"], "can": ["can"]})
    assert merged["a"]["center"] == pytest.approx([0.1, 0.0, 0.0])
    assert merged["a"]["components"] == 2
    assert merged["b"]["center"] == pytest.approx([0.9, 0.0, 0.0])


# --------------------------------------------------------------------------
# E.7 Closed
# --------------------------------------------------------------------------

def _write_box(path: Path, extents):
    import trimesh

    trimesh.creation.box(extents=extents).export(path)


def _write_open_box(path: Path, extents):
    import trimesh

    mesh = trimesh.creation.box(extents=extents)
    # Drop the whole -x side (two triangles): open 5-face box.
    keep = mesh.triangles_center[:, 0] > -float(extents[0]) / 2.0 + 1e-6
    mesh.update_faces(keep)
    mesh.export(path)


def test_closure_reuses_inspect_file_and_area_weights(tmp_path):
    import trimesh
    from p2s.metrics.closure import inspect_mesh_closure, scene_closure

    closed = tmp_path / "closed.obj"
    open_mesh = tmp_path / "open.obj"
    _write_box(closed, (1, 1, 1))            # area 6
    _write_open_box(open_mesh, (2, 2, 2))    # 5 faces * 4 = 20
    info_closed = inspect_mesh_closure(closed)
    info_open = inspect_mesh_closure(open_mesh)
    assert info_closed["closed"] is True and info_closed["area"] == pytest.approx(6.0)
    assert info_open["closed"] is False and info_open["area"] == pytest.approx(20.0)
    result = scene_closure([{"id": "c", "path": str(closed)},
                            {"id": "o", "path": str(open_mesh)}])
    assert result["closed_percent"] == pytest.approx(100.0 * 6.0 / 26.0, abs=1e-6)
    assert result["passing_mesh_count"] == 1 and result["mesh_count"] == 2


def test_closure_coverage_penalty_adds_gt_area_as_failure(tmp_path):
    from p2s.metrics.closure import (aggregate_closed,
                                     scene_closure_with_coverage_penalty)

    first = scene_closure_with_coverage_penalty(
        [{"closed": True, "area": 6.0}], {"missing": 6.0})
    assert first["closed_percent"] == pytest.approx(100.0)
    assert first["coverage_penalty"]["closed_percent"] == pytest.approx(50.0)
    assert first["coverage_penalty"]["area_source"] == "gt"
    second = scene_closure_with_coverage_penalty(
        [{"closed": True, "area": 4.0}], {"missing": 0.0})
    summary = aggregate_closed({"s1": first, "s2": second,
                                "failed": {"closed_percent": None,
                                           "coverage_penalty": {"closed_percent": None}}})
    assert summary["primary"]["mean"] == pytest.approx(100.0)
    assert summary["primary"]["n_valid"] == 2
    assert summary["coverage_penalty"]["mean"] == pytest.approx(75.0)


def test_inspect_mesh_closure_missing_file_fails_closed(tmp_path):
    from p2s.metrics.closure import inspect_mesh_closure

    result = inspect_mesh_closure(tmp_path / "missing.obj")
    assert result["closed"] is False and result["error"] == "missing"


# --------------------------------------------------------------------------
# Scene DINOv3 (16 fixed view IDs)
# --------------------------------------------------------------------------

def test_scene_dinov3_fixed_pairs_and_legacy_kept_separate(monkeypatch):
    from p2s.metrics import similarity
    from p2s.metrics.scene_dinov3 import (FIXED_VIEWS_16, legacy_scene_dinov3,
                                          scene_dinov3_pairs)

    assert len(FIXED_VIEWS_16) == 16
    table = {f"img_{view}.png": np.eye(16)[i]
             for i, view in enumerate(FIXED_VIEWS_16)}

    def fake_encode(paths, encoder="dinov3", device="cuda", batch_size=16,
                    model_name=None):
        return np.stack([table[str(p)] for p in paths])

    monkeypatch.setattr(similarity, "encode_images", fake_encode)
    ref = {view: f"img_{view}.png" for view in FIXED_VIEWS_16}
    pred = {view: f"img_{view}.png" for view in FIXED_VIEWS_16}
    # Scramble one prediction's view id: fixed pairing must detect mismatch.
    pred["orbit00"], pred["orbit01"] = pred["orbit01"], pred["orbit00"]
    result = scene_dinov3_pairs(ref, pred, views=FIXED_VIEWS_16)
    assert result["n_pairs"] == 16
    assert result["per_view"]["orbit00"] == pytest.approx(0.0)
    assert result["per_view"]["orbit02"] == pytest.approx(1.0)
    assert result["scene_dinov3"] == pytest.approx(14.0 / 16.0)
    # Legacy 4-view Hungarian best assignment on the same vectors can match.
    legacy = legacy_scene_dinov3(ref, pred)
    assert legacy["matching"] == "legacy_hungarian_best_assignment"
    assert legacy["n_views"] == 4


def test_scene_dinov3_aggregation_excludes_undelivered():
    from p2s.metrics.scene_dinov3 import aggregate_scene_dinov3

    summary = aggregate_scene_dinov3({
        "a": {"scene_dinov3": 0.6},
        "b": {"scene_dinov3": 0.8},
        "failed": {"scene_dinov3": None},
    })
    assert summary["mean"] == pytest.approx(0.7)
    assert summary["n_valid"] == 2 and summary["n_missing_or_undelivered"] == 1


# --------------------------------------------------------------------------
# MLLM judge
# --------------------------------------------------------------------------

def test_mllm_prompt_matches_paper_and_32_labeled_images(tmp_path, monkeypatch):
    from PIL import Image
    from p2s.metrics import scene_dinov3
    from p2s.metrics.mllm_score import (build_judge_content, judge_prompt,
                                        load_judge_config)

    cfg = load_judge_config()
    prompt = judge_prompt(cfg)
    for phrase in ("Fixed-view RoboCasa static reconstruction evaluation",
                   "complete:", "layout:", "function:",
                   "Required JSON schema", "1 (very poor) to 7 (excellent)"):
        assert phrase in prompt
    scene_dir = tmp_path / "scene"
    pred_dir = tmp_path / "pred"
    (scene_dir / "rgb").mkdir(parents=True)
    pred_dir.mkdir()
    views = list(scene_dinov3.FIXED_VIEWS_16)
    for view in views:
        Image.new("RGB", (1280, 512), (10, 20, 30)).save(
            scene_dir / "rgb" / f"{view}.png")
        Image.new("RGB", (512, 1280), (40, 50, 60)).save(pred_dir / f"{view}.png")
    built = build_judge_content(scene_dir, pred_dir, views=views,
                                max_long_edge=640)
    assert built["n_images"] == 32
    assert built["missing"] == []
    labels = [b["text"] for b in built["content"] if b["type"] == "text"]
    assert len(labels) == 32
    assert "view=orbit00 | source=GT" in labels
    assert "view=orbit00 | source=prediction" in labels
    for block in built["content"]:
        if block["type"] != "image":
            continue
        raw = base64.b64decode(block["source"]["data"])
        with Image.open(__import__("io").BytesIO(raw)) as image:
            assert max(image.size) <= 640
            assert image.size in ((640, 256), (256, 640))


def test_mllm_parse_response_and_repeat_averaging():
    from p2s.metrics.mllm_score import parse_judge_response

    raw = '```json\n{"complete": 6, "layout": 5, "function": 7, ' \
          '"reasoning": {"complete": "ok", "layout": "ok", "function": "ok"}}\n```'
    parsed = parse_judge_response(raw)
    assert (parsed["complete"], parsed["layout"], parsed["function"]) == (6, 5, 7)
    for bad in ("", '{"complete": 8, "layout": 4, "function": 4}',
                '{"complete": 4.5, "layout": 4, "function": 4}',
                '{"complete": 4, "layout": 4}'):
        with pytest.raises(ValueError):
            parse_judge_response(bad)


def test_mllm_judge_scene_averages_repeats(tmp_path, monkeypatch):
    from PIL import Image
    from p2s.metrics import scene_dinov3
    from p2s.metrics.mllm_score import judge_scene

    scene_dir = tmp_path / "scene"
    pred_dir = tmp_path / "pred"
    (scene_dir / "rgb").mkdir(parents=True)
    pred_dir.mkdir()
    for view in scene_dinov3.FIXED_VIEWS_16:
        Image.new("RGB", (32, 32), (1, 2, 3)).save(scene_dir / "rgb" / f"{view}.png")
        Image.new("RGB", (32, 32), (3, 2, 1)).save(pred_dir / f"{view}.png")

    class Turn:
        text = '{"complete": 6, "layout": 4, "function": 5, "reasoning": {}}'

    responses = [
        Turn(),
        type("T", (), {"text": '{"complete": 4, "layout": 6, "function": 5, "reasoning": {}}'})(),
    ]

    class FakeClient:
        def __init__(self):
            self.calls = []

        def run_turn(self, messages, **kwargs):
            self.calls.append(kwargs)
            return responses[len(self.calls) - 1]

    client = FakeClient()
    result = judge_scene(scene_dir, pred_dir, client=client, repeats=2)
    assert len(client.calls) == 2
    assert result["complete"] == pytest.approx(5.0)
    assert result["layout"] == pytest.approx(5.0)
    assert result["function"] == pytest.approx(5.0)
    assert result["n_images"] == 32


# --------------------------------------------------------------------------
# E.6 ppen_paper (manifold3d)
# --------------------------------------------------------------------------

def _box_obj(path: Path, extents=(1.0, 1.0, 1.0)):
    import trimesh

    path.parent.mkdir(parents=True, exist_ok=True)
    trimesh.creation.box(extents=extents).export(path)


def _scene_xml(path: Path, objects):
    """objects: list of (name, pos, mesh_file, mobile_rotation_deg?)."""
    asset = "\n".join(
        f'    <mesh name="{name}_mesh" file="{mesh}"/>' for name, _, mesh, _ in objects)
    bodies = []
    for name, pos, _, rotating in objects:
        pos_text = " ".join(str(v) for v in pos)
        quat = ' quat="1 0 0 0"'
        if rotating:
            quat = ' quat="0.7071067811865476 0 0 0.7071067811865476"'
        bodies.append(f'''    <body name="{name}__body" pos="{pos_text}"{quat}>
      <freejoint name="{name}_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="{name}_v" type="mesh" mesh="{name}_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
    </body>''')
    xml = f'''<mujoco model="test_scene">
  <compiler angle="radian" meshdir="meshes"/>
  <asset>
{asset}
  </asset>
  <worldbody>
{chr(10).join(bodies)}
  </worldbody>
</mujoco>
'''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(xml, encoding="utf-8")


def test_manifold3d_import_and_thickness_threshold(tmp_path):
    import manifold3d  # noqa: F401  (precheck固化)
    from p2s.metrics.ppen_paper import evaluate_scene

    _box_obj(tmp_path / "meshes" / "a.obj")
    _box_obj(tmp_path / "meshes" / "b.obj")
    # Overlap 0.5 m: d=2*0.5/(4*sqrt(3))=0.1443 > 0.005.
    _scene_xml(tmp_path / "scene.xml",
               [("a", (0.0, 0.0, 0.0), "a.obj", 0.0),
                ("b", (0.5, 0.0, 0.0), "b.obj", 0.0)])
    result = evaluate_scene(tmp_path / "scene.xml", state_mode="rest")
    assert result["ppen_percent"] == pytest.approx(100.0)
    assert result["rest"]["total_link_pairs"] == 1
    detail = result["rest"]["details"][0]
    assert detail["d"] == pytest.approx(0.5 / (2.0 * math.sqrt(3)), rel=1e-6)
    assert detail["volume"] == pytest.approx(0.5, rel=1e-5)
    assert detail["area"] == pytest.approx(4.0, rel=1e-5)
    # Tiny 1 mm overlap: d ~ 0.00058 < 0.005 => not penetrating.
    _scene_xml(tmp_path / "scene_near.xml",
               [("a", (0.0, 0.0, 0.0), "a.obj", 0.0),
                ("b", (0.999, 0.0, 0.0), "b.obj", 0.0)])
    near = evaluate_scene(tmp_path / "scene_near.xml", state_mode="rest")
    assert near["ppen_percent"] == pytest.approx(0.0)
    assert near["rest"]["details"] == []


def test_ppen_paper_separated_boxes_and_object_pair_column(tmp_path):
    from p2s.metrics.ppen_paper import evaluate_scene

    _box_obj(tmp_path / "meshes" / "a.obj")
    _box_obj(tmp_path / "meshes" / "b.obj")
    _scene_xml(tmp_path / "scene.xml",
               [("a", (0.0, 0.0, 0.0), "a.obj", 0.0),
                ("b", (2.0, 0.0, 0.0), "b.obj", 0.0)])
    result = evaluate_scene(tmp_path / "scene.xml", state_mode="rest")
    assert result["ppen_percent"] == pytest.approx(0.0)
    assert result["rest"]["total_object_pairs"] == 1
    assert result["rest"]["penetrating_objects"] == []


def test_ppen_v1_object_self_intersection_variant(tmp_path):
    from p2s.metrics.ppen_paper import evaluate_scene_v1

    _box_obj(tmp_path / "meshes" / "box.obj", (0.2, 0.2, 0.2))
    # Two single-link objects overlapping across objects: v1 self-intersection
    # metric does not count cross-object overlap -> 0%.
    _scene_xml(tmp_path / "cross.xml",
               [("a", (0.0, 0.0, 0.0), "box.obj", 0.0),
                ("b", (0.1, 0.0, 0.0), "box.obj", 0.0)])
    cross = evaluate_scene_v1(tmp_path / "cross.xml")
    assert cross["total_objects"] == 2
    assert cross["ppen_v1_percent"] == 0.0
    # Object A has two links (root + hinged child) overlapping at rest -> self
    # intersection; object B is separate -> 1/2 objects = 50%.
    xml = '''<mujoco model="v1_scene">
  <compiler angle="radian" meshdir="meshes"/>
  <asset><mesh name="box_mesh" file="box.obj"/></asset>
  <worldbody>
    <body name="objA__body" pos="0 0 0">
      <freejoint name="A_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="A_base" type="mesh" mesh="box_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
      <body name="objA__lid" pos="0 0 0">
        <joint name="A_hinge" type="hinge" axis="0 0 1" range="-1 1"/>
        <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
        <geom name="A_lid" type="mesh" mesh="box_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
      </body>
    </body>
    <body name="objB__body" pos="2 0 0">
      <freejoint name="B_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="B_v" type="mesh" mesh="box_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
    </body>
  </worldbody>
</mujoco>
'''
    (tmp_path / "self.xml").write_text(xml, encoding="utf-8")
    result = evaluate_scene_v1(tmp_path / "self.xml")
    assert result["total_objects"] == 2
    assert result["objects_with_self_intersection"] == 1
    assert result["ppen_v1_percent"] == pytest.approx(50.0)
    assert result["comparable_absolute"] is False


def test_ppen_paper_state_sweep_reports_object_union(tmp_path):
    from p2s.metrics.ppen_paper import _state_plan, evaluate_scene

    # Static box at x=1.2; a hinged arm (hinge at object origin, z axis) holds
    # a small box centred at x=1.1 at rest; rotating 90 deg about z sweeps it
    # to y=1.1, away from the static box => no sweep penetration; rotating
    # the negative direction also sweeps away. We instead place a static box
    # at y=1.2 so the +90 deg protocol/sweep state hits it, while rest is
    # clean.
    _box_obj(tmp_path / "meshes" / "small.obj", (0.2, 0.2, 1.0))
    _box_obj(tmp_path / "meshes" / "static.obj", (0.2, 0.2, 1.0))
    xml = '''<mujoco model="hinge_scene">
  <compiler angle="radian" meshdir="meshes"/>
  <asset>
    <mesh name="arm_mesh" file="small.obj"/>
    <mesh name="static_mesh" file="static.obj"/>
  </asset>
  <worldbody>
    <body name="arm_obj__body" pos="0 0 0">
      <freejoint name="arm_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="arm_base" type="mesh" mesh="arm_mesh" pos="1.1 0 0" group="2" contype="0" conaffinity="0" mass="0"/>
      <body name="arm_obj__arm" pos="0 0 0">
        <joint name="arm_hinge" type="hinge" axis="0 0 1" range="-1.57 1.57"/>
        <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
        <geom name="arm_link" type="mesh" mesh="arm_mesh" pos="1.1 0 0" group="2" contype="0" conaffinity="0" mass="0"/>
      </body>
    </body>
    <body name="static_obj__body" pos="0 1.2 0">
      <freejoint name="static_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="static_v" type="mesh" mesh="static_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
    </body>
  </worldbody>
</mujoco>
'''
    (tmp_path / "scene_hinge.xml").write_text(xml, encoding="utf-8")
    rest = evaluate_scene(tmp_path / "scene_hinge.xml", state_mode="rest")
    # The base link and arm link overlap at rest? They are coincident meshes
    # at x=1.1 => rest already has an intra-object penetration.
    assert rest["state_mode"] == "rest"
    all_states = evaluate_scene(tmp_path / "scene_hinge.xml", state_mode="all")
    assert all_states["states"]["states_evaluated"] > 1
    assert all_states["states"]["by_set"]["sweeps"] == 129
    assert "arm_obj" in all_states["penetrating_objects_any"]
    assert "static_obj" in all_states["penetrating_objects_any"]
