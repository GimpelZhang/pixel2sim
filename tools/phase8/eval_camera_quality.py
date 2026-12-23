#!/usr/bin/env python3
"""Phase 8 P2: evaluation-side camera quality (estimated vs rendered GT).

Implements the plan F3② quality report only — the GT cameras are NEVER fed
back into the runtime chain.  Metrics per view:

  * rotation error (degrees, geodesic) after similarity alignment of the
    estimated camera rig to the GT rig;
  * translation error (meters) after the same alignment;
  * reprojection error (pixels): GT depth pixels are back-projected to 3-D
    with the GT cameras, mapped into the estimated world frame via the
    inverse similarity, projected with the estimated camera and compared to
    the original pixel coordinates.

    tools/run.sh python tools/phase8/eval_camera_quality.py \
        --estimated <run>/estimated_cameras.json \
        --gt <scenes_p8/_gt/<scene>>/cameras.json \
        --gt-scene-xml <scenes_p8/_gt/<scene>>/scene.xml \
        --out <run>/camera_quality.json
"""

from __future__ import annotations

import argparse
import json
import math
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from p2s.scene_loop.render import render_scene


def _center_and_rotation(view: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    T = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    R_wc = T[:3, :3]
    t_wc = T[:3, 3]
    center = -R_wc.T @ t_wc
    return center, R_wc


def umeyama_similarity(src: np.ndarray, dst: np.ndarray) -> dict[str, Any]:
    """Least-squares similarity ``dst ≈ s * R @ src + t`` (Umeyama 1991)."""
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    n = src.shape[0]
    mu_src = src.mean(axis=0)
    mu_dst = dst.mean(axis=0)
    x = src - mu_src
    y = dst - mu_dst
    cov = (y.T @ x) / n
    u, singular, vt = np.linalg.svd(cov)
    d = np.eye(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        d[2, 2] = -1.0
    rotation = u @ d @ vt
    var_src = float(np.sum(x ** 2) / n)
    scale = float(np.trace(np.diag(singular) @ d) / var_src) if var_src > 1e-15 else 1.0
    translation = mu_dst - scale * rotation @ mu_src
    residual = scale * (src @ rotation.T) + translation - dst
    return {"rotation": rotation.tolist(), "scale": scale,
            "translation": translation.tolist(),
            "rms_m": float(np.sqrt(np.mean(np.sum(residual ** 2, axis=1))))}


def _rotation_error_deg(first: np.ndarray, second: np.ndarray) -> float:
    relative = first @ second.T
    value = max(-1.0, min(1.0, (float(np.trace(relative)) - 1.0) / 2.0))
    return math.degrees(math.acos(value))


def _render_gt_depth(gt_scene_xml: Path, gt_cameras_path: Path,
                     views: list[str]) -> dict[str, np.ndarray]:
    with tempfile.TemporaryDirectory(prefix="p2s_camq_") as tmp:
        work = Path(tmp)
        rendered = render_scene(work, gt_cameras_path, views=views,
                                modes=("depth",), source_xml=gt_scene_xml)
        return {name: np.asarray(depth, dtype=np.float32)
                for name, depth in rendered["depth"].items()}


def evaluate(estimated_path: Path, gt_path: Path, gt_scene_xml: Path | None,
             *, stride: int = 16) -> dict[str, Any]:
    estimated = json.loads(estimated_path.read_text(encoding="utf-8"))
    gt = json.loads(gt_path.read_text(encoding="utf-8"))
    est_views = {str(v["name"]): v for v in estimated.get("views") or []}
    gt_views = {str(v["name"]): v for v in gt.get("views") or []}
    common = [name for name in gt_views if name in est_views]
    if not common:
        raise ValueError("no common views between estimated and GT cameras")
    est_centers, est_rotations = [], []
    gt_centers, gt_rotations = [], []
    for name in common:
        c, r = _center_and_rotation(est_views[name])
        est_centers.append(c)
        est_rotations.append(r)
        c, r = _center_and_rotation(gt_views[name])
        gt_centers.append(c)
        gt_rotations.append(r)
    est_centers_arr = np.stack(est_centers)
    gt_centers_arr = np.stack(gt_centers)
    similarity = umeyama_similarity(est_centers_arr, gt_centers_arr)
    R_align = np.asarray(similarity["rotation"])
    s_align = float(similarity["scale"])
    t_align = np.asarray(similarity["translation"])

    per_view: dict[str, Any] = {}
    rotation_errors = []
    translation_errors = []
    for index, name in enumerate(common):
        aligned_center = s_align * (R_align @ est_centers_arr[index]) + t_align
        trans_err = float(np.linalg.norm(aligned_center - gt_centers_arr[index]))
        aligned_wc = est_rotations[index] @ R_align.T
        rot_err = _rotation_error_deg(aligned_wc, gt_rotations[index])
        rotation_errors.append(rot_err)
        translation_errors.append(trans_err)
        per_view[name] = {"rotation_error_deg": rot_err,
                          "translation_error_m": trans_err}

    reprojection_errors: list[float] = []
    if gt_scene_xml is not None and gt_scene_xml.exists():
        try:
            depths = _render_gt_depth(gt_scene_xml, gt_path, common)
            for name in common:
                depth = depths.get(name)
                if depth is None:
                    continue
                est_view = est_views[name]
                gt_view = gt_views[name]
                K_est = np.asarray(est_view["K"], dtype=np.float64)
                T_est = np.asarray(est_view["T_world_to_cam"], dtype=np.float64)
                K_gt = np.asarray(gt_view["K"], dtype=np.float64)
                T_gt = np.asarray(gt_view["T_world_to_cam"], dtype=np.float64)
                height, width = depth.shape[:2]
                uu, vv = np.meshgrid(np.arange(0, width, stride),
                                     np.arange(0, height, stride))
                z_gt = depth[vv, uu]
                valid = np.isfinite(z_gt) & (z_gt > 0.05) & (z_gt < 20.0)
                if not np.any(valid):
                    continue
                u = uu[valid].astype(np.float64)
                v = vv[valid].astype(np.float64)
                z = z_gt[valid].astype(np.float64)
                fx, fy, cx, cy = K_gt[0, 0], K_gt[1, 1], K_gt[0, 2], K_gt[1, 2]
                cam = np.stack([(u - cx) * z / fx, (v - cy) * z / fy, z], axis=1)
                R_gt, t_gt = T_gt[:3, :3], T_gt[:3, 3]
                world_gt = (cam - t_gt) @ R_gt  # R^T (cam - t)
                world_est = ((world_gt - t_align) / s_align) @ R_align
                R_est, t_est = T_est[:3, :3], T_est[:3, 3]
                cam_est = world_est @ R_est.T + t_est
                front = cam_est[:, 2] > 0.02
                if not np.any(front):
                    continue
                projected = cam_est[front] @ K_est.T
                px = projected[:, 0] / projected[:, 2]
                py = projected[:, 1] / projected[:, 2]
                err = np.hypot(px - u[front], py - v[front])
                per_view[name]["reprojection_px"] = {
                    "median": float(np.median(err)),
                    "p90": float(np.percentile(err, 90)),
                    "mean": float(np.mean(err)),
                    "samples": int(err.size),
                }
                reprojection_errors.extend(err.tolist())
        except Exception as exc:
            return {"per_view": per_view,
                    "summary": _summary(rotation_errors, translation_errors,
                                        reprojection_errors, similarity),
                    "reprojection_error": f"{type(exc).__name__}: {exc}"}
    return {
        "estimated_cameras": str(estimated_path),
        "gt_cameras": str(gt_path),
        "views": common,
        "similarity_alignment": similarity,
        "per_view": per_view,
        "summary": _summary(rotation_errors, translation_errors,
                            reprojection_errors, similarity),
    }


def _summary(rotation_errors: list[float], translation_errors: list[float],
             reprojection_errors: list[float], similarity: dict[str, Any]
             ) -> dict[str, Any]:
    def stats(values: list[float]) -> dict[str, Any]:
        if not values:
            return {"n": 0}
        arr = np.asarray(values, dtype=np.float64)
        return {"n": int(arr.size), "median": float(np.median(arr)),
                "mean": float(np.mean(arr)),
                "p90": float(np.percentile(arr, 90)),
                "max": float(np.max(arr))}

    return {
        "alignment_scale": similarity.get("scale"),
        "alignment_rms_m": similarity.get("rms_m"),
        "rotation_error_deg": stats(rotation_errors),
        "translation_error_m": stats(translation_errors),
        "reprojection_error_px": stats(reprojection_errors),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--estimated", required=True)
    parser.add_argument("--gt", required=True)
    parser.add_argument("--gt-scene-xml", default=None)
    parser.add_argument("--out", required=True)
    parser.add_argument("--stride", type=int, default=16)
    args = parser.parse_args(argv)
    result = evaluate(Path(args.estimated), Path(args.gt),
                      Path(args.gt_scene_xml) if args.gt_scene_xml else None,
                      stride=args.stride)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(result.get("summary", {}), indent=2, ensure_ascii=False))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
