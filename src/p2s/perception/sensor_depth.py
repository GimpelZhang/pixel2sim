"""Phase 7 P2: independent sensor-depth channel for real-photo input packages.

The BOP datasets ship metric depth (YCB-Video ``depth/*.png`` with a per-frame
``depth_scale``; HomebrewedDB PrimeSense ``depth/*.png``).  The adapted input
packages carry a MoGe ``depth/`` column for the perception pipeline; this
module writes the metric sensor depth into a **separate** ``sensor_depth/``
channel plus ``sensor_depth_meta.json`` (``sensor_depth: true``,
``depth_scale``, ``unit: m``).  The MoGe ``depth/`` column is never touched.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any, Mapping

import numpy as np

BOP_DEPTH_UNIT_M = 0.001  # raw pixels are millimetres after depth_scale


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path


def _to_metres(raw: np.ndarray, depth_scale: float) -> np.ndarray:
    return (np.asarray(raw, dtype=np.float32)
            * float(depth_scale) * BOP_DEPTH_UNIT_M).astype(np.float32)


def _image_from_bytes(data: bytes) -> np.ndarray:
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(data)))


def _image_from_path(path: Path) -> np.ndarray | None:
    if not path.exists():
        return None
    from PIL import Image

    return np.asarray(Image.open(path))


def _project_view_point(point_world: np.ndarray, view: Mapping[str, Any]
                        ) -> tuple[float, float, float] | None:
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    k = np.asarray(view["K"], dtype=float)
    cam = t[:3, :3] @ np.asarray(point_world, dtype=float) + t[:3, 3]
    if cam[2] <= 0.05:
        return None
    u = float(k[0, 0] * cam[0] / cam[2] + k[0, 2])
    v = float(k[1, 1] * cam[1] / cam[2] + k[1, 2])
    return u, v, float(cam[2])


def _truth_alignment(scene_dir: Path, cameras: Mapping[str, Any],
                     sensor: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Check sensor depth vs camera projection of GT object origins."""
    truth_path = scene_dir.parent / f"{scene_dir.name}_gt" / "truth.json"
    if not truth_path.exists():
        return {"checked": 0, "consistent": 0, "fraction": None}
    try:
        truth = json.loads(truth_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"checked": 0, "consistent": 0, "fraction": None}
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    checked = 0
    consistent = 0
    errors = []
    for truth_view in truth.get("views") or []:
        view = views.get(str(truth_view.get("view")))
        name = str(truth_view.get("view"))
        depth = sensor.get(name)
        if view is None or depth is None:
            continue
        height, width = depth.shape
        for obj in truth_view.get("objects") or []:
            pose = np.asarray(obj.get("pose_world"), dtype=float)
            if pose.shape != (4, 4):
                continue
            projected = _project_view_point(pose[:3, 3], view)
            if projected is None:
                continue
            u, v, cam_z = projected
            ui, vi = int(round(u)), int(round(v))
            if not (1 <= ui < width - 1 and 1 <= vi < height - 1):
                continue
            patch = depth[vi - 1:vi + 2, ui - 1:ui + 2]
            finite = patch[np.isfinite(patch) & (patch > 0.05)]
            if len(finite) == 0:
                continue
            checked += 1
            measured = float(np.median(finite))
            error = abs(measured - cam_z)
            errors.append(error)
            # Centres sit inside the object, whose surface is in front of the
            # centre by up to its radius; accept a 35% / 0.25 m band.
            if error <= max(0.25, 0.35 * cam_z):
                consistent += 1
    return {
        "checked": checked,
        "consistent": consistent,
        "fraction": (consistent / checked) if checked else None,
        "median_abs_error_m": float(np.median(errors)) if errors else None,
    }


def _write_meta(adapted_dir: Path, cameras: Mapping[str, Any],
                sensor: Mapping[str, np.ndarray], *,
                source: str, dataset: str,
                depth_scales: Mapping[str, float],
                frames: Mapping[str, int]) -> dict[str, Any]:
    resolution = cameras.get("resolution") or [0, 0]
    moge_meta = {}
    moge_meta_path = adapted_dir / "depth_meta.json"
    if moge_meta_path.exists():
        try:
            moge_meta = json.loads(moge_meta_path.read_text(encoding="utf-8"))
        except ValueError:
            moge_meta = {}
    shapes_ok = True
    valid_fraction: dict[str, float] = {}
    depth_range: dict[str, list[float]] = {}
    alignment: dict[str, Any] = {}
    for view in cameras.get("views") or []:
        name = str(view["name"])
        array = sensor.get(name)
        if array is None:
            shapes_ok = False
            continue
        expected_shape = (int(resolution[1]), int(resolution[0]))
        if tuple(array.shape) != expected_shape:
            shapes_ok = False
        moge_path = adapted_dir / "depth" / f"{name}.npy"
        if moge_path.exists():
            moge_shape = tuple(np.load(moge_path).shape)
            if moge_shape != tuple(array.shape):
                shapes_ok = False
        valid = np.isfinite(array) & (array > 0.05) & (array < 5.0)
        valid_fraction[name] = float(valid.mean()) if array.size else 0.0
        if valid.any():
            depth_range[name] = [float(array[valid].min()),
                                 float(array[valid].max())]
    alignment = _truth_alignment(adapted_dir, cameras, sensor)
    meta = {
        "schema_version": 1,
        "scene_id": adapted_dir.name,
        "sensor_depth": True,
        "unit": "m",
        "source": source,
        "dataset": dataset,
        "depth_scale": (float(np.median(list(depth_scales.values())))
                        if depth_scales else None),
        "depth_scales": {str(k): float(v) for k, v in depth_scales.items()},
        "frames": {str(k): int(v) for k, v in frames.items()},
        "views": sorted(sensor),
        "resolution": [int(resolution[0]), int(resolution[1])],
        "valid_fraction": valid_fraction,
        "depth_range_m": depth_range,
        "moge_channel": "depth/ (unchanged)",
        "moge_meta_source": moge_meta.get("source"),
        "consistency": {
            "shape_matches_resolution_and_moge": bool(shapes_ok),
            "min_valid_fraction": (min(valid_fraction.values())
                                   if valid_fraction else 0.0),
            "truth_projection_alignment": alignment,
            "ok": bool(shapes_ok
                       and valid_fraction
                       and min(valid_fraction.values()) >= 0.10
                       and (alignment.get("fraction") is None
                            or alignment["fraction"] >= 0.50)),
        },
    }
    _write_json(adapted_dir / "sensor_depth_meta.json", meta)
    return meta


def write_ycb_sensor_depth(scene: str, test_root: str | Path,
                           adapted_dir: str | Path) -> dict[str, Any]:
    """Extract YCB-Video BOP depth for adapted views -> ``sensor_depth/``."""
    adapted_dir = Path(adapted_dir)
    scene_dir = Path(test_root) / scene
    cameras = json.loads((adapted_dir / "cameras.json").read_text(encoding="utf-8"))
    source_cam = json.loads((scene_dir / "scene_camera.json")
                            .read_text(encoding="utf-8"))
    out_dir = adapted_dir / "sensor_depth"
    out_dir.mkdir(parents=True, exist_ok=True)
    sensor: dict[str, np.ndarray] = {}
    depth_scales: dict[str, float] = {}
    frames: dict[str, int] = {}
    for view in cameras.get("views") or []:
        name = str(view["name"])
        frame = view.get("source_frame")
        if frame is None:
            continue
        frame_text = str(frame)
        depth_scale = float((source_cam.get(frame_text) or {}).get(
            "depth_scale", 0.1) or 0.1)
        path = scene_dir / "depth" / f"{int(frame):06d}.png"
        raw = _image_from_path(path)
        if raw is None:
            continue
        depth = _to_metres(raw, depth_scale)
        np.save(out_dir / f"{name}.npy", depth)
        sensor[name] = depth
        depth_scales[name] = depth_scale
        frames[name] = int(frame)
    meta = _write_meta(
        adapted_dir, cameras, sensor,
        source="YCB-Video BOP depth PNG (scene_camera depth_scale)",
        dataset="YCB-Video", depth_scales=depth_scales, frames=frames)
    return meta


def _homebrewed_reader(scene: str, dataset_root: Path):
    """Return a callable member -> bytes, preferring extracted files."""
    extracted = dataset_root / "extracted" / "val_primesense" / scene
    zip_path = dataset_root / "hb_val_primesense.zip"
    archive = zipfile.ZipFile(zip_path) if zip_path.exists() else None

    def read(relative: str) -> bytes | None:
        path = extracted / relative
        if path.exists():
            return path.read_bytes()
        if archive is not None:
            member = f"val_primesense/{scene}/{relative}"
            try:
                return archive.read(member)
            except KeyError:
                return None
        return None

    return read, archive


def write_homebrewed_sensor_depth(scene: str, dataset_root: str | Path,
                                  adapted_dir: str | Path) -> dict[str, Any]:
    """Extract HomebrewedDB PrimeSense depth for adapted views."""
    adapted_dir = Path(adapted_dir)
    dataset_root = Path(dataset_root)
    cameras = json.loads((adapted_dir / "cameras.json").read_text(encoding="utf-8"))
    read, archive = _homebrewed_reader(scene, dataset_root)
    try:
        cam_bytes = read("scene_camera.json")
        source_cam = (json.loads(cam_bytes.decode("utf-8"))
                      if cam_bytes else {})
        out_dir = adapted_dir / "sensor_depth"
        out_dir.mkdir(parents=True, exist_ok=True)
        sensor: dict[str, np.ndarray] = {}
        depth_scales: dict[str, float] = {}
        frames: dict[str, int] = {}
        for view in cameras.get("views") or []:
            name = str(view["name"])
            frame = view.get("source_frame")
            if frame is None:
                continue
            frame_text = str(frame)
            depth_scale = float((source_cam.get(frame_text) or {}).get(
                "depth_scale", 1.0) or 1.0)
            raw_bytes = read(f"depth/{int(frame):06d}.png")
            if raw_bytes is None:
                continue
            raw = _image_from_bytes(raw_bytes)
            depth = _to_metres(raw, depth_scale)
            np.save(out_dir / f"{name}.npy", depth)
            sensor[name] = depth
            depth_scales[name] = depth_scale
            frames[name] = int(frame)
        meta = _write_meta(
            adapted_dir, cameras, sensor,
            source="HomebrewedDB PrimeSense depth PNG (hb_val_primesense.zip)",
            dataset="HomebrewedDB", depth_scales=depth_scales, frames=frames)
        return meta
    finally:
        if archive is not None:
            archive.close()
