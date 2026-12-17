#!/usr/bin/env python3
"""Phase 5 P9: prepare YCB-Video (BOP) scenes for the scene pipeline.

BOP stores per-frame object poses in the frame's own camera; there is no shared
world extrinsic.  For a keyframe sequence we take frame 0's camera as the world
frame and register every other frame through a common anchor object:

    T_world_from_cam_f = T_world_from_obj @ inv(T_cam_f_from_obj)
    T_world_to_cam_f   = inv(T_world_from_cam_f)

(OpenCV convention: x_cam = R x_obj + t).  The adapted input package holds
``rgb/`` + ``cameras.json`` (+ ``scene_meta.json``) in the pipeline format;
the ground truth (object list and world poses) is written OUTSIDE the input
directory under ``<out>/../<scene>_gt/truth.json`` for scoring only.

    python tools/phase5/ycbv_prepare.py list \
        --test-root /mnt/E/pixel2sim/datasets/ycbv/extracted/test \
        --out /mnt/E/pixel2sim/runs_p5/ycbv_candidates.json
    python tools/phase5/ycbv_prepare.py adapt --scene 000048 \
        --test-root /mnt/E/pixel2sim/datasets/ycbv/extracted/test \
        --out /mnt/E/pixel2sim/datasets/ycbv_adapted/000048
"""

from __future__ import annotations

import argparse
import collections
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np

YCB_NAMES = {
    1: "master_chef_can", 2: "cracker_box", 3: "sugar_box",
    4: "tomato_soup_can", 5: "mustard_bottle", 6: "tuna_fish_can",
    7: "pudding_box", 8: "gelatin_box", 9: "potted_meat_can",
    10: "banana", 11: "pitcher_base", 12: "bleach_cleanser",
    13: "bowl", 14: "mug", 15: "power_drill", 16: "wood_block",
    17: "scissors", 18: "large_marker", 19: "large_clamp",
    20: "extra_large_clamp", 21: "foam_brick",
}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _pose_matrix(item: dict[str, Any]) -> np.ndarray:
    R = np.asarray(item["cam_R_m2c"], dtype=float).reshape(3, 3)
    # BOP translations are in millimetres; the pipeline uses metres.
    t = np.asarray(item["cam_t_m2c"], dtype=float).reshape(3) * 0.001
    matrix = np.eye(4)
    matrix[:3, :3] = R
    matrix[:3, 3] = t
    return matrix


def _frames_by_scene(test_root: Path) -> list[dict[str, Any]]:
    rows = []
    for scene_dir in sorted(p for p in test_root.iterdir() if p.is_dir()):
        gt_path = scene_dir / "scene_gt.json"
        cam_path = scene_dir / "scene_camera.json"
        if not (gt_path.exists() and cam_path.exists()):
            continue
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        cam = json.loads(cam_path.read_text(encoding="utf-8"))
        frames = sorted(gt, key=int)
        objs = sorted({int(item["obj_id"]) for frame in frames
                       for item in gt[frame]})
        max_instances = max((len(gt[f]) for f in frames), default=0)
        depth_files = len(list((scene_dir / "depth").glob("*.png")))
        poses_complete = all(
            all(k in item for k in ("cam_R_m2c", "cam_t_m2c"))
            for f in frames for item in gt[f])
        rows.append({
            "scene": scene_dir.name, "frames": len(frames),
            "frame_ids": frames[:3] + ["..."] + frames[-2:],
            "depth_files": depth_files,
            "depth_scale_frames": sum(1 for f in frames
                                      if cam.get(f, {}).get("depth_scale") is not None),
            "poses_complete": bool(poses_complete),
            "max_instances": int(max_instances),
            "object_ids": objs,
            "objects": [YCB_NAMES.get(i, str(i)) for i in objs],
        })
    return rows


def adapt_scene(scene: str, test_root: Path, out_dir: Path,
                frames: int = 12, num_views: int | None = None) -> dict[str, Any]:
    scene_dir = test_root / scene
    gt = json.loads((scene_dir / "scene_gt.json").read_text(encoding="utf-8"))
    cameras_bop = json.loads((scene_dir / "scene_camera.json").read_text(encoding="utf-8"))
    frame_ids = sorted(gt, key=int)
    count = min(int(num_views or frames), len(frame_ids))
    indices = np.linspace(0, len(frame_ids) - 1, count).round().astype(int)
    chosen = [frame_ids[i] for i in indices]
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "rgb").mkdir(parents=True)
    truth_dir = out_dir.parent / f"{scene}_gt"
    truth_dir.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    first = chosen[0]
    first_poses = {int(item["obj_id"]): _pose_matrix(item) for item in gt[first]}
    views = []
    truth_frames = []
    for view_index, frame in enumerate(chosen):
        entries = {int(item["obj_id"]): _pose_matrix(item) for item in gt[frame]}
        common = [obj_id for obj_id in sorted(set(first_poses) & set(entries))]
        if not common:
            raise ValueError(f"frame {frame} shares no object with frame {first}")
        # Register camera via the first common object and verify others agree.
        anchor = common[0]
        world_from_cam = first_poses[anchor] @ np.linalg.inv(entries[anchor])
        errors = []
        for obj_id in common[1:]:
            candidate = first_poses[obj_id] @ np.linalg.inv(entries[obj_id])
            errors.append(float(np.linalg.norm(candidate[:3, 3] - world_from_cam[:3, 3])))
        world_to_cam = np.linalg.inv(world_from_cam)
        camera = cameras_bop[frame]
        cam_k = np.asarray(camera["cam_K"], dtype=float).reshape(3, 3)
        k = cam_k.tolist()
        image_path = scene_dir / "rgb" / f"{int(frame):06d}.png"
        with Image.open(image_path) as image:
            image = image.convert("RGB")
            width, height = image.size
            name = f"view{view_index:02d}"
            image.save(out_dir / "rgb" / f"{name}.png")
        views.append({
            "name": name, "K": k,
            "T_world_to_cam": world_to_cam.tolist(),
            "image_size": [width, height],
            "source_frame": int(frame),
        })
        truth_frames.append({
            "view": name, "frame": int(frame),
            "objects": [
                {"obj_id": obj_id,
                 "name": YCB_NAMES.get(obj_id, str(obj_id)),
                 "pose_world": (world_from_cam @ entries[obj_id]).tolist()}
                for obj_id in sorted(entries)
            ],
            "registration_consistency_m": max(errors) if errors else 0.0,
        })
    cameras = {"resolution": [width, height], "views": views}
    _write_json(out_dir / "cameras.json", cameras)
    meta = {"scene_id": scene, "source": "YCB-Video BOP (ycbv_test_bop19)",
            "dataset": "YCB-Video", "views": len(views),
            "resolution": [width, height], "world_frame": f"camera of frame {first}",
            "sensor_depth": False, "frame_source": "keyframe subset"}
    _write_json(out_dir / "scene_meta.json", meta)
    truth = {
        "schema_version": 1, "scene_id": scene,
        "source": "YCB-Video BOP ycbv_test_bop19",
        "world_frame": f"camera of frame {first}",
        "objects": [{"obj_id": obj_id, "name": YCB_NAMES.get(obj_id, str(obj_id))}
                    for obj_id in sorted(first_poses)],
        "views": truth_frames,
        "max_registration_consistency_m": max(
            (frame["registration_consistency_m"] for frame in truth_frames),
            default=0.0),
    }
    _write_json(truth_dir / "truth.json", truth)
    # Phase 7 P2: independent metric sensor-depth channel (MoGe depth/ untouched).
    from p2s.perception.sensor_depth import write_ycb_sensor_depth

    sensor_meta = write_ycb_sensor_depth(scene, test_root, out_dir)
    return {"scene": scene, "views": len(views),
            "frames": [int(frame) for frame in chosen],
            "objects": truth["objects"],
            "max_registration_consistency_m": truth["max_registration_consistency_m"],
            "input_dir": str(out_dir), "truth_dir": str(truth_dir),
            "sensor_depth": {
                "written": bool(sensor_meta.get("views")),
                "views": len(sensor_meta.get("views") or []),
                "consistency_ok": bool(
                    (sensor_meta.get("consistency") or {}).get("ok")),
            }}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    list_parser = sub.add_parser("list")
    list_parser.add_argument("--test-root", required=True)
    list_parser.add_argument("--out", required=True)
    adapt = sub.add_parser("adapt")
    adapt.add_argument("--scene", required=True)
    adapt.add_argument("--test-root", required=True)
    adapt.add_argument("--out", required=True)
    adapt.add_argument("--frames", type=int, default=12)
    args = parser.parse_args(argv)
    if args.command == "list":
        rows = _frames_by_scene(Path(args.test_root))
        _write_json(Path(args.out), {"candidates": rows})
        print(json.dumps({"scenes": len(rows)}, indent=2))
        return 0
    result = adapt_scene(args.scene, Path(args.test_root), Path(args.out),
                         frames=args.frames)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
