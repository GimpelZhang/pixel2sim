"""`p2s parity`: tensor-side mesh vs Blender-exported OBJ (P2 step 4, B3)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from p2s.eval_benchmark.p2.cameras import (
    cameras_for_bbox,
    iou,
    load_cameras,
    silhouette,
)


def _load_obj(path: Path) -> tuple[np.ndarray, np.ndarray]:
    import trimesh

    mesh = trimesh.load(path, force="mesh", process=False)
    return np.asarray(mesh.vertices, dtype=float), np.asarray(mesh.faces, dtype=np.int64)


def run_parity(run_dir: str | Path, cameras_path: str | Path | None = None,
               resolution: int = 256) -> dict[str, Any]:
    run_dir = Path(run_dir)
    spec = json.loads((run_dir / "spec.json").read_text(encoding="utf-8"))
    twin_dir = run_dir / "meshes" / "twin"
    visual_dir = run_dir / "meshes" / "visual"
    if not twin_dir.is_dir():
        raise FileNotFoundError(f"missing tensor meshes: {twin_dir}")

    links = [link["name"] for link in spec.get("links", [])]
    twin: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    visual: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    bbox_diff_mm = 0.0
    for name in links:
        data = np.load(twin_dir / f"{name}.npz")
        twin[name] = (np.asarray(data["verts"], dtype=float),
                      np.asarray(data["faces"], dtype=np.int64))
        obj_path = visual_dir / f"{name}.obj"
        if not obj_path.exists():
            raise FileNotFoundError(f"missing Blender mesh: {obj_path}")
        visual[name] = _load_obj(obj_path)
        lo_t, hi_t = twin[name][0].min(axis=0), twin[name][0].max(axis=0)
        lo_b, hi_b = visual[name][0].min(axis=0), visual[name][0].max(axis=0)
        bbox_diff_mm = max(bbox_diff_mm,
                           1000.0 * float(np.max(np.abs(np.concatenate([lo_t - lo_b, hi_t - hi_b])))))

    if cameras_path is not None:
        cameras = load_cameras(cameras_path)
    else:
        all_twin = np.concatenate([v for v, _ in twin.values()], axis=0)
        cameras = cameras_for_bbox(all_twin.min(axis=0), all_twin.max(axis=0),
                                   resolution=resolution)
    res = int(cameras.get("resolution", [resolution, resolution])[0])

    per_view: dict[str, float] = {}
    for view in cameras["views"]:
        mask_t = np.zeros((res, res), dtype=bool)
        mask_b = np.zeros((res, res), dtype=bool)
        for name in links:
            mask_t |= silhouette(twin[name][0], twin[name][1], view, res)
            mask_b |= silhouette(visual[name][0], visual[name][1], view, res)
        per_view[str(view.get("name", len(per_view)))] = iou(mask_t, mask_b)

    mean_iou = float(np.mean(list(per_view.values()))) if per_view else 0.0
    ok = bbox_diff_mm <= 5.0 and mean_iou >= 0.97
    return {"asset_id": spec.get("asset_id", run_dir.name),
            "bbox_diff_mm": round(bbox_diff_mm, 6),
            "mean_iou": round(mean_iou, 6),
            "iou_per_view": {k: round(v, 6) for k, v in per_view.items()},
            "passed": ok}
