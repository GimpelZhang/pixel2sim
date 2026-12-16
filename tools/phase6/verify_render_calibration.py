#!/usr/bin/env python3
"""Phase 6 P1: scene-camera calibration self-check (mandatory after re-render).

Checks
  1. look_at -> MuJoCo quaternion -> local-to-world matrix -> OpenCV camera
     matrix -> focal-length roundtrip (pure synthetic, every 30 deg azimuth).
  2. ``cameras.json``: every view's fx equals
     ``resolution / (2 * tan(fovy / 2))`` within 1e-6, the K principal point is
     the image centre, and the world-to-camera rotation is orthonormal with
     determinant +1.
  3. GT ray visibility on the five RoboCasa scenes: at least 70% of the GT
     fixture instances belonging to planned groups are hit by image rays in at
     least two views.
  4. YCB-Video adapted inputs (different code path, `ycbv_prepare.py`): K
     matches the BOP source ``scene_camera.json`` and the GT object origins
     project into their visible masks.

    python tools/phase6/verify_render_calibration.py \
        --out /mnt/E/pixel2sim/runs_p6/render_calibration.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]
YCB_SCENES = ["000050", "000055", "000049", "000057", "000051"]
VISIBILITY_MIN_FRACTION = 0.70
VISIBILITY_MIN_VIEWS = 2
VISIBILITY_MIN_RAYS = 3
YCB_DILATE_PX = 8


def _load_render_tool():
    path = ROOT / "tools" / "phase3_render_scenes.py"
    spec = importlib.util.spec_from_file_location("phase3_render_scenes", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _ray_box(origin: np.ndarray, dirs: np.ndarray, lo: np.ndarray,
             hi: np.ndarray) -> np.ndarray:
    """Ray parameters t (camera z-depth) where origin + t * dirs hits the AABB."""
    tmin = np.full(len(dirs), -np.inf)
    tmax = np.full(len(dirs), np.inf)
    miss = np.zeros(len(dirs), dtype=bool)
    for axis in range(3):
        da = dirs[:, axis]
        par = np.abs(da) < 1e-12
        miss |= par & ((origin[axis] < lo[axis]) | (origin[axis] > hi[axis]))
        safe = np.where(par, 1.0, da)
        t1 = (lo[axis] - origin[axis]) / safe
        t2 = (hi[axis] - origin[axis]) / safe
        tlo = np.where(par, -np.inf, np.minimum(t1, t2))
        thi = np.where(par, np.inf, np.maximum(t1, t2))
        tmin = np.maximum(tmin, tlo)
        tmax = np.minimum(tmax, thi)
    hit = (~miss) & (tmax >= np.maximum(tmin, 0.0)) & (tmax > 0.0)
    return np.where(hit, np.where(tmin > 0.0, tmin, tmax), np.nan)


def check_roundtrip() -> dict[str, Any]:
    tool = _load_render_tool()
    from scipy.spatial.transform import Rotation

    lookat = np.array([2.15, -2.5, 0.9])
    max_err = 0.0
    for az in range(0, 360, 30):
        pos, quat = tool._look_at_quat(az, 25.0, 1.8, lookat)
        w, x, y, z = (float(v) for v in quat)
        r = Rotation.from_quat([x, y, z, w]).as_matrix()
        # quat -> matrix roundtrip
        quat2 = Rotation.from_matrix(r).as_quat()
        r2 = Rotation.from_quat(quat2).as_matrix()
        max_err = max(max_err, float(np.abs(r - r2).max()))
        forward = r @ np.array([0.0, 0.0, -1.0])
        want = lookat - np.asarray(pos)
        want /= np.linalg.norm(want)
        max_err = max(max_err, float(np.abs(forward - want).max()))
        cam = tool._cv_camera_from_pose(pos, quat, tool.FOVY_DEG, 512)
        r_cv = np.asarray(cam["T_world_to_cam"])[:3, :3]
        expected = np.diag([1.0, -1.0, -1.0]) @ r.T
        max_err = max(max_err, float(np.abs(r_cv - expected).max()))
        k = np.asarray(cam["K"])
        expected_f = 512.0 / (2.0 * np.tan(np.radians(tool.FOVY_DEG) / 2.0))
        max_err = max(max_err, abs(float(k[0, 0]) - expected_f))
    return {"ok": bool(max_err <= 1e-6), "max_error": max_err}


def scene_visibility(scene_dir: Path, scene_id: str,
                     stride: int = 8) -> dict[str, Any]:
    cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    gt = json.loads((Path(DATA_ROOT) / "scenes_p3" / "_gt" / scene_id
                     / "fixture_boxes.json").read_text(encoding="utf-8"))
    plan = json.loads((scene_dir / "plan.json").read_text(encoding="utf-8"))
    planned_groups = {str(entry.get("object_id"))
                      for entry in plan.get("objects") or []
                      if not entry.get("free")}
    instances = [inst for inst in gt.get("instances") or []
                 if inst.get("group") in planned_groups]
    views_data = []
    for view in cameras.get("views") or []:
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        r_cv = t[:3, :3]
        origin = -r_cv.T @ t[:3, 3]
        height, width = (int(v) for v in (view.get("image_size")
                                          or cameras.get("resolution") or [512, 512]))
        ys, xs = np.mgrid[0:height:stride, 0:width:stride]
        rays_cam = np.stack([
            (xs + 0.5 - k[0, 2]) / k[0, 0],
            (ys + 0.5 - k[1, 2]) / k[1, 1],
            np.ones_like(xs, dtype=float)], axis=-1)
        dirs_world = rays_cam.reshape(-1, 3) @ r_cv  # r_cv.T @ ray
        views_data.append((origin, dirs_world))
    per_instance = {}
    for inst in instances:
        center = np.asarray(inst["center"], dtype=float)
        size = np.asarray(inst["size"], dtype=float)
        views_hit = 0
        rays_hit = 0
        for origin, dirs in views_data:
            hits = _ray_box(origin, dirs, center - size / 2.0,
                            center + size / 2.0)
            count = int(np.isfinite(hits).sum())
            if count >= VISIBILITY_MIN_RAYS:
                views_hit += 1
                rays_hit += count
        per_instance[inst["instance_id"]] = {"views": views_hit,
                                             "rays": rays_hit,
                                             "visible": views_hit >= VISIBILITY_MIN_VIEWS}
    total = len(per_instance)
    visible = sum(1 for item in per_instance.values() if item["visible"])
    fraction = (visible / total) if total else 0.0
    return {"planned_instances": total, "visible_in_2plus_views": visible,
            "fraction": fraction,
            "gate_ok": bool(total > 0 and fraction >= VISIBILITY_MIN_FRACTION),
            "instances": per_instance}


def check_scene(scene_dir: Path, scene_id: str) -> dict[str, Any]:
    cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
    resolution = cameras.get("resolution") or [512, 512]
    view_errors = []
    fx_ok = True
    pose_ok = True
    for view in cameras.get("views") or []:
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        fovy = view.get("fovy_deg")
        if fovy is None:
            fovy = 45.0
        img_size = view.get("image_size") or resolution
        expected_fx = float(img_size[1]) / (2.0 * np.tan(np.radians(float(fovy)) / 2.0))
        error = abs(float(k[0, 0]) - expected_fx)
        fx_view_ok = error <= 1e-6
        fx_ok = fx_ok and fx_view_ok
        r = t[:3, :3]
        ortho = float(np.abs(r @ r.T - np.eye(3)).max())
        det = float(np.linalg.det(r))
        centre_ok = (abs(float(k[0, 2]) - float(img_size[0]) / 2.0) <= 1e-6
                     and abs(float(k[1, 2]) - float(img_size[1]) / 2.0) <= 1e-6)
        pose_view_ok = bool(ortho <= 1e-6 and abs(det - 1.0) <= 1e-6 and centre_ok)
        pose_ok = pose_ok and pose_view_ok
        if not (fx_view_ok and pose_view_ok):
            view_errors.append({
                "view": view.get("name"), "fx": float(k[0, 0]),
                "expected_fx": expected_fx, "fx_abs_error": error,
                "fovy_deg": float(fovy), "fovy_missing": "fovy_deg" not in view,
                "r_ortho_error": ortho, "det": det, "centre_ok": centre_ok})
    visibility = scene_visibility(scene_dir, scene_id)
    return {
        "scene_id": scene_id,
        "fx_matches_fovy": bool(fx_ok),
        "pose_matrices_valid": bool(pose_ok),
        "visibility": visibility,
        "errors": view_errors[:8],
        "ok": bool(fx_ok and pose_ok and visibility["gate_ok"]),
    }


def check_ycb(adapted_root: Path, test_root: Path,
              scenes: list[str] | None = None) -> dict[str, Any]:
    from PIL import Image
    from scipy import ndimage

    results = []
    for scene in scenes or YCB_SCENES:
        scene_dir = adapted_root / scene
        if not (scene_dir / "cameras.json").exists():
            results.append({"scene_id": scene, "ok": False,
                            "error": f"missing {scene_dir / 'cameras.json'}"})
            continue
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
        truth_path = adapted_root / f"{scene}_gt" / "truth.json"
        truth = (json.loads(truth_path.read_text(encoding="utf-8"))
                 if truth_path.exists() else {})
        source_gt = json.loads((test_root / scene / "scene_gt.json")
                               .read_text(encoding="utf-8"))
        source_cam = json.loads((test_root / scene / "scene_camera.json")
                                .read_text(encoding="utf-8"))
        views = {view["name"]: view for view in cameras.get("views") or []}
        k_ok = True
        pose_ok = True
        max_k_error = 0.0
        max_ortho = 0.0
        max_det_error = 0.0
        for view in cameras.get("views") or []:
            frame = str(view.get("source_frame"))
            k = np.asarray(view["K"], dtype=float)
            if frame in source_cam:
                source_k = np.asarray(source_cam[frame]["cam_K"], dtype=float).reshape(3, 3)
                err = float(np.abs(k - source_k).max())
                max_k_error = max(max_k_error, err)
                k_ok = k_ok and err <= 1e-6
            else:
                source_k = None
            r = np.asarray(view["T_world_to_cam"], dtype=float)[:3, :3]
            ortho = float(np.abs(r @ r.T - np.eye(3)).max())
            det = float(np.linalg.det(r))
            max_ortho = max(max_ortho, ortho)
            max_det_error = max(max_det_error, abs(det - 1.0))
            # BOP source rotations carry ~1e-6 orthonormality noise; keep the
            # check tight while accommodating the published calibration data.
            pose_ok = pose_ok and ortho <= 1e-5 and abs(det - 1.0) <= 1e-5
        # World frame is camera of the first source frame: view00 T is identity.
        first = np.asarray((cameras.get("views") or [{}])[0].get(
            "T_world_to_cam", np.eye(4)), dtype=float)
        identity_ok = bool(np.abs(first - np.eye(4)).max() <= 1e-6)
        pose_ok = pose_ok and identity_ok
        registration = float(truth.get("max_registration_consistency_m", 0.0)) \
            if truth else None
        # GT object origins projected through the adapted cameras must land in
        # the visible-mask region of the corresponding BOP frame.
        total = 0
        inside = 0
        for truth_view in truth.get("views") or []:
            frame = str(truth_view.get("frame"))
            view = views.get(truth_view.get("view"))
            if view is None:
                continue
            k = np.asarray(view["K"], dtype=float)
            t = np.asarray(view["T_world_to_cam"], dtype=float)
            items = source_gt.get(frame) or []
            id_to_index = {int(item["obj_id"]): index
                           for index, item in enumerate(items)}
            for obj in truth_view.get("objects") or []:
                index = id_to_index.get(int(obj["obj_id"]))
                if index is None:
                    continue
                mask_path = (test_root / scene / "mask_visib"
                             / f"{int(frame):06d}_{index:06d}.png")
                if not mask_path.exists():
                    continue
                mask_img = np.asarray(Image.open(mask_path).convert("L"))
                if mask_img.max() == 0:
                    continue
                mask = mask_img > 127
                mask_dilated = ndimage.binary_dilation(mask, iterations=YCB_DILATE_PX)
                pose = np.asarray(obj["pose_world"], dtype=float)
                point = pose[:3, 3]
                cam_pt = t[:3, :3] @ point + t[:3, 3]
                if cam_pt[2] <= 0:
                    continue
                u = k[0, 0] * cam_pt[0] / cam_pt[2] + k[0, 2]
                v = k[1, 1] * cam_pt[1] / cam_pt[2] + k[1, 2]
                height, width = mask.shape
                ui, vi = int(round(u)), int(round(v))
                total += 1
                if 0 <= ui < width and 0 <= vi < height and mask_dilated[vi, ui]:
                    inside += 1
        fraction = inside / total if total else 0.0
        registration_ok = registration is None or registration <= 1e-6
        ok = bool(k_ok and pose_ok and registration_ok
                  and fraction >= VISIBILITY_MIN_FRACTION)
        results.append({
            "scene_id": scene, "fx_matches_source_k": bool(k_ok),
            "max_k_abs_error": max_k_error, "pose_matrices_valid": bool(pose_ok),
            "max_ortho_error": max_ortho, "max_det_error": max_det_error,
            "first_view_identity": identity_ok,
            "registration_consistency_m": registration,
            "projected_centres_in_masks": inside, "object_view_pairs": total,
            "fraction": fraction, "ok": ok})
        if not ok:
            results[-1]["error"] = "one or more YCB calibration checks failed"
    return {"scenes": results,
            "ok": bool(results and all(item.get("ok") for item in results))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes-root", default=str(DATA_ROOT / "scenes_p3"))
    parser.add_argument("--ycb-adapted-root",
                        default=str(DATA_ROOT / "datasets" / "ycbv_adapted"))
    parser.add_argument("--ycb-test-root",
                        default=str(DATA_ROOT / "datasets" / "ycbv" / "extracted" / "test"))
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--skip-ycb", action="store_true")
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p6"
                                             / "render_calibration.json"))
    args = parser.parse_args(argv)
    scenes_root = Path(args.scenes_root)
    scene_results = []
    for scene_id in [item.strip() for item in args.scenes.split(",") if item.strip()]:
        scene_dir = scenes_root / scene_id
        if not (scene_dir / "cameras.json").exists():
            scene_results.append({"scene_id": scene_id, "ok": False,
                                  "error": f"missing {scene_dir / 'cameras.json'}"})
            continue
        result = check_scene(scene_dir, scene_id)
        scene_results.append(result)
        print(f"[calib] {scene_id}: fx_ok={result['fx_matches_fovy']} "
              f"pose_ok={result['pose_matrices_valid']} "
              f"visible={result['visibility']['visible_in_2plus_views']}/"
              f"{result['visibility']['planned_instances']} "
              f"ok={result['ok']}", flush=True)
    roundtrip = check_roundtrip()
    ycb = {} if args.skip_ycb else check_ycb(Path(args.ycb_adapted_root),
                                             Path(args.ycb_test_root))
    if ycb:
        for item in ycb.get("scenes") or []:
            print(f"[calib] ycb {item['scene_id']}: ok={item.get('ok')} "
                  f"fraction={item.get('fraction')}", flush=True)
    payload = {
        "schema_version": 1,
        "scenes_root": str(scenes_root),
        "roundtrip": roundtrip,
        "scenes": scene_results,
        "ycb": ycb,
        "ok": bool(roundtrip["ok"] and scene_results
                   and all(item.get("ok") for item in scene_results)
                   and (not ycb or ycb.get("ok"))),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "out": str(out)}, indent=2))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
