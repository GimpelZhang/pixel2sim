#!/usr/bin/env python3
"""Phase 8 P2: VGGT-Ω camera estimation + MoGe-3 depth from RGB only (F3②③).

CP0④ / paper A.2.1 + A.5:

  * input = the RGB-only package (``scenes_p8/<scene>/rgb`` + scene_meta);
    no GT camera/depth/layout is read here;
  * cameras are estimated with **VGGT-Ω** (facebook/VGGT-Omega,
    ``vggt_omega_1b_512.pt``); the model's own depth supplies the relative
    gauge;
  * depth is predicted with **MoGe-3** conditioned on the horizontal FOV
    derived from the estimated intrinsics;
  * the estimated cameras lack one global metric scale.  Following A.5 the
    pose unit is converted to meters by the median (over views) of predicted
    metric MoGe depth against VGGT's own depth; the estimated translation
    vectors are multiplied by that scale.  Per-view MoGe scale consistency is
    then fitted with the existing ``align_scales`` solver and the gauge is
    pinned so the median per-view scale equals 1 (median predicted-depth
    scale).

Outputs (under ``--out``):
    estimated_cameras.json   same schema as cameras.json + estimation meta
    depth/<view>.npy         metric MoGe depth (scale-aligned, runtime input)
    valid/<view>.npy         valid masks
    depth_meta.json          alignment / scale metadata
    runtime_input/           RGB + estimated cameras + depth/valid (no GT)
    summary.json             run summary (no GT)

    tools/run.sh python tools/phase8/estimate_cameras.py \
        --scene-dir /mnt/E/pixel2sim/scenes_p8/robocasa_layout02_style01 \
        --out /mnt/E/pixel2sim/runs_p8/p2/robocasa_layout02_style01
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

DEFAULT_VGGT_REPO = Path("/mnt/E/pixel2sim/models/vggt-omega/repo")
DEFAULT_VGGT_CKPT = Path("/mnt/E/pixel2sim/models/vggt-omega/vggt_omega_1b_512.pt")
DEFAULT_MOGE_CKPT = Path("/mnt/E/pixel2sim/models/moge-3-vitl/model.pt")


def _read_views(scene_dir: Path, views: Sequence[str] | None) -> list[str]:
    meta_path = scene_dir / "scene_meta.json"
    meta = {}
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
    if views:
        wanted = list(views)
    elif meta.get("view_ids"):
        wanted = [str(v) for v in meta["view_ids"]]
    else:
        wanted = sorted(p.stem for p in (scene_dir / "rgb").glob("*.png"))
    return wanted


def _load_state_dict(path: Path, device: str) -> dict[str, Any]:
    import torch

    try:
        state = torch.load(str(path), map_location="cpu", weights_only=True)
    except TypeError:
        state = torch.load(str(path), map_location="cpu")
    return state


def run_vggt(image_paths: list[str], *, repo: Path, checkpoint: Path,
             image_resolution: int = 512, mode: str = "balanced",
             device: str = "cuda") -> dict[str, Any]:
    import torch

    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from vggt_omega.models import VGGTOmega
    from vggt_omega.utils.load_fn import load_and_preprocess_images
    from vggt_omega.utils.pose_enc import encoding_to_camera

    model = VGGTOmega().to(device).eval()
    state = _load_state_dict(checkpoint, device)
    model.load_state_dict(state)
    images = load_and_preprocess_images(image_paths, mode=mode,
                                        image_resolution=image_resolution)
    height, width = int(images.shape[-2]), int(images.shape[-1])
    images = images.to(device)
    with torch.inference_mode():
        predictions = model(images)
    pose_enc = predictions["pose_enc"].detach().float().cpu()
    if pose_enc.ndim == 2:
        pose_enc = pose_enc.unsqueeze(0)
    extrinsics, intrinsics = encoding_to_camera(pose_enc, (height, width))
    extrinsics = extrinsics.detach().float().cpu().numpy()
    intrinsics = intrinsics.detach().float().cpu().numpy()
    if extrinsics.ndim == 4:
        extrinsics = extrinsics[0]
    if intrinsics.ndim == 4:
        intrinsics = intrinsics[0]
    depth = predictions["depth"].detach().float().cpu().numpy()
    conf = predictions["depth_conf"].detach().float().cpu().numpy()
    if depth.ndim == 5 and depth.shape[0] == 1:
        depth = depth[0]
    if depth.ndim == 4 and depth.shape[-1] == 1:
        depth = depth[..., 0]
    if depth.ndim == 4 and depth.shape[0] == 1:
        depth = depth[0]
    if conf.ndim == 5 and conf.shape[0] == 1:
        conf = conf[0]
    if conf.ndim == 4 and conf.shape[-1] == 1:
        conf = conf[..., 0]
    if conf.ndim == 4 and conf.shape[0] == 1:
        conf = conf[0]
    return {
        "extrinsics": extrinsics,
        "intrinsics": intrinsics,
        "depth": depth,
        "depth_conf": conf,
        "preprocessed_size": [height, width],
    }


def run_moge(rgb_paths: dict[str, str], fov_x_deg: dict[str, float], *,
             out_dir: Path, checkpoint: Path, device: str = "cuda") -> dict[str, Any]:
    from p2s.perception.workers import run_moge as moge_worker

    out_dir.mkdir(parents=True, exist_ok=True)
    request = {
        "checkpoint": str(checkpoint),
        "device": device,
        "out": str(out_dir),
        "views": [{"name": name, "image": rgb_paths[name],
                   "fov_x_deg": float(fov_x_deg[name])}
                  for name in sorted(rgb_paths)],
        "fp16": True,
    }
    (out_dir / "request.json").write_text(
        json.dumps(request, indent=2) + "\n", encoding="utf-8")
    result = moge_worker(request, timeout=1800.0)
    depths = {name: np.load(out_dir / "depth" / f"{name}.npy").astype(np.float32)
              for name in sorted(rgb_paths)}
    valid = {name: np.load(out_dir / "valid" / f"{name}.npy").astype(bool)
             for name in sorted(rgb_paths)}
    return {"depths": depths, "valid": valid, "diagnostics": result}


def _matrix_to_extrinsics(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Split a 3x4 camera-from-world matrix into (R, t)."""
    array = np.asarray(matrix, dtype=np.float64)
    return array[:3, :3].copy(), array[:3, 3].copy()


def estimate_scene(scene_dir: Path, out_dir: Path, *,
                   views: list[str] | None = None,
                   vggt_repo: Path = DEFAULT_VGGT_REPO,
                   vggt_ckpt: Path = DEFAULT_VGGT_CKPT,
                   moge_ckpt: Path = DEFAULT_MOGE_CKPT,
                   image_resolution: int = 512,
                   mode: str = "balanced",
                   device: str = "cuda",
                   skip_moge: bool = False) -> dict[str, Any]:
    from p2s.scene.rgb_only import assert_rgb_only

    scene_dir = Path(scene_dir)
    # Runtime entry guard: only the RGB-only package may be consumed here.
    assert_rgb_only(scene_dir)
    if not vggt_repo.is_dir():
        raise FileNotFoundError(f"VGGT-Omega repo missing: {vggt_repo}")
    if not vggt_ckpt.exists():
        raise FileNotFoundError(f"VGGT-Omega checkpoint missing: {vggt_ckpt}")
    view_names = views or _read_views(scene_dir, None)
    rgb_paths = {view: str(scene_dir / "rgb" / f"{view}.png")
                 for view in view_names}
    missing = [view for view, path in rgb_paths.items() if not Path(path).exists()]
    if missing:
        raise FileNotFoundError(f"missing RGB views: {missing}")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().astimezone().isoformat(timespec="seconds")

    vggt = run_vggt([rgb_paths[view] for view in view_names],
                    repo=vggt_repo, checkpoint=vggt_ckpt,
                    image_resolution=image_resolution, mode=mode,
                    device=device)
    extrinsics = vggt["extrinsics"]      # [S,3,4] camera-from-world (OpenCV)
    intrinsics = vggt["intrinsics"]      # [S,3,3]
    vggt_depth = vggt["depth"]           # [S,H,W]
    vggt_conf = vggt["depth_conf"]       # [S,H,W]
    height, width = vggt["preprocessed_size"]

    meta: dict[str, Any] = {
        "algorithm": "VGGT-Omega camera estimation + MoGe-3 metric depth",
        "paper_ref": "A.2.1 / A.5 (CP0 2026-12-20)",
        "generated_at": stamp,
        "scene_id": scene_dir.name,
        "input": "rgb_only",
        "vggt": {
            "repo": str(vggt_repo),
            "checkpoint": str(vggt_ckpt),
            "checkpoint_bytes": vggt_ckpt.stat().st_size,
            "model": "VGGT-Omega-1B-512",
            "image_resolution": image_resolution,
            "mode": mode,
            "preprocessed_size": [height, width],
        },
        "moge": {"skipped": bool(skip_moge), "checkpoint": str(moge_ckpt)},
    }

    if not skip_moge:
        if not moge_ckpt.exists():
            raise FileNotFoundError(f"MoGe-3 checkpoint missing: {moge_ckpt}")
        fov_x = {}
        for index, view in enumerate(view_names):
            fx = float(intrinsics[index, 0, 0])
            fov_x[view] = math.degrees(2.0 * math.atan(width / (2.0 * max(fx, 1e-6))))
        moge_dir = out / "moge_raw"
        moge = run_moge(rgb_paths, fov_x, out_dir=moge_dir,
                        checkpoint=moge_ckpt, device=device)
        raw_depths, valid = moge["depths"], moge["valid"]
        # A.5 global metric scale: median over views of median(MoGe/VGGT).
        per_view_ratio = {}
        pooled_ratios = []
        for index, view in enumerate(view_names):
            d_moge = raw_depths[view]
            d_vggt = vggt_depth[index]
            if d_moge.shape != d_vggt.shape:
                raise ValueError(f"depth shape mismatch {view}: "
                                 f"{d_moge.shape} vs {d_vggt.shape}")
            mask = (valid[view] & np.isfinite(d_moge) & np.isfinite(d_vggt)
                    & (d_moge > 0.05) & (d_vggt > 1e-6))
            if vggt_conf is not None and np.any(mask):
                conf = vggt_conf[index]
                positive = conf[mask]
                if positive.size:
                    floor = float(np.percentile(positive, 10.0))
                    mask = mask & (conf >= floor)
            if not np.any(mask):
                continue
            ratios = d_moge[mask].astype(np.float64) / d_vggt[mask].astype(np.float64)
            per_view_ratio[view] = {
                "median": float(np.median(ratios)),
                "pixels": int(ratios.size),
            }
            pooled_ratios.append(ratios)
        if per_view_ratio:
            scale_global = float(np.median(
                [item["median"] for item in per_view_ratio.values()]))
            pooled_scale = (float(np.median(np.concatenate(pooled_ratios)))
                            if pooled_ratios else scale_global)
        else:
            scale_global = 1.0
            pooled_scale = 1.0
        meta["metric_scale"] = {
            "global_scale": scale_global,
            "pooled_pixel_median": pooled_scale,
            "per_view_median_ratio": per_view_ratio,
            "method": "median_over_views_of_median_moge_over_vggt_depth",
        }
        # Scale pose translations into metres.
        extrinsics_metric = extrinsics.astype(np.float64).copy()
        extrinsics_metric[:, :, 3] *= scale_global
        # Per-view MoGe scale consistency with metric cameras (A.5 fit).
        try:
            from p2s.perception.align import align_scales

            view_dicts = []
            for index, view in enumerate(view_names):
                consolidated = _camera_payload(view, extrinsics_metric[index],
                                                intrinsics[index], width, height)
                view_dicts.append({
                    "name": view, "K": consolidated["K"],
                    "T_world_to_cam": consolidated["T_world_to_cam"]})
            masks = {view: (valid[view] & np.isfinite(raw_depths[view])
                            & (raw_depths[view] > 0.05))
                     for view in view_names}
            alignment = align_scales(raw_depths, view_dicts, masks)
            raw_scales = {view: float(alignment["scales"].get(view, 1.0))
                          for view in view_names}
            median_scale = float(np.median(list(raw_scales.values())))
            if not math.isfinite(median_scale) or median_scale <= 0:
                median_scale = 1.0
            scales = {view: value / median_scale
                      for view, value in raw_scales.items()}
            aligned_depths = {
                view: (raw_depths[view] * np.float32(scales[view])).astype(np.float32)
                for view in view_names}
            meta["depth_alignment"] = {
                "method": "align_scales (pairwise cross-view, gauge=median s=1)",
                "raw_scales": raw_scales,
                "median_raw_scale": median_scale,
                "scales": scales,
                "pairs": alignment.get("pairs", {}),
            }
        except Exception as exc:
            meta["depth_alignment"] = {
                "method": "failed; raw MoGe depth retained",
                "error": f"{type(exc).__name__}: {exc}",
            }
            aligned_depths = raw_depths
            scales = {view: 1.0 for view in view_names}
    else:
        extrinsics_metric = extrinsics.astype(np.float64).copy()
        aligned_depths = None
        valid = {}
        scales = {}

    # Build camera payload.
    camera_views = []
    for index, view in enumerate(view_names):
        camera_views.append(_camera_payload(view, extrinsics_metric[index],
                                            intrinsics[index], width, height))
    cameras = {
        "resolution": [width, height],
        "views": camera_views,
        "estimated": True,
        "meta": {
            "model": "VGGT-Omega-1B-512",
            "checkpoint": str(vggt_ckpt),
            "input": "rgb_only",
            "metric_scale": meta.get("metric_scale", {}).get("global_scale"),
        },
    }
    (out / "estimated_cameras.json").write_text(
        json.dumps(cameras, indent=2) + "\n", encoding="utf-8")
    (out / "raw_vggt_pose.json").write_text(json.dumps({
        "preprocessed_size": [height, width],
        "extrinsics_camera_from_world": extrinsics.tolist(),
        "intrinsics": intrinsics.tolist(),
        "view_names": view_names,
    }, indent=2) + "\n", encoding="utf-8")

    if aligned_depths is not None:
        (out / "depth").mkdir(parents=True, exist_ok=True)
        (out / "valid").mkdir(parents=True, exist_ok=True)
        for view in view_names:
            np.save(out / "depth" / f"{view}.npy",
                    aligned_depths[view].astype(np.float32))
            np.save(out / "valid" / f"{view}.npy",
                    valid[view].astype(bool))
        (out / "depth_meta.json").write_text(json.dumps({
            "source": "MoGe-3 predicted depth from RGB (no sensor depth)",
            "checkpoint": str(moge_ckpt),
            "alignment": meta.get("depth_alignment", {}),
            "fov_x_deg": fov_x,
            "generated_at": stamp,
        }, indent=2) + "\n", encoding="utf-8")

        # Runtime input directory: RGB + estimated cameras + predicted depth.
        runtime = out / "runtime_input"
        if runtime.exists():
            shutil.rmtree(runtime)
        (runtime / "rgb").mkdir(parents=True, exist_ok=True)
        for view in view_names:
            shutil.copy2(rgb_paths[view], runtime / "rgb" / f"{view}.png")
        shutil.copy2(out / "estimated_cameras.json", runtime / "cameras.json")
        shutil.copytree(out / "depth", runtime / "depth")
        shutil.copytree(out / "valid", runtime / "valid")
        shutil.copy2(out / "depth_meta.json", runtime / "depth_meta.json")
        shutil.copy2(scene_dir / "scene_meta.json", runtime / "scene_meta.json")
        meta["runtime_input"] = str(runtime)

    meta["out"] = str(out)
    (out / "summary.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "estimation_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def _camera_payload(view: str, extrinsics: np.ndarray, intrinsics: np.ndarray,
                    width: int, height: int) -> dict[str, Any]:
    T = np.eye(4, dtype=np.float64)
    T[:3, :4] = extrinsics
    K = np.asarray(intrinsics, dtype=np.float64).copy()
    K[0, 2], K[1, 2] = width / 2.0, height / 2.0
    K[2, 2] = 1.0
    fy = float(K[1, 1])
    fovy_deg = math.degrees(2.0 * math.atan(height / (2.0 * max(fy, 1e-6))))
    return {
        "name": view,
        "K": K.tolist(),
        "T_world_to_cam": T.tolist(),
        "image_size": [width, height],
        "fovy_deg": fovy_deg,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--views", default=None,
                        help="comma-separated view ids (default: scene_meta)")
    parser.add_argument("--vggt-repo", default=str(DEFAULT_VGGT_REPO))
    parser.add_argument("--vggt-checkpoint", default=str(DEFAULT_VGGT_CKPT))
    parser.add_argument("--moge-checkpoint", default=str(DEFAULT_MOGE_CKPT))
    parser.add_argument("--image-resolution", type=int, default=512)
    parser.add_argument("--mode", default="balanced",
                        choices=["balanced", "max_size"])
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--skip-moge", action="store_true")
    args = parser.parse_args(argv)
    views = args.views.split(",") if args.views else None
    meta = estimate_scene(
        Path(args.scene_dir), Path(args.out), views=views,
        vggt_repo=Path(args.vggt_repo), vggt_ckpt=Path(args.vggt_checkpoint),
        moge_ckpt=Path(args.moge_checkpoint),
        image_resolution=args.image_resolution, mode=args.mode,
        device=args.device, skip_moge=args.skip_moge)
    print(json.dumps({
        "scene": meta["scene_id"],
        "out": meta["out"],
        "metric_scale": (meta.get("metric_scale") or {}).get("global_scale"),
        "depth_views": len(list((Path(args.out) / "depth").glob("*.npy")))
        if (Path(args.out) / "depth").is_dir() else 0,
        "runtime_input": meta.get("runtime_input"),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    from typing import Sequence

    sys.exit(main())
