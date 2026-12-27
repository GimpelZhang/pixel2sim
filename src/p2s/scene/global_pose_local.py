"""Phase 17 P2a: local pose refinement by scene-twin render-compare.

Within the A.3.3 pose bounds (**+-0.2 m / +-20 deg**; the constant trust
interval ``v +- max(0.25|v|, 25 mm)`` applies to program constants only and is
never used as a pose bound), this module searches a local pose perturbation of
the delivered object using the tensor twin rasterizer: each candidate pose is
rendered from the runtime observation cameras and compared with the runtime
evidence masks and depth (silhouette IoU and depth residual).  Only a strict
improvement is accepted; at most 3 deterministic coordinate rounds; no
candidate outside the bounds is ever evaluated/accepted.

Switch: ``P2S_LOCAL_POSE_REFINE=1`` (default OFF).  No GT is read.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.identity_binding import local_pose_refine_enabled

POSE_TRANS_BOUND_M = 0.2
POSE_ROT_BOUND_DEG = 20.0
MAX_ROUNDS = 3
DEFAULT_RESOLUTION = 128
DEPTH_WEIGHT_PER_M = 0.25
IMPROVEMENT_EPS = 1e-6
ROUND_STEPS = (
    {"translation_m": 0.10, "rotation_deg": 10.0},
    {"translation_m": 0.05, "rotation_deg": 5.0},
    {"translation_m": 0.025, "rotation_deg": 2.5},
)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _clamp_offsets(pose: list[float], initial: list[float], bound: float
                   ) -> list[float]:
    return [float(np.clip(p, i - bound, i + bound))
            for p, i in zip(pose, initial)]


def _clip_vector(pose: list[float], initial: list[float], bound: float
                 ) -> list[float]:
    """Clip delta vector to Euclidean norm <= bound around initial pose."""
    p = np.asarray(pose, dtype=float)
    i = np.asarray(initial, dtype=float)
    delta = p - i
    norm = float(np.linalg.norm(delta))
    if norm > bound and norm > 1e-12:
        p = i + delta * (bound / norm)
    return [float(v) for v in p]


def _targets(evidence: Path, views: Sequence[str], resolution: int,
             device: Any):
    import torch

    masks, depths, valid = [], [], []
    for name in views:
        mask = np.load(evidence / "mask" / f"{name}.npy").astype(bool)
        depth = np.load(evidence / "depth" / f"{name}.npy").astype(np.float32)
        masks.append(mask)
        depths.append(np.where(mask & np.isfinite(depth) & (depth > 0),
                               depth, 0.0).astype(np.float32))
        valid.append(bool(mask.any()))
    mask_t = torch.tensor(np.stack(masks), dtype=torch.float32,
                          device=device).unsqueeze(1)  # (V,1,H,W)
    depth_t = torch.tensor(np.stack(depths), dtype=torch.float32,
                           device=device).unsqueeze(1)
    if mask_t.shape[-1] != resolution:
        mask_t = torch.nn.functional.interpolate(
            mask_t, size=(resolution, resolution), mode="nearest")
        depth_t = torch.nn.functional.interpolate(
            depth_t, size=(resolution, resolution), mode="nearest")
    return mask_t[:, 0] > 0.5, depth_t[:, 0], torch.tensor(valid,
                                                            device=device)


def evaluate_poses(program: Any, values: Mapping[str, Any],
                   poses: Sequence[tuple[list[float], list[float]]],
                   views: Sequence[Mapping[str, Any]],
                   target_mask: Any, target_depth: Any, *,
                   resolution: int = DEFAULT_RESOLUTION,
                   depth_weight: float = DEPTH_WEIGHT_PER_M,
                   device: Any = "cuda") -> list[dict[str, float]]:
    """Render-compare objective for a batch of absolute object poses."""
    import torch
    from p2s.dsl.twin.render import rasterize

    scenes = []
    for xyz, rpy in poses:
        xyz_t = torch.tensor(xyz, dtype=torch.float32, device=device)
        rpy_t = torch.tensor(rpy, dtype=torch.float32, device=device)
        scenes.append(program.evaluate(values, object_xyz=xyz_t,
                                       object_rpy=rpy_t))
    out = rasterize(scenes, list(views), resolution, device=device)
    with torch.no_grad():
        alpha = out.alpha[..., 0] > 0.5          # (B, C, H, W)
        pred_depth = out.depth[..., 0]           # (B, C, H, W)
        tgt = target_mask.unsqueeze(0)           # (1, C, H, W)
        inter = (alpha & tgt).sum(dim=(2, 3)).float()
        union = (alpha | tgt).sum(dim=(2, 3)).float().clamp_min(1.0)
        iou_per_view = inter / union             # (B, C)
        mean_iou = iou_per_view.mean(dim=1)
        valid_t = (tgt & (target_depth.unsqueeze(0) > 0)).float()
        covered = (pred_depth > 0).float()
        diff = torch.where(covered > 0.5,
                           (pred_depth - target_depth.unsqueeze(0)).abs(),
                           torch.full_like(pred_depth, 0.5))
        denom = valid_t.sum(dim=(2, 3)).clamp_min(1.0)
        residual = (diff * valid_t).sum(dim=(2, 3)) / denom
        mean_res = residual.mean(dim=1)
        score = mean_iou - float(depth_weight) * mean_res
    rows = []
    for i in range(len(scenes)):
        rows.append({"score": float(score[i].item()),
                     "silhouette_iou": float(mean_iou[i].item()),
                     "depth_residual_m": float(mean_res[i].item())})
    return rows


def local_pose_refine_object(object_dir: str | Path, *,
                             max_rounds: int = MAX_ROUNDS,
                             trans_bound_m: float = POSE_TRANS_BOUND_M,
                             rot_bound_deg: float = POSE_ROT_BOUND_DEG,
                             resolution: int = DEFAULT_RESOLUTION,
                             depth_weight: float = DEPTH_WEIGHT_PER_M,
                             device: str = "cuda",
                             apply: bool = False) -> dict[str, Any]:
    from p2s.dsl.twin.scene import TwinProgram

    object_dir = Path(object_dir)
    ledger: dict[str, Any] = {
        "stage": "phase17_p2a_local_pose_refine",
        "object_id": object_dir.name,
        "bounds": {"translation_m": float(trans_bound_m),
                   "rotation_deg": float(rot_bound_deg)},
        "max_rounds": int(max_rounds),
        "objective": "silhouette_iou_and_depth_residual",
        "depth_weight_per_m": float(depth_weight),
        "resolution": int(resolution),
        "rounds": [],
        "accepted": False,
        "applied": False,
        "skipped": None,
    }
    program_path = object_dir / "program.py"
    fit = _read(object_dir / "fit.json")
    if not program_path.exists() or not fit.get("pose"):
        ledger["skipped"] = "no_program_or_pose"
        return ledger
    cameras = _read(object_dir / "cameras.json")
    if not cameras:
        ledger["skipped"] = "no_cameras"
        return ledger
    lookup = {str(v["name"]): dict(v) for v in cameras.get("views") or []}
    evidence = object_dir / "evidence"
    views = []
    for path in sorted((evidence / "mask").glob("*.npy")) \
            if (evidence / "mask").is_dir() else []:
        name = path.stem
        if name not in lookup or not (evidence / "depth" /
                                      f"{name}.npy").exists():
            continue
        try:
            if bool(np.load(path).any()):
                views.append(name)
        except (OSError, ValueError):
            continue
    if not views:
        ledger["skipped"] = "no_observation_views"
        return ledger
    pose = dict(fit.get("pose") or {})
    init_xyz = [float(v) for v in pose.get("xyz", [0.0, 0.0, 0.0])]
    init_rpy = [float(v) for v in pose.get("rpy", [0.0, 0.0, 0.0])]
    values = dict(fit.get("parameters") or {})
    rot_bound_rad = math.radians(float(rot_bound_deg))
    try:
        import torch
        program = TwinProgram(program_path)
        target_mask, target_depth, _ = _targets(evidence, views, resolution,
                                                device)
        view_list = [lookup[name] for name in views]

        def _eval(poses):
            return evaluate_poses(program, values, poses, view_list,
                                  target_mask, target_depth,
                                  resolution=resolution,
                                  depth_weight=depth_weight, device=device)

        base = _eval([(init_xyz, init_rpy)])[0]
        current_xyz, current_rpy = list(init_xyz), list(init_rpy)
        current = dict(base)
        for round_index in range(int(max_rounds)):
            step = ROUND_STEPS[round_index] if round_index < len(ROUND_STEPS) \
                else ROUND_STEPS[-1]
            candidates: list[tuple[list[float], list[float]]] = []
            labels: list[str] = []
            for axis in range(3):
                for sign in (-1.0, 1.0):
                    xyz = list(current_xyz)
                    xyz[axis] += sign * float(step["translation_m"])
                    xyz = _clip_vector(xyz, init_xyz, trans_bound_m)
                    candidates.append((xyz, list(current_rpy)))
                    labels.append(f"t{'xyz'[axis]}{'+' if sign > 0 else '-'}")
            for axis in range(3):
                for sign in (-1.0, 1.0):
                    rpy = list(current_rpy)
                    rpy[axis] += sign * math.radians(float(step["rotation_deg"]))
                    rpy = _clip_vector(rpy, init_rpy, rot_bound_rad)
                    candidates.append((list(current_xyz), rpy))
                    labels.append(f"r{'xyz'[axis]}{'+' if sign > 0 else '-'}")
            # Deduplicate candidates that collapsed onto the current pose.
            uniq: list[tuple[list[float], list[float], str]] = []
            seen = set()
            for (xyz, rpy), label in zip(candidates, labels):
                key = (tuple(np.round(xyz, 9)), tuple(np.round(rpy, 9)))
                if key in seen:
                    continue
                seen.add(key)
                uniq.append((xyz, rpy, label))
            results = _eval([(u[0], u[1]) for u in uniq])
            round_row: dict[str, Any] = {
                "round": round_index + 1,
                "step": dict(step),
                "n_candidates": len(uniq),
                "score_before": current["score"],
                "pose_before": {"xyz": list(current_xyz),
                                "rpy": list(current_rpy)},
                "accepted": False,
            }
            best_idx = None
            best = None
            for i, res in enumerate(results):
                if best is None or res["score"] > best["score"]:
                    best = res
                    best_idx = i
            if best is not None and best["score"] > current["score"] + IMPROVEMENT_EPS:
                xyz, rpy, label = uniq[best_idx]
                current_xyz, current_rpy = list(xyz), list(rpy)
                current = dict(best)
                round_row.update({
                    "accepted": True,
                    "chosen": label,
                    "pose_after": {"xyz": list(current_xyz),
                                   "rpy": list(current_rpy)},
                    "score_after": current["score"],
                    "silhouette_iou": current["silhouette_iou"],
                    "depth_residual_m": current["depth_residual_m"],
                    "translation_delta_m": float(np.linalg.norm(
                        np.asarray(current_xyz) - np.asarray(init_xyz))),
                    "rotation_delta_deg": float(np.degrees(np.max(np.abs(
                        np.asarray(current_rpy) - np.asarray(init_rpy))))),
                })
            else:
                round_row.update({
                    "score_after": current["score"],
                    "stop_reason": "no_strict_improvement",
                })
            ledger["rounds"].append(round_row)
            if not round_row["accepted"]:
                break
    except Exception as exc:  # keep deterministic ledger; never silent
        ledger["skipped"] = f"error:{type(exc).__name__}:{exc}"
        return ledger

    ledger.update({
        "views_used": list(views),
        "pose_before": {"xyz": init_xyz, "rpy": init_rpy},
        "pose_after": {"xyz": list(current_xyz), "rpy": list(current_rpy)},
        "objective_before": base,
        "objective_after": current,
        "accepted": bool(current["score"] > base["score"] + IMPROVEMENT_EPS),
        "translation_delta_m": float(np.linalg.norm(
            np.asarray(current_xyz) - np.asarray(init_xyz))),
        "rotation_delta_deg": float(np.degrees(np.max(np.abs(
            np.asarray(current_rpy) - np.asarray(init_rpy))))),
    })
    # Hard bound assertion (fail closed).
    if ledger["translation_delta_m"] > trans_bound_m + 1e-6 or \
            ledger["rotation_delta_deg"] > rot_bound_deg + 1e-6:
        ledger["accepted"] = False
        ledger["bound_violation"] = True
        current_xyz, current_rpy = list(init_xyz), list(init_rpy)
        ledger["pose_after"] = {"xyz": init_xyz, "rpy": init_rpy}
    if apply and ledger["accepted"]:
        fit["pose"] = {"xyz": list(current_xyz), "rpy": list(current_rpy)}
        fit["local_pose_refine"] = {
            "accepted": True,
            "rounds": len(ledger["rounds"]),
            "translation_delta_m": ledger["translation_delta_m"],
            "rotation_delta_deg": ledger["rotation_delta_deg"],
            "objective_before": base,
            "objective_after": current,
        }
        _write(object_dir / "fit.json", fit)
        ledger["applied"] = True
    _write(object_dir / "local_pose_refine.json", ledger)
    return ledger
