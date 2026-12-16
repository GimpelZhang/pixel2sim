"""Phase 5 P5: scene input package verification and frame-check report.

A scene input package under ``scenes_p3/<scene_id>/`` must contain the
observation views (``rgb/<view>.png``), the camera matrices (``cameras.json``),
the reconstruction plan (``plan.json``), free-object declarations
(``free_objects.json``) and - since Phase 5 - the observed depth maps
(``depth/<view>.npy``) with their provenance (``depth_meta.json``).

``check_frame`` renders the reconstructed scene through the observation
cameras and compares its depth with the observed MoGe depth (paper A.2.3):
the view residual is the median absolute depth difference over pixels where
both see a surface within 4 m, reported overall and per object.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
BACKGROUND_DEPTH_M = 4.0


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_scene_input(scene_dir: str | Path) -> dict[str, Any]:
    """Check a scene input package, including the observed-depth extension."""
    scene_dir = Path(scene_dir)
    errors: list[str] = []
    warnings: list[str] = []
    summary: dict[str, Any] = {"scene_dir": str(scene_dir), "ok": False}

    cameras_path = scene_dir / "cameras.json"
    cameras: dict[str, Any] = {}
    if not cameras_path.exists():
        errors.append("missing cameras.json")
    else:
        try:
            cameras = _read_json(cameras_path)
        except (OSError, ValueError) as exc:
            errors.append(f"invalid cameras.json: {exc}")
    views = [str(view.get("name")) for view in cameras.get("views") or []
             if view.get("name") is not None]
    if cameras and not views:
        errors.append("cameras.json has no named views")
    resolution = cameras.get("resolution") or [512, 512]

    # RGB images for every view.
    rgb_missing = [name for name in views
                   if not (scene_dir / "rgb" / f"{name}.png").exists()]
    if rgb_missing:
        errors.append(f"missing rgb views: {rgb_missing[:8]}")
    summary["rgb_views"] = len(views) - len(rgb_missing)

    # Depth maps and provenance (Phase 5 extension).
    depth_dir = scene_dir / "depth"
    depth_missing = [name for name in views
                     if not (depth_dir / f"{name}.npy").exists()]
    if depth_missing:
        errors.append(f"missing depth views: {depth_missing[:8]}")
    meta_path = scene_dir / "depth_meta.json"
    meta: dict[str, Any] = {}
    if not meta_path.exists():
        errors.append("missing depth_meta.json")
    else:
        try:
            meta = _read_json(meta_path)
        except (OSError, ValueError) as exc:
            errors.append(f"invalid depth_meta.json: {exc}")
    if meta:
        meta_views = [str(name) for name in meta.get("views") or []]
        if not meta_views:
            errors.append("depth_meta.json has no views list")
        elif set(views) - set(meta_views):
            errors.append(f"depth_meta.json missing views: "
                          f"{sorted(set(views) - set(meta_views))[:8]}")
        if not meta.get("source"):
            warnings.append("depth_meta.json lacks source provenance")
    summary["depth_views"] = len(views) - len(depth_missing)
    summary["depth_source"] = meta.get("source") if meta else None

    # Scene metadata and plan.
    for name in ("plan.json", "free_objects.json", "scene_meta.json"):
        path = scene_dir / name
        if not path.exists():
            warnings.append(f"missing {name}")
            continue
        try:
            data = _read_json(path)
        except (OSError, ValueError) as exc:
            errors.append(f"invalid {name}: {exc}")
            continue
        if name == "plan.json" and not data.get("objects"):
            errors.append("plan.json has no objects")

    # Spot-check depth shape/dtype/finiteness for every view.
    bad_depth: list[str] = []
    if depth_dir.is_dir():
        import numpy as np

        for name in views:
            path = depth_dir / f"{name}.npy"
            if not path.exists():
                continue
            try:
                array = np.load(path, mmap_mode="r")
            except (OSError, ValueError) as exc:
                bad_depth.append(f"{name}: {exc}")
                continue
            if tuple(array.shape[:2]) != (int(resolution[1]), int(resolution[0])):
                bad_depth.append(
                    f"{name}: shape {tuple(array.shape[:2])} != "
                    f"{(int(resolution[1]), int(resolution[0]))}")
                continue
            if not np.isfinite(array[:]).all():
                bad_depth.append(f"{name}: non-finite values")
    if bad_depth:
        errors.append(f"bad depth arrays: {bad_depth[:5]}")

    summary["errors"] = errors
    summary["warnings"] = warnings
    summary["ok"] = not errors
    return summary


def _object_masks(render: dict[str, Any], model: Any) -> dict[str, dict[str, Any]]:
    from p2s.scene_loop.render import object_pixel_maps

    out: dict[str, dict[str, Any]] = {}
    for view, segmentation in (render.get("segmentation") or {}).items():
        out[str(view)] = object_pixel_maps(model, segmentation)["objects"]
    return out


def check_frame(scene_input: str | Path, run_dir: str | Path,
                *, out_path: str | Path | None = None,
                max_depth_m: float = BACKGROUND_DEPTH_M) -> dict[str, Any]:
    """Render one reconstructed scene and report depth residuals per view.

    Output: ``residual_m`` (overall, per view), ``per_object_m``
    (``object_id -> view -> residual``), ``median_residual_m`` and
    ``views_checked``.  Also writes the report JSON next to the run.
    """
    import numpy as np

    from p2s.scene_loop.monitor import load_observed_depth, view_residuals
    from p2s.scene_loop.render import (object_pixel_maps, per_object_residual,
                                      render_scene)

    scene_input = Path(scene_input)
    run_dir = Path(run_dir)
    cameras_path = scene_input / "cameras.json"
    cameras = _read_json(cameras_path)
    views = [str(view["name"]) for view in cameras.get("views") or []]
    observed = load_observed_depth(scene_input / "depth", {name: None for name in views})
    rendered = render_scene(run_dir, cameras_path, views=views,
                            modes=("depth", "segmentation"))
    rendered_depth = rendered.get("depth") or {}
    # Restrict the comparison to surfaces within max_depth_m in both renders.
    bounded: dict[str, Any] = {}
    for name, depth in observed.items():
        clean = np.asarray(depth, dtype=np.float32).copy()
        clean[~np.isfinite(clean)] = 0.0
        clean[(clean <= 0) | (clean >= max_depth_m)] = 0.0
        bounded[name] = clean
    view_values = view_residuals(rendered_depth, bounded)

    import mujoco

    model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
    masks = _object_masks(rendered, model)
    per_object = per_object_residual(rendered_depth, bounded, masks)
    # Keep only objects with a finite residual and sort deterministically.
    per_object = {oid: {view: value for view, value in sorted(values.items())}
                  for oid, values in sorted(per_object.items()) if values}
    finite = [float(value) for value in view_values.values()]
    report: dict[str, Any] = {
        "schema_version": 1,
        "scene_id": scene_input.name,
        "run_dir": str(run_dir),
        "scene_input": str(scene_input),
        "max_depth_m": max_depth_m,
        "views_requested": views,
        "views_checked": sorted(view_values),
        "residual_m": {name: round(float(value), 6)
                       for name, value in sorted(view_values.items())},
        "median_residual_m": round(float(np.median(finite)), 6) if finite else None,
        "per_object_m": {
            oid: {view: round(float(value), 6) for view, value in values.items()}
            for oid, values in per_object.items()
        },
        "objects_checked": len(per_object),
    }
    target = Path(out_path) if out_path else (
        run_dir / "scene" / "frame_check.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    report["path"] = str(target)
    return report
