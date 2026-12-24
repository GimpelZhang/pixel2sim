"""Phase 10 P1/P2/P6 unit tests: box refit, room structure, range IoU, critic."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def test_box_refit_from_evidence_recovers_box(tmp_path):
    from p2s.measurement.box_refit import refit_box_from_evidence

    # One view (identity camera) with a 0.4 x 0.3 m box patch at depth 2 m.
    h = w = 64
    K = [[50.0, 0.0, 32.0], [0.0, 50.0, 32.0], [0.0, 0.0, 1.0]]
    T = np.eye(4)
    T[:3, 3] = [0.0, 0.0, -2.0]  # camera at +z=2 looking -z? R=I, center=-R^T t=(0,0,2)
    T[0, 0], T[1, 1], T[2, 2] = -1.0, 1.0, 1.0  # flip x so det stays...
    # Simpler: backproject mask manually through a canonical view.
    view = {"name": "orbit00", "K": K, "T_world_to_cam": np.eye(4).tolist()}
    mask = np.zeros((h, w), dtype=bool)
    mask[24:44, 20:44] = True  # 20x24 px at depth 2 m -> 0.8 x 0.96 m patch
    depth = np.where(mask, 2.0, 5.0)
    ev = tmp_path / "evidence"
    (ev / "mask").mkdir(parents=True)
    (ev / "depth").mkdir(parents=True)
    np.save(ev / "mask" / "orbit00.npy", mask)
    np.save(ev / "depth" / "orbit00.npy", depth)
    (tmp_path / "cameras.json").write_text(json.dumps(
        {"views": [view], "resolution": [64, 64]}), encoding="utf-8")
    (tmp_path / "facts.json").write_text(json.dumps({"bbox": {
        "min": [0, 0, 0], "max": [1, 1, 1], "center": [0.5, 0.5, 0.5],
        "size": [1, 1, 1]}}), encoding="utf-8")
    res = refit_box_from_evidence(tmp_path, apply_prior=False)
    assert res is not None
    assert res["n_views"] == 1
    # patch spans 24 px in x -> 24/50*2 = 0.96 m ; 20 px y -> 0.80 m
    size = sorted(res["bbox"]["size"])
    assert size[0] == pytest.approx(0.04, abs=0.05)  # z thickness due to 2-98 pct
    assert size[1] == pytest.approx(0.80, abs=0.1)
    assert size[2] == pytest.approx(0.96, abs=0.1)


def _synthetic_cameras():
    # four cameras in a horizontal ring at z=2 looking with up=+z
    R = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
    views = []
    for i, (x, y) in enumerate([(1, 0), (0, 1), (-1, 0), (0, -1)]):
        c = np.array([x, y, 2.0])
        t = -R @ c
        T = np.eye(4)
        T[:3, :3] = R
        T[:3, 3] = t
        views.append({"name": f"orbit0{i}", "K": np.eye(3).tolist(),
                      "T_world_to_cam": T.tolist()})
    return {"views": views}


def test_extract_room_structure_and_inject_clean(tmp_path, monkeypatch):
    from p2s.scene import room_structure as rs
    from tools.phase9.clean_render_audit import audit_run

    cameras = _synthetic_cameras()
    # synthetic planes: floor z=0 (normal +z), wall y=0 (normal +y, inward)
    xx, yy = np.meshgrid(np.linspace(-1, 1, 8), np.linspace(-1, 1, 8))
    floor_pts = np.stack([xx.ravel(), yy.ravel(), np.zeros(xx.size)], axis=1)
    wall_xz = np.stack([xx.ravel(), np.zeros(xx.size),
                        np.linspace(0, 2, xx.size)], axis=1)
    planes = {"n_points": 2000, "planes": [
        {"normal": [0.0, 0.0, 1.0], "offset": 0.0, "inlier_count": 600,
         "support_views": 4, "points": floor_pts},
        {"normal": [0.0, 1.0, 0.0], "offset": 0.0, "inlier_count": 500,
         "support_views": 4, "points": wall_xz},
    ]}
    monkeypatch.setattr(rs, "fit_planes_with_inliers",
                        lambda depths, cams, **kw: planes)
    structure = rs.extract_room_structure("synthetic", cameras, {}, )
    assert structure["present"]["floor"] is True
    assert structure["present"]["walls"] == 1
    assert structure["entities"]
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(
        "<mujoco><asset></asset><worldbody>"
        '<body name="obj__b"><geom name="obj__v" type="box" size="0.1 0.1 0.1" '
        'group="2" contype="0" conaffinity="0"/></body>'
        "</worldbody></mujoco>", encoding="utf-8")
    rs.inject_structure(run / "scene" / "scene.xml", structure["entities"])
    audit = audit_run(run)
    assert audit["geometry_clean"] is True
    assert audit["texture_clean"] is True
    # quaternions must be valid (right-handed) -> mujoco loads the scene
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(run / "scene" / "scene.xml"))
    names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, i)
             for i in range(model.nbody)]
    assert any(str(n).startswith("room__floor") for n in names)
    assert any(str(n).startswith("room__wall_0") for n in names)


def test_interval_iou_and_motion_capability():
    from tools.phase10.artic_range_eval import (interval_iou,
                                                motion_capability)

    assert interval_iou([-1.5, 0.0], [-0.5, 0.0]) == pytest.approx(0.5 / 1.5)
    assert interval_iou([0.0, 1.0], [0.0, 1.0]) == pytest.approx(1.0)
    assert motion_capability([0.0, 1.0], [0.0, 0.02], 0.02) == "severely_narrowed"
    assert motion_capability([0.0, 1.0], [0.0, 0.0], 0.0) == "collapsed"
    assert motion_capability([0.0, 1.0], [0.0, 0.98], 0.98) == "full"


def test_critic_config_requires_gt_free_and_prompt_hash():
    import hashlib

    import yaml

    root = Path(__file__).resolve().parents[3]
    cfg = yaml.safe_load((root / "configs" / "critic_model.yaml")
                         .read_text(encoding="utf-8"))
    assert cfg["model"] == "gpt-6-luna"
    assert cfg["pilot"]["scene"] == "robocasa_layout08_style01"
    assert cfg["pilot"]["calls_max"] == 5
    assert "scenes_p8/_gt" in cfg["input_evidence_whitelist"]["gt_path_marker"]
    assert "gt_objects" in cfg["input_evidence_whitelist"]["forbidden"]
    prompt = (root / cfg["prompt"]["file"]).read_text(encoding="utf-8")
    assert hashlib.sha256(prompt.encode("utf-8")).hexdigest() == cfg["prompt"]["sha256"]


def test_receipts_dedup_after_p4_pilot(tmp_path):
    # synthetic duplicate receipt keys are deduplicated (resume-safe)
    from tools.phase10.receipts_dedup import count_receipts

    traces = tmp_path / "traces"
    traces.mkdir()
    rows = [
        {"object_id": "scene", "round": 1, "role": "critic", "call_seq": 1},
        {"object_id": "scene", "round": 1, "role": "critic", "call_seq": 1},
        {"object_id": "scene", "round": 1, "role": "critic", "call_seq": 3},
    ]
    (traces / "tool_receipts.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert count_receipts(tmp_path)["unique_calls"] == 2
