#!/usr/bin/env python3
"""Phase 6 P3: prepare HomebrewedDB (BOP) validation scenes.

Unlike YCB-Video the HomebrewedDB BOP split provides GT poses only for
validation images.  This tool lists validation scenes, selects 5 real tabletop
sequences with 3-6 objects and complete poses, and adapts them with the same
world-frame registration as ``tools/phase5/ycbv_prepare.py``:

    T_world_from_cam_f = T_world_from_obj @ inv(T_cam_f_from_obj)
    T_world_to_cam_f   = inv(T_world_from_cam_f)

Input package (rx) contains ``rgb/`` + ``cameras.json`` + ``scene_meta.json``;
truth goes outside to ``<out>/../<scene>_gt/truth.json``.

    tools/run.sh python tools/phase6/homebrewed_prepare.py list \
        --val-root /mnt/E/pixel2sim/datasets/homebrewed/extracted/hb/val \
        --out /mnt/E/pixel2sim/runs_p6/p3/homebrewed_candidates.json
    tools/run.sh python tools/phase6/homebrewed_prepare.py adapt \
        --scene 000001 --val-root ... --out /mnt/E/pixel2sim/datasets/homebrewed_adapted/000001
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_NAMES: dict[int, str] = {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _pose_matrix(item: dict[str, Any]) -> np.ndarray:
    rotation = np.asarray(item["cam_R_m2c"], dtype=float).reshape(3, 3)
    translation = np.asarray(item["cam_t_m2c"], dtype=float).reshape(3) * 0.001
    matrix = np.eye(4)
    matrix[:3, :3] = rotation
    matrix[:3, 3] = translation
    return matrix


def _scene_dirs(val_root: Path) -> list[Path]:
    found: list[Path] = []
    if (val_root / "scene_gt.json").exists():
        found.append(val_root)
    for directory in sorted(p for p in val_root.rglob("*") if p.is_dir()):
        if (directory / "scene_gt.json").exists() and (
                directory / "scene_camera.json").exists():
            found.append(directory)
    # De-duplicate by resolved path.
    seen = set()
    unique = []
    for item in found:
        key = str(item.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def list_scenes(val_root: Path) -> list[dict[str, Any]]:
    rows = []
    for scene_dir in _scene_dirs(val_root):
        gt = json.loads((scene_dir / "scene_gt.json").read_text(encoding="utf-8"))
        cam = json.loads((scene_dir / "scene_camera.json").read_text(encoding="utf-8"))
        frames = sorted(gt, key=int)
        counts = [len(gt[frame]) for frame in frames]
        objects = sorted({int(item["obj_id"]) for frame in frames for item in gt[frame]})
        min_count = min(counts) if counts else 0
        max_count = max(counts) if counts else 0
        poses_complete = all(
            all(k in item for k in ("cam_R_m2c", "cam_t_m2c"))
            for frame in frames for item in gt[frame])
        rgb_files = len(list((scene_dir / "rgb").glob("*.png")))
        depth_files = len(list((scene_dir / "depth").glob("*.png")))
        rows.append({
            "scene": scene_dir.name,
            "path": str(scene_dir),
            "frames": len(frames),
            "rgb_files": rgb_files,
            "depth_files": depth_files,
            "min_instances_per_frame": int(min_count),
            "max_instances_per_frame": int(max_count),
            "unique_objects": len(objects),
            "objects": objects,
            "poses_complete": bool(poses_complete),
            "poses_complete_all_frames": bool(poses_complete),
            "frames_with_3_6_objects": int(sum(1 for c in counts if 3 <= c <= 6)),
        })
    return rows


def adapt_scene(scene: str, val_root: Path, out_dir: Path,
                frames: int = 12, names: dict[int, str] | None = None
                ) -> dict[str, Any]:
    scene_dirs = {p.name: p for p in _scene_dirs(val_root)}
    if scene not in scene_dirs:
        raise FileNotFoundError(f"scene {scene} not found under {val_root}")
    scene_dir = scene_dirs[scene]
    gt = json.loads((scene_dir / "scene_gt.json").read_text(encoding="utf-8"))
    cameras_bop = json.loads((scene_dir / "scene_camera.json").read_text(encoding="utf-8"))
    frame_ids = sorted(gt, key=int)
    count = min(int(frames), len(frame_ids))
    indices = np.linspace(0, len(frame_ids) - 1, count).round().astype(int)
    chosen = [frame_ids[i] for i in indices]
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "rgb").mkdir(parents=True)
    truth_dir = out_dir.parent / f"{scene}_gt"
    truth_dir.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    names = names or DEFAULT_NAMES

    def name_of(obj_id: int) -> str:
        return names.get(int(obj_id), f"hb_obj_{int(obj_id)}")

    first = chosen[0]
    first_poses = {int(item["obj_id"]): _pose_matrix(item) for item in gt[first]}
    views = []
    truth_frames = []
    width = height = 0
    for view_index, frame in enumerate(chosen):
        entries = {int(item["obj_id"]): _pose_matrix(item) for item in gt[frame]}
        common = [obj_id for obj_id in sorted(set(first_poses) & set(entries))]
        if not common:
            raise ValueError(f"frame {frame} shares no object with frame {first}")
        anchor = common[0]
        world_from_cam = first_poses[anchor] @ np.linalg.inv(entries[anchor])
        errors = []
        for obj_id in common[1:]:
            candidate = first_poses[obj_id] @ np.linalg.inv(entries[obj_id])
            errors.append(float(np.linalg.norm(candidate[:3, 3]
                                               - world_from_cam[:3, 3])))
        world_to_cam = np.linalg.inv(world_from_cam)
        camera = cameras_bop[frame]
        k = np.asarray(camera["cam_K"], dtype=float).reshape(3, 3).tolist()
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
                {"obj_id": obj_id, "name": name_of(obj_id),
                 "pose_world": (world_from_cam @ entries[obj_id]).tolist()}
                for obj_id in sorted(entries)
            ],
            "registration_consistency_m": max(errors) if errors else 0.0,
        })
    cameras = {"resolution": [width, height], "views": views}
    _write_json(out_dir / "cameras.json", cameras)
    meta = {"scene_id": scene, "source": "HomebrewedDB BOP validation",
            "dataset": "HomebrewedDB", "views": len(views),
            "resolution": [width, height],
            "world_frame": f"camera of frame {first}",
            "sensor_depth": False,
            "frame_source": "validation subset"}
    _write_json(out_dir / "scene_meta.json", meta)
    truth = {
        "schema_version": 1, "scene_id": scene,
        "source": "HomebrewedDB BOP validation",
        "world_frame": f"camera of frame {first}",
        "objects": [{"obj_id": obj_id, "name": name_of(obj_id)}
                    for obj_id in sorted(first_poses)],
        "views": truth_frames,
        "max_registration_consistency_m": max(
            (frame["registration_consistency_m"] for frame in truth_frames),
            default=0.0),
    }
    _write_json(truth_dir / "truth.json", truth)
    # Phase 7 P2: independent metric sensor-depth channel (MoGe depth/ untouched).
    from p2s.perception.sensor_depth import write_homebrewed_sensor_depth

    dataset_root = None
    for candidate in [Path(val_root), *Path(val_root).parents]:
        if (candidate / "hb_val_primesense.zip").exists() or \
                candidate.name == "homebrewed":
            dataset_root = candidate
            break
    sensor_meta = {}
    if dataset_root is not None:
        sensor_meta = write_homebrewed_sensor_depth(scene, dataset_root,
                                                    out_dir)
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
    list_parser.add_argument("--val-root", required=True)
    list_parser.add_argument("--out", required=True)
    adapt = sub.add_parser("adapt")
    adapt.add_argument("--scene", required=True)
    adapt.add_argument("--val-root", required=True)
    adapt.add_argument("--out", required=True)
    adapt.add_argument("--frames", type=int, default=12)
    adapt.add_argument("--names", default=None)
    args = parser.parse_args(argv)
    if args.command == "list":
        rows = list_scenes(Path(args.val_root))
        _write_json(Path(args.out), {"val_root": args.val_root,
                                     "candidates": rows})
        print(json.dumps({"scenes": len(rows),
                          "qualifying_3_6": [r["scene"] for r in rows
                                             if 3 <= r["min_instances_per_frame"]
                                             and r["max_instances_per_frame"] <= 6]},
                         indent=2))
        return 0
    names = {}
    if args.names:
        raw = json.loads(Path(args.names).read_text(encoding="utf-8"))
        names = {int(k): str(v) for k, v in raw.items()}
    result = adapt_scene(args.scene, Path(args.val_root), Path(args.out),
                         frames=args.frames, names=names)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
