#!/usr/bin/env python3
"""Phase 5 P3: extract ground-truth fixture AABBs for the five scenes.

The Phase 3 ``_gt/<scene>/scene_truth.json`` stores body positions and joints
but not fixture extents, and ``mj_saveLastXML`` failed in that render session.
This tool rebuilds each RoboCasa (layout, style, seed) environment with the
same recipe as ``tools/phase3_render_scenes.py`` and writes world-frame AABB
sizes per fixture group (same ``_group`` naming as the plan/census) to
``scenes_p3/_gt/<scene>/fixture_boxes.json``.

Must run in the container with the RoboCasa venv packages on PYTHONPATH:

    docker run --rm --network none -v /mnt/E:/mnt/E -v $PWD:/workspace \\
        -w /workspace -e PYTHONPATH=/mnt/E/venvs/robocasa/lib/python3.12/site-packages:/mnt/E/pixel2sim/third_party/robocasa:/mnt/E/pixel2sim/third_party/robosuite_master \\
        --entrypoint /opt/venv/bin/python p2s:phase2 \\
        tools/phase5/extract_scene_gt_boxes.py
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENES = [
    ("robocasa_layout02_style01", 2, 1),
    ("robocasa_layout04_style03", 4, 3),
    ("robocasa_layout05_style05", 5, 5),
    ("robocasa_layout07_style07", 7, 7),
    ("robocasa_layout09_style09", 9, 9),
]


def _load_render_tool():
    path = ROOT / "tools" / "phase3_render_scenes.py"
    spec = importlib.util.spec_from_file_location("phase3_render_scenes", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_plan_tool():
    path = ROOT / "tools" / "phase3_build_scene_plans.py"
    spec = importlib.util.spec_from_file_location("phase3_build_scene_plans", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _geom_world_aabb(model, data, geom_id: int):
    import numpy as np

    aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
    # MuJoCo geom_aabb is (center, half-size) in the geom frame.
    lo = aabb[:3] - aabb[3:]
    hi = aabb[:3] + aabb[3:]
    corners = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                          for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
    world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id], dtype=float)
    return world.min(axis=0), world.max(axis=0)


def is_marker_geom(center_z: float, *, threshold_m: float = 5.0) -> bool:
    """RoboCasa places 1 cm marker geoms at z=10; skip them in fixture GT."""
    return float(center_z) > float(threshold_m)


def extract_scene(scene_id: str, layout: int, style: int, seed: int,
                  out_root: Path) -> dict:
    import mujoco
    import numpy as np

    render_tool = _load_render_tool()
    plan_tool = _load_plan_tool()
    env = render_tool._build_env(layout, style, seed, camera_specs=[],
                                 render_camera="robot0_agentview_center")
    model = env.sim.model._model
    data = env.sim.data._data
    mujoco.mj_forward(model, data)
    def instance_key(body_name: str) -> str:
        # RoboCasa attaches fixture parts as separate world bodies welded by
        # equality constraints; parts of one physical fixture share the prefix
        # before the first "_group" token (e.g. "stack_3_main" or
        # "stack_1_left").  A group name that merges distinct cabinets
        # ("stack_1" = stack_1_main + stack_1_left) is split here.
        head = body_name.split("_group", 1)[0]
        return head or body_name

    groups: dict[str, dict] = {}
    instances: dict[str, dict] = {}
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if not name:
            continue
        root_id = instance_key(name)
        root_name = root_id
        if (name.startswith("robot") or root_name.startswith("robot")
                or name.startswith(("mobilebase", "gripper", "manipulator",
                                    "mount", "_eef", "_target"))):
            continue
        # Skip invisible/robot group geoms if any carry group 5.
        if int(model.geom_group[geom_id]) == 5:
            continue
        group = plan_tool._group(name)
        # RoboCasa places 1 cm marker geoms at z=10 ("top", "top_visual");
        # they are not part of the fixture geometry.
        if is_marker_geom(float(data.geom_xpos[geom_id][2])):
            continue
        try:
            lo, hi = _geom_world_aabb(model, data, geom_id)
        except Exception:
            continue
        if not np.isfinite(lo).all() or not np.isfinite(hi).all():
            continue
        entry = groups.setdefault(group, {
            "group": group, "min": lo.tolist(), "max": hi.tolist(),
            "geoms": 0, "bodies": set(),
        })
        entry["min"] = np.minimum(entry["min"], lo).tolist()
        entry["max"] = np.maximum(entry["max"], hi).tolist()
        entry["geoms"] += 1
        entry["bodies"].add(name)
        instance = instances.setdefault(root_id, {
            "instance_id": root_name, "root_body": root_name,
            "group": group, "min": lo.tolist(), "max": hi.tolist(),
            "geoms": 0, "bodies": set(),
        })
        instance["min"] = np.minimum(instance["min"], lo).tolist()
        instance["max"] = np.maximum(instance["max"], hi).tolist()
        instance["geoms"] += 1
        instance["bodies"].add(name)
    payload_groups = {}
    for group, entry in sorted(groups.items()):
        lo = np.asarray(entry["min"], dtype=float)
        hi = np.asarray(entry["max"], dtype=float)
        size = hi - lo
        payload_groups[group] = {
            "min": lo.tolist(), "max": hi.tolist(),
            "size": size.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "extent_m": float(size.max()),
            "geoms": int(entry["geoms"]),
            "bodies": sorted(entry["bodies"]),
        }
    payload_instances = []
    for root_id, entry in sorted(instances.items()):
        lo = np.asarray(entry["min"], dtype=float)
        hi = np.asarray(entry["max"], dtype=float)
        size = hi - lo
        payload_instances.append({
            "instance_id": entry["instance_id"],
            "root_body": entry["root_body"],
            "group": entry["group"],
            "min": lo.tolist(), "max": hi.tolist(),
            "size": size.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "extent_m": float(size.max()),
            "geoms": int(entry["geoms"]),
            "bodies": sorted(entry["bodies"]),
        })
    truth_dir = out_root / "_gt" / scene_id
    truth_dir.mkdir(parents=True, exist_ok=True)
    payload = {"scene_id": scene_id, "layout": layout, "style": style,
               "seed": seed, "groups": payload_groups,
               "instances": payload_instances}
    (truth_dir / "fixture_boxes.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    try:
        try:
            mujoco.mj_saveLastXML(str(truth_dir / "scene.xml"), model, data)
        except TypeError:
            mujoco.mj_saveLastXML(str(truth_dir / "scene.xml"), model)
    except Exception as exc:
        print(f"[gt-boxes] scene.xml save failed: {exc}", flush=True)
    print(f"[gt-boxes] {scene_id}: {len(payload_groups)} groups", flush=True)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--only", default=None)
    parser.add_argument("--pairs", default=None,
                        help="optional layout:style,... override for new scenes "
                             "(Phase 8)")
    parser.add_argument("--out-root", default=None,
                        help="optional output root override (default: --scenes)")
    args = parser.parse_args(argv)
    out_root = Path(args.out_root) if args.out_root else Path(args.scenes)
    pairs = SCENES
    if args.pairs:
        pairs = []
        for item in args.pairs.split(","):
            layout, style = (int(value) for value in item.split(":", 1))
            pairs.append((f"robocasa_layout{layout:02d}_style{style:02d}",
                          layout, style))
    for scene_id, layout, style in pairs:
        if args.only and args.only not in scene_id:
            continue
        extract_scene(scene_id, layout, style, args.seed, out_root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
