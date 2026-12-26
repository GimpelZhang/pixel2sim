"""End-to-end parameter fitting (P7).

Pipeline: bounds -> identifiability -> CEM pose/constant search -> Adam
refinement -> admission check.  The time budget starts once the rasterizer
context exists and ends when fit.json is written.
"""

from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import torch

from p2s.dsl.twin.render import get_context, rasterize
from p2s.dsl.twin.scene import TwinProgram, TwinScene
from p2s.optimizer.camera_correction import (
    CAMERA_ROT_DEG,
    CAMERA_TRANS_M,
    CAMERA_UNIT_IDENTITY,
    camera_correction_enabled,
    corrections_from_units,
    corrections_in_bounds,
    corrected_transforms,
)
from p2s.optimizer.loss import compute_losses
from p2s.optimizer.params import (
    POSE_ROT,
    POSE_TRANS,
    POSE_Z_OFFSET,
    ParamBounds,
    all_bounds,
    edge_growth,
    pose_from_raw,
    pose_from_unit,
    pose_in_bounds,
)
from p2s.optimizer.score import framed_iou
from p2s.optimizer.widening import bound_hit, recenter_interval, widen_interval
from p2s.optimizer.targets import load_targets, resize_targets
from p2s.optimizer.widening import bound_hit, recenter_interval, widen_interval


class FitError(RuntimeError):
    pass


def _load_config(path: str | Path) -> dict[str, Any]:
    import yaml
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _load_quality(path: str | Path | None) -> dict[str, Any]:
    """Load configs/quality.yaml (P1/P2 knobs); absent file means defaults."""
    candidates = [Path(path)] if path is not None else [Path("configs/quality.yaml")]
    for candidate in candidates:
        if candidate.exists():
            import yaml
            return yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
    return {}


def _merge_quality(config: dict[str, Any], quality: dict[str, Any]) -> None:
    """Apply quality.yaml overrides to the fit configuration in place."""
    for section in ("identifiability", "parsimony"):
        if section in quality and isinstance(quality[section], dict):
            merged = dict(config.get(section) or {})
            merged.update(quality[section])
            config[section] = merged
    config.setdefault("parsimony", {})
    config["parsimony"].setdefault("enabled", True)
    config["parsimony"].setdefault("max_mean_iou_loss", 0.002)


def _unit_initial(bounds: dict[str, ParamBounds],
                  values: Mapping[str, float] | None = None) -> torch.Tensor:
    out = []
    for name, b in bounds.items():
        width = b.width if b.width > 1e-12 else 1.0
        value = float(values[name]) if values and name in values else b.initial
        out.append((value - b.lo) / width)
    return torch.tensor(out, dtype=torch.float32).clamp(0.0, 1.0)


def _make_scene(program: TwinProgram, bounds: dict[str, ParamBounds],
                unit: torch.Tensor, pose_unit: torch.Tensor,
                dtype=torch.float32, device="cuda") -> TwinScene:
    values = {}
    for i, (name, b) in enumerate(bounds.items()):
        values[name] = (b.lo + b.width * unit[i]) * torch.ones(
            (), dtype=dtype, device=device)
    xyz, rpy = pose_from_unit(pose_unit.to(device=device, dtype=dtype))
    return program.evaluate(values, object_xyz=xyz, object_rpy=rpy)


def _make_scene_raw(program: TwinProgram, bounds: dict[str, ParamBounds],
                    unit: torch.Tensor, pose_raw: torch.Tensor,
                    dtype=torch.float32, device="cuda") -> TwinScene:
    values = {}
    for i, (name, b) in enumerate(bounds.items()):
        values[name] = (b.lo + b.width * unit[i]) * torch.ones(
            (), dtype=dtype, device=device)
    xyz, rpy = pose_from_raw(pose_raw.to(device=device, dtype=dtype))
    return program.evaluate(values, object_xyz=xyz, object_rpy=rpy)


def _unit_tensor(bounds: dict[str, ParamBounds], values: Mapping[str, float],
                 device="cuda") -> torch.Tensor:
    out = []
    for name, b in bounds.items():
        width = b.width if b.width > 1e-12 else 1.0
        out.append((float(values[name]) - b.lo) / width)
    return torch.tensor(out, dtype=torch.float32, device=device)


def _count_changed(a: torch.Tensor, b: torch.Tensor) -> int:
    return int(((a > 0.5) != (b > 0.5)).sum())


def _changed_per_view(a: torch.Tensor, b: torch.Tensor) -> list[int]:
    """Pixels whose visible surface differs, counted per view (paper A.3.3)."""
    diff = ((a > 0.5) != (b > 0.5))
    views = int(diff.shape[0])
    return [int(v) for v in diff.reshape(views, -1).sum(dim=1).tolist()]


def _views_with_camera_transforms(views: list[dict[str, Any]],
                                  cam_T: torch.Tensor) -> list[dict[str, Any]]:
    """Attach per-batch camera transforms (B, V, 3, 4) to view dicts."""
    out = []
    for index, view in enumerate(views):
        item = dict(view)
        item["T_batch_torch"] = cam_T[:, index]
        out.append(item)
    return out


def _identity_cam_units(n_views: int, device="cuda") -> torch.Tensor:
    return torch.full((n_views, 6), CAMERA_UNIT_IDENTITY, dtype=torch.float32,
                      device=device)


def _identify_camera_views(program, bounds, initial_unit, pose_unit,
                           views, base_T, targets, resolution, config,
                           min_pixels, step_fraction, device
                           ) -> dict[str, Any]:
    """Per-view identifiability gate for camera corrections (tau = 20 px).

    A view's camera correction direction is searched only when a
    ``step_fraction`` move of the correction changes at least ``min_pixels``
    of the rendered silhouette in that view.  Views that fail are frozen at
    the identity correction (u = 0.5).
    """
    n_views = len(views)
    base_scene = _make_scene(program, bounds, initial_unit, pose_unit,
                             device=device)
    base_out = rasterize([base_scene], views, resolution, device=device)
    base_alpha = base_out.alpha[0].detach()
    result: dict[str, Any] = {}
    for index, view in enumerate(views):
        changed: dict[str, int] = {}
        for label, cols in (("rotation", (0, 1, 2)),
                            ("translation", (3, 4, 5))):
            unit = _identity_cam_units(n_views, device=device)
            for col in cols:
                unit[index, col] = CAMERA_UNIT_IDENTITY + step_fraction
            with torch.no_grad():
                cam_T = corrected_transforms(base_T, unit[None])
                views_use = _views_with_camera_transforms(views, cam_T)
                out = rasterize([base_scene], views_use, resolution,
                                device=device)
            diff = ((base_alpha[index] > 0.5)
                    != (out.alpha[0][index].detach() > 0.5))
            changed[label] = int(diff.sum())
        identifiable = max(changed.values()) >= int(min_pixels)
        result[str(view["name"])] = {
            "identifiable": bool(identifiable),
            "changed_pixels": changed,
            "step_fraction": float(step_fraction),
            "min_changed_pixels": int(min_pixels),
        }
    return result


def direction_active(changed_per_view: list[int], min_pixels: int,
                     total: int | None = None, mode: str = "per_view") -> bool:
    """Whether one step direction may be searched.

    Paper A.3.3: a direction is searched when *any* view changes at least
    ``min_pixels`` of visible surface.  ``mode="summed"`` preserves the Phase 2/3
    cross-view total for comparison runs.
    """
    if not changed_per_view and not total:
        return False
    if mode == "summed":
        value = total if total is not None else sum(changed_per_view)
        return value >= min_pixels
    return max(changed_per_view or [0]) >= min_pixels


def select_parsimony_reverts(losses: dict[str, float],
                             max_mean_iou_loss: float) -> list[str]:
    """Constants whose removal costs less than the threshold return to priors."""
    return [name for name, loss in losses.items() if loss < max_mean_iou_loss]


def _mean_iou(output, target_batch) -> float:
    pred = output.alpha[0, :, :, :, 0] > 0.5
    tgt = target_batch["object_mask"][0] > 0.5
    inter = (pred & tgt).sum(dim=(1, 2)).float()
    union = (pred | tgt).sum(dim=(1, 2)).float().clamp_min(1.0)
    return float((inter / union).mean())


def _identifiability(program, bounds, initial_unit, pose_unit, cameras,
                     targets, resolution, config, min_pixels, step_fraction,
                     min_iou_change, min_depth_change, device,
                     direction_mode: str = "per_view"):
    """A constant is identifiable when a `step_fraction` change moves the
    mean IoU by at least `min_iou_change` or the depth loss by at least
    `min_depth_change` (user-approved CP2 rule, 2026-12-08).  The pixel count
    still narrows the search interval to the direction that changes the
    silhouette.

    Phase 4 (paper A.3.3): the pixel gate is per view -- a direction is searched
    when *any* view changes at least ``min_pixels`` of visible surface.  The
    Phase 2/3 "sum across views" rule remains available as
    ``direction_mode="summed"`` for comparison.
    """
    target_batch = resize_targets(targets, resolution, resolution, batch=1,
                                  device=device)
    base_scene = _make_scene(program, bounds, initial_unit, pose_unit,
                             device=device)
    base_out = rasterize([base_scene], cameras, resolution, device=device)
    base_alpha = base_out.alpha[0]
    base_iou = _mean_iou(base_out, target_batch)
    base_depth = float(compute_losses(base_out, target_batch,
                                      config)["depth"].mean())
    result = {}
    search = {name: [b.lo, b.hi] for name, b in bounds.items()}
    for i, (name, b) in enumerate(bounds.items()):
        step = max(step_fraction * abs(b.initial), 1e-6)
        unit_step = step / b.width if b.width > 1e-12 else 0.0
        changed = {}
        changed_views = {}
        active = {}
        delta_iou = {}
        delta_depth = {}
        for sign, label in ((1.0, "plus"), (-1.0, "minus")):
            unit = initial_unit.clone()
            unit[i] = unit[i] + sign * unit_step
            valid = 0.0 <= float(unit[i]) <= 1.0
            if not valid or unit_step == 0:
                changed[label] = 0
                changed_views[label] = []
                active[label] = False
                delta_iou[label] = 0.0
                delta_depth[label] = 0.0
                continue
            try:
                scene = _make_scene(program, bounds, unit, pose_unit,
                                    device=device)
            except (ValueError, RuntimeError):
                changed[label] = 0
                changed_views[label] = []
                active[label] = False
                delta_iou[label] = 0.0
                delta_depth[label] = 0.0
                continue
            out = rasterize([scene], cameras, resolution, device=device)
            per_view = _changed_per_view(base_alpha, out.alpha[0])
            changed_views[label] = per_view
            changed[label] = sum(per_view)
            active[label] = direction_active(per_view, min_pixels,
                                             total=changed[label],
                                             mode=direction_mode)
            delta_iou[label] = abs(_mean_iou(out, target_batch) - base_iou)
            delta_depth[label] = abs(float(compute_losses(
                out, target_batch, config)["depth"].mean()) - base_depth)
        sensitive = (max(delta_iou.values()) >= min_iou_change
                     or max(delta_depth.values()) >= min_depth_change)
        info = {"identifiable": sensitive, "changed": changed,
                "changed_per_view": changed_views,
                "direction_active": active,
                "delta_mean_iou": delta_iou, "delta_depth_loss": delta_depth}
        if not sensitive:
            result[name] = info
            continue
        lo, hi = b.lo, b.hi
        if not active["plus"]:
            hi = b.initial
        if not active["minus"]:
            lo = b.initial
        if hi - lo <= 1e-12:
            info["identifiable"] = False
            result[name] = info
        else:
            search[name] = [lo, hi]
            result[name] = info
    return result, search


def _evaluate_batch(program, bounds, units, pose_unit, cameras, targets,
                    resolution, config, base_scene, device,
                    *, cam_units: torch.Tensor | None = None,
                    base_T: torch.Tensor | None = None,
                    hinge_ctx: dict[str, Any] | None = None):
    # A value must never change the topology; a pathological candidate (e.g. a
    # degenerate profile) can still change a builder's vertex count, so those
    # slots reuse the base scene and are scored as inf.
    base_n = base_scene.world_verts().shape[0]
    scenes = []
    invalid = []
    for u, pose in zip(units, pose_unit):
        index = len(scenes)
        try:
            scene = _make_scene(program, bounds, u, pose, device=device)
            if scene.world_verts().shape[0] != base_n:
                raise ValueError("candidate changed the topology")
        except (ValueError, RuntimeError):
            invalid.append(index)
            scenes.append(base_scene)
            continue
        scenes.append(scene)
    if cam_units is not None:
        cam_T = corrected_transforms(base_T, cam_units)
        views_use = _views_with_camera_transforms(cameras, cam_T)
    else:
        views_use = cameras
    out = rasterize(scenes, views_use, resolution, device=device)
    target_batch = resize_targets(targets, resolution, resolution,
                                  batch=len(units), device=device)
    losses = compute_losses(out, target_batch, config)["total"]
    max_edge = float(config["admission"]["max_edge_growth_ratio"])
    values = losses.detach().cpu().tolist()
    edge_norms: list[float] = []
    for i, scene in enumerate(scenes):
        _raw, norm = edge_growth(base_scene, scene)
        edge_norms.append(float(norm))
        if hinge_ctx is None and (not math.isfinite(norm) or norm > max_edge):
            values[i] = float("inf")
    for i in invalid:
        values[i] = float("inf")
    pred = out.alpha[..., 0] > 0.5
    tgt = target_batch["object_mask"] > 0.5
    dims = (1, 2, 3)
    inter = (pred & tgt).sum(dim=dims).float()
    union = (pred | tgt).sum(dim=dims).float().clamp_min(1.0)
    ious = (inter / union).detach().cpu()
    if hinge_ctx is not None and ious.numel():
        from p2s.optimizer.hinge import HINGE_WEIGHT, hinge_losses

        # Per-view IoU (B, V) for the admission clauses priced as hinges.
        pv = pred.reshape(pred.shape[0], pred.shape[1], -1)
        tv = tgt.reshape(tgt.shape[0], tgt.shape[1], -1)
        inter_v = (pv & tv).sum(dim=2).float()
        union_v = (pv | tv).sum(dim=2).float().clamp_min(1.0)
        iou_views = (inter_v / union_v).detach().cpu()
        thresholds = hinge_ctx["thresholds"]
        edge_t = torch.tensor(
            [n if math.isfinite(n) else 1.0e3 for n in edge_norms],
            dtype=torch.float32)
        hinge = hinge_losses(iou_views, hinge_ctx["iou_before"], edge_t,
                             thresholds)
        # Pose / parameter bounds clauses (structurally priced; clipped
        # unit coordinates keep them at zero for valid candidates).
        pose_t = pose_unit.detach().cpu()
        rot_excess = torch.clamp(
            ((pose_t[:, 0:3] * 2.0 - 1.0).abs().max(dim=1).values - 1.0),
            min=0.0) ** 2
        trans_excess = torch.clamp(
            ((pose_t[:, 3:5] * 2.0 - 1.0).abs().max(dim=1).values - 1.0),
            min=0.0) ** 2
        param_excess = torch.zeros(len(units), dtype=torch.float32)
        for j, u in enumerate(units):
            uc = u.detach().cpu()
            param_excess[j] = (torch.clamp(-uc, min=0.0) ** 2
                               + torch.clamp(uc - 1.0, min=0.0) ** 2).sum()
        total_hinge = (hinge + rot_excess + trans_excess + param_excess
                       ) * float(HINGE_WEIGHT)
        base_t = torch.tensor(values, dtype=torch.float32)
        augmented = base_t + total_hinge
        for i in invalid:
            augmented[i] = float("inf")
        values = augmented.tolist()
    return torch.tensor(values, dtype=torch.float32), ious


def _tie_key(unit, pose):
    """Deterministic ordering key for equal-loss CEM candidates (B8)."""
    return (tuple(float(v) for v in unit.reshape(-1).tolist())
            + tuple(float(v) for v in pose.reshape(-1).tolist()))


def _cem(program, bounds, search_names, search_ranges, pose_unit, initial_unit,
         cameras, targets, resolution, config, base_scene, rng, deadline, device,
         *, base_T: torch.Tensor | None = None,
         camera_active: list[int] | None = None,
         hinge_ctx: dict[str, Any] | None = None,
         camera_start: torch.Tensor | None = None):
    cfg = config["initial_search"]
    population = int(cfg["population"])
    keep = int(cfg["keep"])
    n_views = len(cameras)
    camera_active = list(camera_active or [])
    use_camera = base_T is not None and bool(camera_active)
    init_units = []
    bound_index = {name: i for i, name in enumerate(bounds)}
    for name in search_names:
        lo, hi = search_ranges[name]
        width = hi - lo
        b = bounds[name]
        idx = bound_index[name]
        initial = b.lo + b.width * float(initial_unit[idx])
        init_units.append(0.5 if width <= 1e-12 else
                          min(max((initial - lo) / width, 0.0), 1.0))

    def full_unit(pose_vec: np.ndarray, const_vec: np.ndarray) -> torch.Tensor:
        unit = initial_unit.clone()
        for j, name in enumerate(search_names):
            idx = list(bounds).index(name)
            lo, hi = search_ranges[name]
            b = bounds[name]
            phys = lo + (hi - lo) * float(const_vec[j])
            unit[idx] = (phys - b.lo) / b.width if b.width > 1e-12 else 0.0
        return unit

    def full_cam(cam_vec: np.ndarray | None) -> torch.Tensor:
        cam = _identity_cam_units(n_views, device=device)
        if cam_vec is not None:
            for j, view_index in enumerate(camera_active):
                cam[view_index] = torch.tensor(
                    cam_vec[6 * j:6 * j + 6], dtype=torch.float32, device=device)
        return cam

    _init_cam = None
    if use_camera:
        _init_cam = full_cam(None)
        if camera_start is not None:
            _s = camera_start.detach().to(device=device, dtype=torch.float32)
            if _s.shape == _init_cam.shape:
                _init_cam = _s.clone()
            else:
                for view_index in camera_active:
                    _init_cam[view_index] = _s[view_index]
    loss0, iou0 = _evaluate_batch(
        program, bounds, [initial_unit], pose_unit[None], cameras, targets,
        resolution, config, base_scene, device, hinge_ctx=hinge_ctx,
        cam_units=(_init_cam[None] if _init_cam is not None else None),
        base_T=base_T)
    # p2s_design (CP2): rank by total loss once the loss-minimum test passes.
    # The total loss carries depth and part information that mean IoU lacks.
    best = (float(loss0[0]), initial_unit.clone(), pose_unit.clone(),
            float(iou0[0]), _init_cam.clone() if use_camera else None)

    def note_best(losses, ious, units, poses, cams=None):
        nonlocal best
        # A flat loss valley has many equal-loss candidates; picking the
        # first one seen makes the result depend on tiny floating-point
        # differences in evaluation order (B8). Ties are broken
        # deterministically by the lexicographically smallest
        # (unit, pose) vector instead.
        tie_tol = 1e-6
        for j in range(len(losses)):
            loss = float(losses[j])
            cam_j = cams[j].detach().clone() if cams is not None else None
            if loss < best[0] - tie_tol:
                best = (loss, units[j].clone(),
                        poses[j].detach().clone(), float(ious[j]), cam_j)
            elif abs(loss - best[0]) <= tie_tol:
                key_a = _tie_key(units[j], poses[j]) + (
                    tuple(float(v) for v in cam_j.reshape(-1).tolist())
                    if cam_j is not None else ())
                best_cam = best[4]
                key_b = _tie_key(best[1], best[2]) + (
                    tuple(float(v) for v in best_cam.reshape(-1).tolist())
                    if best_cam is not None else ())
                if key_a < key_b:
                    best = (min(loss, best[0]), units[j].clone(),
                            poses[j].detach().clone(), float(ious[j]), cam_j)

    # Stage 1: pose only, starting from the (possibly perturbed) initial pose.
    mean = pose_unit.detach().cpu().numpy().astype(float)
    std = np.full(5, 0.25)
    for _generation in range(1):  # one pose-only generation, then pose+constants
        if time.monotonic() > deadline:
            break
        samples = np.clip(mean + std * rng.standard_normal((population, 5)), 0, 1)
        # Keep the current (perturbed initial) state as a candidate.
        samples[0] = pose_unit.detach().cpu().numpy()
        pose_t = torch.tensor(samples, dtype=torch.float32, device=device)
        units = [initial_unit.clone() for _ in range(population)]
        cam_stage1 = (_init_cam.unsqueeze(0).expand(population, -1, -1)
                      if use_camera else None)
        losses, ious = _evaluate_batch(program, bounds, units, pose_t, cameras,
                                       targets, resolution, config, base_scene,
                                       device, hinge_ctx=hinge_ctx,
                                       cam_units=cam_stage1, base_T=base_T)
        note_best(losses, ious, units, pose_t,
                  ([_init_cam.clone() for _ in range(population)]
                   if use_camera else None))
        order = torch.argsort(losses)
        elites = samples[order[:keep].cpu().numpy()]
        mean = elites.mean(axis=0)
        std = elites.std(axis=0) + 1e-3

    # Stage 2: pose + identifiable constants (+ per-frame camera corrections
    # when enabled: same CEM search, A.3.3).
    n_cam_dims = 6 * len(camera_active) if use_camera else 0
    if search_names or n_cam_dims:
        dim = 5 + len(search_names) + n_cam_dims
        cam_init_vec = (np.asarray(
            [_init_cam[vi].detach().cpu().numpy().tolist()
             for vi in camera_active], dtype=np.float64).reshape(-1)
            if use_camera else np.zeros(0))
        mean_full = np.concatenate([
            best[2].cpu().numpy(), np.asarray(init_units), cam_init_vec])
        std_full = np.concatenate([
            np.full(5, 0.1), np.full(len(search_names), 0.25),
            np.full(n_cam_dims, 0.1)])
        generations = max(0, int(cfg["generations"]) - 1)
        for _generation in range(generations):
            if time.monotonic() > deadline:
                break
            samples = np.clip(mean_full + std_full *
                              rng.standard_normal((population, dim)), 0, 1)
            samples[0] = np.concatenate([
                pose_unit.detach().cpu().numpy(), np.asarray(init_units),
                cam_init_vec])
            pose_t = torch.tensor(samples[:, :5], dtype=torch.float32, device=device)
            const_cols = 5 + len(search_names)
            units = [full_unit(samples[i, :5],
                               samples[i, 5:5 + len(search_names)])
                     for i in range(population)]
            if use_camera:
                cam_t = torch.stack([
                    full_cam(samples[i, const_cols:])
                    for i in range(population)])
                cam_t = cam_t.to(device=device)
            else:
                cam_t = None
            losses, ious = _evaluate_batch(program, bounds, units, pose_t,
                                           cameras, targets, resolution, config,
                                           base_scene, device,
                                           cam_units=cam_t, base_T=base_T,
                                           hinge_ctx=hinge_ctx)
            note_best(losses, ious, units, pose_t,
                      ([cam_t[i] for i in range(population)]
                       if use_camera else None))
            order = torch.argsort(losses)
            elites = samples[order[:keep].cpu().numpy()]
            mean_full = elites.mean(axis=0)
            std_full = elites.std(axis=0) + 1e-3
    return best


def _fd_delta(value: float, eps: float, already: float = 0.0) -> float:
    """Signed forward-difference delta keeping the coordinate inside [0, 1]."""
    # ``already`` is the magnitude of a previous (adaptive) step.
    magnitude = float(eps)
    if float(value) + magnitude <= 1.0:
        return magnitude
    if float(value) - magnitude >= 0.0:
        return -magnitude
    return -min(magnitude, float(value))


def _finite_difference_grad(program, bounds, unit, pose, active_unit,
                           active_pose, cameras, targets, resolution, config,
                           device, eps, *, adaptive: bool = False,
                           max_eps: float = 4.0e-2,
                           flat_threshold: float | None = None,
                           max_rounds: int = 2):
    """Deterministic forward-difference gradient of the total loss.

    The differentiable rasterizer's backward pass accumulates vertex gradients
    with CUDA atomics in a non-deterministic order (documented Phase 2/4 B8
    residual).  Its *forward* pass is bitwise deterministic for identical
    inputs, so this reference gradient perturbs each active normalized
    coordinate forward, evaluates the loss in one instanced rasterize batch and
    differentiates by the finite difference.  No backward kernel is called.

    Phase 6 P6 adaptive option: coordinates whose loss change is below
    ``flat_threshold`` (a flat/non-identifiable direction) are re-evaluated
    with a larger step (up to ``max_eps``); the step size is recorded with the
    entry so the gradient divides by the actual delta.  Deterministic because
    candidate order and retry rounds are fixed.
    """
    import torch

    n_unit = unit.numel()
    n_pose = pose.numel()

    def _scene_for(u, p):
        try:
            scene = _make_scene(program, bounds, u, p, device=device)
            if scene.world_verts().shape[0] != base_vertices:
                raise ValueError("topology changed")
            return scene, True
        except (ValueError, RuntimeError):
            return base_scene, False

    base_scene = _make_scene(program, bounds, unit, pose, device=device)
    base_vertices = base_scene.world_verts().shape[0]
    entries: list[dict[str, Any]] = []
    for index in active_unit:
        delta = _fd_delta(float(unit[index]), eps)
        entries.append({"kind": "unit", "index": int(index), "delta": delta,
                        "valid": True, "loss": None})
    for index in active_pose:
        delta = _fd_delta(float(pose[index]), eps)
        entries.append({"kind": "pose", "index": int(index), "delta": delta,
                        "valid": True, "loss": None})

    def _evaluate(entry_subset: list[dict[str, Any]], base_alpha=None):
        if not entry_subset:
            return base_alpha
        scenes = [base_scene]
        validity = [True]
        for entry in entry_subset:
            if entry["kind"] == "unit":
                u = unit.clone()
                u[entry["index"]] = u[entry["index"]] + entry["delta"]
                p = pose
            else:
                u = unit
                p = pose.clone()
                p[entry["index"]] = p[entry["index"]] + entry["delta"]
            scene, ok = _scene_for(u, p)
            scenes.append(scene)
            validity.append(ok)
        out = rasterize(scenes, cameras, resolution, device=device)
        batch_targets = resize_targets(targets, resolution, resolution,
                                       batch=len(scenes), device=device)
        losses_t = compute_losses(out, batch_targets, config)["total"]
        losses = losses_t.detach().cpu().tolist()
        for entry, ok, loss in zip(entry_subset, validity[1:], losses[1:]):
            entry["valid"] = bool(ok)
            entry["loss"] = float(loss)
        return out.alpha[0].detach(), losses_t[0].detach().clone()

    alpha0, loss0_t = _evaluate(entries)
    base_loss = float(loss0_t.detach().cpu())
    if adaptive and flat_threshold is None:
        flat_threshold = float(config.get("determinism", {}).get(
            "fd_flat_threshold", 1.0e-4))
    if adaptive:
        for round_index in range(max(0, int(max_rounds))):
            retry = []
            for entry in entries:
                if not entry["valid"] or entry["loss"] is None:
                    continue
                if abs(entry["loss"] - base_loss) >= float(flat_threshold):
                    continue
                magnitude = abs(entry["delta"]) * 4.0
                if magnitude <= abs(entry["delta"]) + 1e-12:
                    continue
                if magnitude > float(max_eps) + 1e-12:
                    continue
                value = float(unit[entry["index"]]) if entry["kind"] == "unit"                     else float(pose[entry["index"]])
                entry["delta"] = _fd_delta(value, magnitude)
                retry.append(entry)
            if not retry:
                break
            _evaluate(retry, alpha0)
    grad_unit = torch.zeros(n_unit, dtype=torch.float32, device=device)
    grad_pose = torch.zeros(n_pose, dtype=torch.float32, device=device)
    for entry in entries:
        if not entry["valid"] or entry["loss"] is None \
                or not math.isfinite(float(entry["loss"])):
            continue
        value = (float(entry["loss"]) - base_loss) / float(entry["delta"])
        if entry["kind"] == "unit":
            grad_unit[entry["index"]] = value
        else:
            grad_pose[entry["index"]] = value
    return base_loss, grad_unit, grad_pose, alpha0, loss0_t


def _adam(program, bounds, initial_unit, pose_unit, start_loss, start_iou,
          cameras, targets, resolution, config, base_scene, deadline, device,
          active_unit_indices=None, determinism=None,
          *, base_T: torch.Tensor | None = None,
          camera_units: torch.Tensor | None = None,
          camera_active: list[int] | None = None):
    """Projected Adam on normalized (theta-lo)/(hi-lo) coordinates.

    Stage 1 optimizes the pose only; stage 2 adds the constants (and, when
    enabled, the per-frame camera corrections in the same search, A.3.3).
    Direct normalized coordinates avoid the slow sigmoid tails (p2s_design).
    The returned state is the lowest-loss one; IoU is tracked for reporting.
    """
    cfg = config["gradient"]
    unit = initial_unit.detach().clone().to(device).requires_grad_(True)
    pose = pose_unit.detach().clone().to(device).requires_grad_(True)
    cam = None
    cam_inactive: list[int] = []
    if camera_units is not None and base_T is not None and camera_active:
        cam = camera_units.detach().clone().to(device).requires_grad_(True)
        active_set = set(int(i) for i in camera_active)
        cam_inactive = [i for i in range(cam.shape[0]) if i not in active_set]
    lr = float(cfg["learning_rate"])
    best_loss = float(start_loss)
    best = (unit.detach().clone(), pose.detach().clone(),
            cam.detach().clone() if cam is not None else None)
    best_iou = (float(start_iou), unit.detach().clone(),
                pose.detach().clone(),
                cam.detach().clone() if cam is not None else None)
    max_edge = float(config["admission"]["max_edge_growth_ratio"])
    target_batch = resize_targets(targets, resolution, resolution, batch=1,
                                  device=device)
    det = dict(determinism or {})
    fd_mode = str(det.get("mode", "analytic")) == "finite_difference"
    fd_eps = float(det.get("fd_eps", 1e-3))
    fd_adaptive = bool(det.get("fd_adaptive", False))
    fd_max_eps = float(det.get("fd_max_eps", 4.0e-2))
    fd_flat = det.get("fd_flat_threshold")
    ignore_deadline = bool(det.get("ignore_deadline", False))
    if active_unit_indices is None:
        active_unit_indices = list(range(initial_unit.numel()))
    total_steps = int(cfg["steps"])
    pose_steps = int(cfg.get("pose_steps", 100))
    phases = [("pose", pose_steps), ("all", max(0, total_steps - pose_steps))]
    for phase, n_steps in phases:
        if n_steps <= 0:
            continue
        unit.requires_grad_(phase == "all")
        pose.requires_grad_(True)
        if cam is not None:
            cam.requires_grad_(phase == "all")
        params = [pose]
        if phase == "all":
            params.append(unit)
            if cam is not None:
                params.append(cam)
        opt = torch.optim.Adam(params, lr=lr)
        scheduler = (torch.optim.lr_scheduler.CosineAnnealingLR(
            opt, T_max=max(n_steps, 1), eta_min=0.0)
            if bool(cfg.get("cosine", False)) else None)
        edge_every = max(1, int(cfg.get("edge_check_every", 1)))
        for _step in range(n_steps):
            if not ignore_deadline and time.monotonic() > deadline:
                break
            u = unit.clamp(0.0, 1.0)
            p = pose.clamp(0.0, 1.0)
            if fd_mode:
                if cam is not None:
                    raise FitError(
                        "camera corrections require the analytic gradient mode "
                        "(finite_difference determinism mode does not optimise "
                        "camera transforms)")
                active_pose = list(range(5))
                active_unit = (active_unit_indices if phase == "all" else [])
                loss_value, grad_unit, grad_pose, alpha0, _loss0 = \
                    _finite_difference_grad(
                        program, bounds, u, p, active_unit, active_pose,
                        cameras, targets, resolution, config, device, fd_eps,
                        adaptive=fd_adaptive, max_eps=fd_max_eps,
                        flat_threshold=(float(fd_flat)
                                        if fd_flat is not None else None))
                value = float(loss_value)
                if value < best_loss:
                    best_loss = value
                    best = (u.detach().clone(), p.detach().clone(), None)
                pred = alpha0[..., 0] > 0.5
                tgt = target_batch["object_mask"][0] > 0.5
                inter = (pred & tgt).sum(dim=(1, 2)).float()
                union = (pred | tgt).sum(dim=(1, 2)).float().clamp_min(1.0)
                step_iou = float((inter / union).mean())
                if step_iou > best_iou[0]:
                    best_iou = (step_iou, unit.detach().clone(),
                                pose.detach().clone(), None)
                prev_unit = unit.detach().clone()
                prev_pose = pose.detach().clone()
                opt.zero_grad()
                pose.grad = grad_pose.to(device=pose.device, dtype=pose.dtype)
                if phase == "all":
                    unit.grad = grad_unit.to(device=unit.device, dtype=unit.dtype)
                opt.step()
            else:
                try:
                    scene = _make_scene(program, bounds, u, p, device=device)
                except (ValueError, RuntimeError):
                    # A degenerate candidate (e.g. a section flipping its winding)
                    # is not reachable; hold the parameters for this step.
                    continue
                if cam is not None and phase == "all":
                    cam_T = corrected_transforms(base_T, cam.unsqueeze(0))
                    views_use = _views_with_camera_transforms(cameras, cam_T)
                else:
                    views_use = cameras
                out = rasterize([scene], views_use, resolution, device=device)
                loss = compute_losses(out, target_batch, config)["total"].mean()
                with torch.no_grad():
                    value = float(loss.detach())
                    if value < best_loss:
                        best_loss = value
                        best = (u.detach().clone(), p.detach().clone(),
                                cam.detach().clone()
                                if cam is not None else None)
                    pred = out.alpha[0, :, :, :, 0] > 0.5
                    tgt = target_batch["object_mask"][0] > 0.5
                    inter = (pred & tgt).sum(dim=(1, 2)).float()
                    union = (pred | tgt).sum(dim=(1, 2)).float().clamp_min(1.0)
                    step_iou = float((inter / union).mean())
                    if step_iou > best_iou[0]:
                        best_iou = (step_iou, unit.detach().clone(),
                                    pose.detach().clone(),
                                    cam.detach().clone()
                                    if cam is not None else None)
                opt.zero_grad()
                loss.backward()
                if cam is not None and cam.grad is not None:
                    for row in cam_inactive:
                        cam.grad[row] = 0.0
                prev_unit = unit.detach().clone()
                prev_pose = pose.detach().clone()
                prev_cam = cam.detach().clone() if cam is not None else None
                opt.step()
            if scheduler is not None:
                scheduler.step()
            with torch.no_grad():
                unit.clamp_(0.0, 1.0)
                pose.clamp_(0.0, 1.0)
                if cam is not None:
                    cam.clamp_(0.0, 1.0)
                    for row in cam_inactive:
                        cam[row].fill_(CAMERA_UNIT_IDENTITY)
            if edge_every > 1 and (_step + 1) % edge_every != 0:
                continue
            with torch.no_grad():
                scene_new = _make_scene(program, bounds, unit, pose,
                                        device=device)
                if (scene_new.world_verts().shape[0]
                        != base_scene.world_verts().shape[0]):
                    # A step can cross a topology threshold (e.g. a revolve
                    # radius reaching the axis); hold the previous state.
                    unit.copy_(prev_unit)
                    pose.copy_(prev_pose)
                    if cam is not None:
                        cam.copy_(prev_cam)
                    continue
                _raw_edge, norm = edge_growth(base_scene, scene_new)
                if not math.isfinite(norm) or norm > max_edge:
                    unit.copy_(prev_unit)
                    pose.copy_(prev_pose)
                    if cam is not None:
                        cam.copy_(prev_cam)
                    continue
    return best_loss, best, best_iou


def _line_search(program, bounds, search_names, search_ranges, unit, pose,
                 cameras, targets, resolution, config, base_scene, device):
    """Sweep each identifiable constant over 9 values, keeping the best IoU."""
    index = {name: i for i, name in enumerate(bounds)}
    best_unit = unit.clone()
    for name in search_names:
        lo, hi = search_ranges[name]
        idx = index[name]
        b = bounds[name]
        units = []
        for value in np.linspace(lo, hi, 9):
            candidate = best_unit.clone()
            candidate[idx] = ((float(value) - b.lo) / b.width
                              if b.width > 1e-12 else 0.0)
            units.append(candidate)
        poses = pose[None].expand(len(units), 5).contiguous()
        _losses, ious = _evaluate_batch(program, bounds, units, poses, cameras,
                                        targets, resolution, config, base_scene,
                                        device)
        best_unit = units[int(torch.argmax(ious))]
    return best_unit


def _per_view_iou(output, target_mask: torch.Tensor) -> list[float]:
    pred = (output.alpha[0, :, :, :, 0] > 0.5)
    tgt = target_mask > 0.5
    out = []
    for view in range(pred.shape[0]):
        inter = (pred[view] & tgt[view]).sum().item()
        union = (pred[view] | tgt[view]).sum().item()
        out.append(1.0 if union == 0 else inter / union)
    return out


def _admit(before, after, raw_edge, normalized_edge, values, bounds, rpy, xyz,
           config, *, camera_units=None):
    cfg = config["admission"]
    reasons = []
    if camera_units is not None and not corrections_in_bounds(camera_units):
        reasons.append("camera_out_of_bounds")
    mean_before = float(np.mean(before))
    mean_after = float(np.mean(after))
    if mean_after - mean_before < float(cfg["min_mean_iou_gain"]):
        reasons.append("mean_iou_gain")
    # Paper A.3.4 uses two different quantities: the *worst view before* (the
    # lowest-IoU view) may drop at most max_worst_view_drop, while the largest
    # drop across all views may be at most max_any_view_drop (p2s_design).
    worst_before = int(np.argmin(before))
    if after[worst_before] - before[worst_before] < -float(
            cfg["max_worst_view_drop"]):
        reasons.append("worst_view_drop")
    drops = [a - b for a, b in zip(after, before)]
    if min(drops) < -float(cfg["max_any_view_drop"]):
        reasons.append("any_view_drop")
    if normalized_edge > float(cfg["max_edge_growth_ratio"]):
        reasons.append("edge_growth")
    if not pose_in_bounds(rpy, xyz):
        reasons.append("pose_out_of_bounds")
    for name, b in bounds.items():
        # float32 normalized coordinates round at the bounds by a few e-9
        # (e.g. sand_art disc_r=hi+7.2e-9); use a width-relative tolerance.
        tol = max(1e-9, 1e-6 * float(b.width))
        if not (b.lo - tol <= float(values[name]) <= b.hi + tol):
            reasons.append(f"param_out_of_bounds:{name}")
    return len(reasons) == 0, reasons, {"mean_before": mean_before,
                                        "mean_after": mean_after,
                                        "iou_before": [float(v) for v in before],
                                        "iou_after": [float(v) for v in after],
                                        "edge_raw": raw_edge,
                                        "edge_normalized": normalized_edge}


def _parsimony(program, bounds, best_unit, initial_unit, pose_unit, cameras,
               score_targets, score_res, config, device, search_names,
               base_mean_iou):
    """Paper A.3.3 parsimony: revert constants that cost little silhouette.

    Each changed identifiable constant is reverted to its pre-fit value on its
    own; when the mean IoU drops by less than ``max_mean_iou_loss``, the revert
    is kept.  Evaluated at score resolution for a stable final decision.
    """
    cfg = dict(config.get("parsimony") or {})
    enabled = bool(cfg.get("enabled", True))
    threshold = float(cfg.get("max_mean_iou_loss", 0.002))
    payload: dict[str, Any] = {
        "enabled": enabled,
        "max_mean_iou_loss": threshold,
        "evaluated": 0,
        "reverted": 0,
        "losses": {},
        "reverted_constants": [],
    }
    if not enabled or not search_names:
        return payload, best_unit
    index = {name: i for i, name in enumerate(bounds)}
    losses: dict[str, float] = {}
    fitted_values: dict[str, float] = {}
    for name in search_names:
        idx = index[name]
        if abs(float(best_unit[idx]) - float(initial_unit[idx])) <= 1e-12:
            continue
        unit = best_unit.clone()
        unit[idx] = initial_unit[idx]
        try:
            scene = _make_scene(program, bounds, unit, pose_unit, device=device)
            out = rasterize([scene], cameras, score_res, device=device)
            candidate_iou = _mean_iou(out, score_targets)
        except (ValueError, RuntimeError):
            continue
        losses[name] = float(base_mean_iou - candidate_iou)
        fitted_values[name] = float(bounds[name].lo
                                    + bounds[name].width * float(best_unit[idx]))
    payload["evaluated"] = len(losses)
    payload["losses"] = losses
    reverted = select_parsimony_reverts(losses, threshold)
    for name in reverted:
        best_unit[index[name]] = initial_unit[index[name]]
    payload["reverted"] = len(reverted)
    payload["reverted_constants"] = [
        {"name": name, "fitted": fitted_values[name],
         "reverted_to": float(bounds[name].initial),
         "mean_iou_loss": losses[name]} for name in reverted
    ]
    return payload, best_unit


def _camera_parsimony(program, bounds, best_unit, best_pose, best_cam, base_T,
                      camera_active, cameras, score_targets, score_res, config,
                      device, base_mean_iou, *, max_mean_iou_loss: float = 0.002
                      ) -> tuple[dict[str, Any], torch.Tensor | None]:
    """Paper A.3.3 parsimony for camera corrections (revert cost < 0.002).

    A view's camera correction is reverted to the identity when removing it
    costs less than ``max_mean_iou_loss`` in mean silhouette IoU.
    """
    payload: dict[str, Any] = {
        "enabled": True,
        "max_mean_iou_loss": float(max_mean_iou_loss),
        "evaluated": 0,
        "reverted": 0,
        "losses": {},
        "reverted_views": [],
    }
    if best_cam is None or not camera_active:
        payload["enabled"] = False
        return payload, best_cam
    cur = best_cam.detach().clone()
    for index in camera_active:
        if float((cur[index] - CAMERA_UNIT_IDENTITY).abs().max()) <= 1e-9:
            continue
        candidate = cur.clone()
        candidate[index].fill_(CAMERA_UNIT_IDENTITY)
        try:
            scene = _make_scene(program, bounds, best_unit, best_pose,
                                device=device)
            with torch.no_grad():
                cam_T = corrected_transforms(base_T, candidate[None])
                views_use = _views_with_camera_transforms(cameras, cam_T)
                out = rasterize([scene], views_use, score_res, device=device)
            candidate_iou = _mean_iou(out, score_targets)
        except (ValueError, RuntimeError):
            continue
        loss = float(base_mean_iou - candidate_iou)
        name = str(cameras[index].get("name"))
        payload["losses"][name] = loss
        payload["evaluated"] += 1
        if loss < float(max_mean_iou_loss):
            cur = candidate
            payload["reverted"] += 1
            payload["reverted_views"].append(
                {"view": name, "mean_iou_loss": loss})
    return payload, cur


def _fit_program_impl(program_path: str | Path, evidence_dir: str | Path,
                out_path: str | Path, max_seconds: float = 30.0,
                seed: int = 0, config_path: str | Path = "configs/optimizer.yaml",
                device: str = "cuda", cameras_path: str | Path | None = None,
                initial_values: Mapping[str, float] | None = None,
                initial_pose: Mapping[str, Any] | None = None,
                quality_path: str | Path | None = None,
                camera_correction: bool | None = None,
                search_widening: bool | None = None,
                hinge_admission: bool | None = None
                ) -> dict[str, Any]:
    def _flag(env_name: str, explicit: bool | None) -> bool:
        if explicit is not None:
            return bool(explicit)
        return str(os.environ.get(env_name) or "").strip().lower() in (
            "1", "true", "yes", "on")

    config = _load_config(config_path)
    _merge_quality(config, _load_quality(quality_path))
    use_camera = (camera_correction_enabled() if camera_correction is None
                  else bool(camera_correction))
    widening_enabled = _flag("P2S_SEARCH_WIDENING", search_widening)
    hinge_enabled = _flag("P2S_ADMISSION_HINGE", hinge_admission)
    # Phase 16 P1: camera corrections join the same search when requested.
    # They are off by default so every Phase 1-15 caller stays bit-identical.
    config.setdefault("camera_correction", {})
    config["camera_correction"].setdefault("enabled", use_camera)
    program = TwinProgram(program_path)
    from p2s.dsl.twin.scene import run_program
    spec = run_program(program_path, None)
    bounds = all_bounds(program, float(config["bounds"]["relative_half_width"]),
                        float(config["bounds"]["absolute_half_width_m"]))
    evidence = Path(evidence_dir)
    cameras_file = Path(cameras_path) if cameras_path else evidence / "cameras.json"
    if not cameras_file.exists():
        cameras_file = evidence.parent / "cameras.json"
    if not cameras_file.exists():
        cameras_file = Path(program_path).resolve().parent / "cameras.json"
    cameras = json.loads(cameras_file.read_text(encoding="utf-8"))
    cameras["views"] = [{**v, "image_size": v.get(
        "image_size", cameras.get("resolution", [768, 768]))}
        for v in cameras["views"]]
    link_names = [link.name for link in spec.links]
    targets = load_targets(evidence, cameras["views"], link_names, device)

    get_context(device)
    start = time.monotonic()
    # The final score-resolution pass and admission take a few seconds; keep
    # them inside --max-seconds instead of overrunning it.
    reserve = float(config.get("time_reserve_s", 4.0))
    determinism = dict(config.get("determinism") or {})
    deadline = start + float(max_seconds) - reserve
    if bool(determinism.get("ignore_deadline", False)):
        deadline = float("inf")
    timings: dict[str, float] = {}
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)

    initial_unit = _unit_initial(bounds, initial_values).to(device)
    if initial_pose is not None:
        from p2s.optimizer.params import pose_to_unit
        pose_unit = pose_to_unit(initial_pose.get("rpy", (0, 0, 0)),
                                 initial_pose.get("xyz", (0, 0, 0))).to(device)
    else:
        pose_unit = torch.full((5,), 0.5, dtype=torch.float32, device=device)
    base_scene = _make_scene(program, bounds, initial_unit, pose_unit,
                             device=device)
    search_res = int(config["raster"]["search_resolution"])
    score_res = int(config["raster"]["score_resolution"])

    ident_cfg = config["identifiability"]
    identifiability, search_ranges = _identifiability(
        program, bounds, initial_unit, pose_unit, cameras["views"], targets,
        search_res, config, int(ident_cfg["min_changed_pixels"]),
        float(ident_cfg["step_fraction"]),
        float(ident_cfg.get("min_mean_iou_change", 0.01)),
        float(ident_cfg.get("min_depth_loss_change", 0.01)), device,
        direction_mode=str(ident_cfg.get("direction_mode", "per_view")))
    search_names = [name for name, info in identifiability.items()
                    if info["identifiable"]]
    timings["identifiability_s"] = round(time.monotonic() - start, 3)

    # Phase 16 P1: per-frame camera correction state (identity units when off).
    camera_views = cameras["views"]
    n_camera_views = len(camera_views)
    base_T = None
    camera_identifiability: dict[str, Any] = {}
    camera_active: list[int] = []
    if use_camera:
        base_T = torch.tensor(
            np.stack([np.asarray(v["T_world_to_cam"], dtype=np.float32)[:3, :4]
                      for v in camera_views]),
            dtype=torch.float32, device=device)
        camera_identifiability = _identify_camera_views(
            program, bounds, initial_unit, pose_unit, camera_views, base_T,
            targets, search_res, config, int(ident_cfg["min_changed_pixels"]),
            float(ident_cfg["step_fraction"]), device)
        camera_active = [
            index for index, view in enumerate(camera_views)
            if camera_identifiability[str(view["name"])]["identifiable"]]

    # Phase 16 P2: hinge-priced admission clauses in the CEM objective.
    hinge_ctx: dict[str, Any] | None = None
    from p2s.optimizer.hinge import (clause_thresholds,
                                     hinge_objective_record)
    hinge_record = hinge_objective_record(False)
    if hinge_enabled:
        base_targets_h = resize_targets(targets, search_res, search_res,
                                        batch=1, device=device)
        out_init_h = rasterize([base_scene], camera_views, search_res,
                               device=device)
        iou_before_h = torch.tensor(
            _per_view_iou(out_init_h, base_targets_h["object_mask"][0]),
            dtype=torch.float32)
        thresholds_h = clause_thresholds(config)
        hinge_ctx = {"iou_before": iou_before_h, "thresholds": thresholds_h}
        hinge_record = hinge_objective_record(True, thresholds_h)

    cem_result = _cem(
        program, bounds, search_names, search_ranges, pose_unit, initial_unit,
        camera_views, targets, search_res, config, base_scene, rng,
        deadline, device, base_T=base_T, camera_active=camera_active,
        hinge_ctx=hinge_ctx)
    cem_loss, cem_unit, cem_pose, cem_iou = cem_result[:4]
    cem_cam = cem_result[4] if len(cem_result) > 4 else None
    timings["cem_s"] = round(time.monotonic() - start
                             - timings["identifiability_s"], 3)
    bound_index = {name: index for index, name in enumerate(bounds)}
    active_unit_indices = [bound_index[name] for name in search_names
                           if name in bound_index]
    if str(determinism.get("fd_active", "identifiable")) == "all":
        active_unit_indices = list(range(len(bounds)))
    grad_loss, grad_state, adam_iou = _adam(
        program, bounds, cem_unit, cem_pose, cem_loss, cem_iou,
        camera_views, targets, search_res, config, base_scene, deadline,
        device, active_unit_indices=active_unit_indices,
        determinism=determinism, base_T=base_T,
        camera_units=cem_cam if use_camera else None,
        camera_active=camera_active if use_camera else None)
    best_unit, best_pose = grad_state[0], grad_state[1]
    best_cam = grad_state[2] if len(grad_state) > 2 else None
    timings["adam_s"] = round(time.monotonic() - start
                              - timings["identifiability_s"]
                              - timings["cem_s"], 3)

    # Phase 16 P2: A.3.3 search-range widening rounds.
    # A constant ending within 2% of an end of its searched range receives one
    # widened interval in the next round (twice the span, centered on the
    # bound it reached, never changing sign).  Constants still at a bound
    # after the last round get one more round re-centered at their value.
    widen_cfg = dict(config.get("widening") or {})
    widening_record: dict[str, Any] = {
        "enabled": bool(widening_enabled),
        "max_rounds": int(widen_cfg.get("max_rounds", 3)),
        "end_band_fraction": float(widen_cfg.get("end_band_fraction", 0.02)),
        "span_multiplier": float(widen_cfg.get("span_multiplier", 2.0)),
        "applied": False,
        "rounds": 1,
        "constants": [],
    }

    def _run_search_round(bounds_cur, ranges_cur, init_unit_cur, pose_start,
                          cam_start, unit_start=None):
        res = _cem(
            program, bounds_cur, search_names, ranges_cur, pose_start,
            unit_start if unit_start is not None else init_unit_cur,
            camera_views, targets, search_res, config,
            base_scene, rng, deadline, device, base_T=base_T,
            camera_active=camera_active, hinge_ctx=hinge_ctx,
            camera_start=cam_start)
        c_loss, c_unit, c_pose, c_iou = res[:4]
        c_cam = res[4] if len(res) > 4 else None
        g_loss, g_state, g_iou = _adam(
            program, bounds_cur, c_unit, c_pose, c_loss, c_iou, camera_views,
            targets, search_res, config, base_scene, deadline, device,
            active_unit_indices=active_unit_indices,
            determinism=determinism, base_T=base_T,
            camera_units=c_cam if use_camera else None,
            camera_active=camera_active if use_camera else None)
        return (g_loss, g_state[0], g_state[1],
                g_state[2] if len(g_state) > 2 else None, c_loss, g_iou)

    if widening_enabled and search_names and time.monotonic() < deadline:
        max_rounds = int(widen_cfg.get("max_rounds", 3))
        end_band = float(widen_cfg.get("end_band_fraction", 0.02))
        span_mult = float(widen_cfg.get("span_multiplier", 2.0))
        bounds_eff = dict(bounds)
        init_unit_eff = initial_unit.clone()
        ranges_cur = {key: list(value) for key, value in search_ranges.items()}
        widened_done = 0

        def _values_in(bounds_map, unit_t):
            out = {}
            for name in search_names:
                if name not in bound_index:
                    continue
                b = bounds_map[name]
                out[name] = float(b.lo + b.width * float(unit_t[bound_index[name]]))
            return out

        while widened_done < max_rounds and time.monotonic() < deadline:
            cur_values = _values_in(bounds_eff, best_unit)
            updates = []
            for name in search_names:
                if name not in ranges_cur or name not in bound_index:
                    continue
                lo, hi = ranges_cur[name]
                span = hi - lo
                if span <= 1e-12:
                    continue
                value = cur_values[name]
                hit = bound_hit(lo, hi, value, end_band)
                if hit is None:
                    continue
                new_lo, new_hi = widen_interval(lo, hi, hit, span_mult)
                updates.append((name, hit, [lo, hi], [new_lo, new_hi], value))
            if not updates:
                break
            for name, hit, old_range, new_range, _value in updates:
                old_b = bounds_eff[name]
                new_b = ParamBounds(name, old_b.initial,
                                    min(old_b.lo, new_range[0]),
                                    max(old_b.hi, new_range[1]),
                                    old_b.declared)
                bounds_eff[name] = new_b
                ranges_cur[name] = list(new_range)
                idx = bound_index[name]
                init_unit_eff[idx] = (
                    (old_b.initial - new_b.lo) / new_b.width
                    if new_b.width > 1e-12 else 0.5)
                widening_record["constants"].append({
                    "name": name, "old_range": old_range,
                    "new_range": list(new_range), "bound_hit": hit,
                    "round": widened_done + 2,
                })
            start_unit = init_unit_eff.clone()
            for name in search_names:
                if name not in bound_index:
                    continue
                b = bounds_eff[name]
                idx = bound_index[name]
                phys = cur_values[name]
                start_unit[idx] = min(1.0, max(
                    0.0, (phys - b.lo) / b.width if b.width > 1e-12 else 0.5))
            cam_start = (best_cam.detach().clone()
                         if (use_camera and best_cam is not None)
                         else (_identity_cam_units(n_camera_views, device=device)
                               if use_camera else None))
            (grad_loss, best_unit, best_pose, best_cam, cem_loss,
             adam_iou) = _run_search_round(
                bounds_eff, ranges_cur, init_unit_eff,
                best_pose.detach().clone(), cam_start,
                unit_start=start_unit)
            widening_record["applied"] = True
            widening_record["rounds"] += 1
            widened_done += 1

        # Constants still at a bound after the last round: one more round
        # re-centered at their value.
        if widened_done >= max_rounds and time.monotonic() < deadline:
            cur_values = _values_in(bounds_eff, best_unit)
            recenter = []
            for name in search_names:
                if name not in ranges_cur or name not in bound_index:
                    continue
                lo, hi = ranges_cur[name]
                span = hi - lo
                if span <= 1e-12:
                    continue
                value = cur_values[name]
                hit = bound_hit(lo, hi, value, end_band)
                if hit is None:
                    continue
                new_lo, new_hi = recenter_interval(lo, hi, value, span_mult)
                recenter.append((name, hit, [lo, hi], [new_lo, new_hi], value))
            if recenter:
                for name, hit, old_range, new_range, _value in recenter:
                    old_b = bounds_eff[name]
                    new_b = ParamBounds(name, old_b.initial,
                                        min(old_b.lo, new_range[0]),
                                        max(old_b.hi, new_range[1]),
                                        old_b.declared)
                    bounds_eff[name] = new_b
                    ranges_cur[name] = list(new_range)
                    idx = bound_index[name]
                    init_unit_eff[idx] = (
                        (old_b.initial - new_b.lo) / new_b.width
                        if new_b.width > 1e-12 else 0.5)
                    widening_record["constants"].append({
                        "name": name, "old_range": old_range,
                        "new_range": list(new_range), "bound_hit": hit,
                        "round": widened_done + 2, "recentered": True,
                    })
                start_unit = init_unit_eff.clone()
                for name in search_names:
                    if name not in bound_index:
                        continue
                    b = bounds_eff[name]
                    idx = bound_index[name]
                    phys = cur_values[name]
                    start_unit[idx] = min(1.0, max(
                        0.0, (phys - b.lo) / b.width if b.width > 1e-12 else 0.5))
                cam_start = (best_cam.detach().clone()
                             if (use_camera and best_cam is not None)
                             else (_identity_cam_units(n_camera_views,
                                                       device=device)
                                   if use_camera else None))
                (grad_loss, best_unit, best_pose, best_cam, cem_loss,
                 adam_iou) = _run_search_round(
                    bounds_eff, ranges_cur, init_unit_eff,
                    best_pose.detach().clone(), cam_start,
                    unit_start=start_unit)
                widening_record["applied"] = True
                widening_record["rounds"] += 1
                widening_record["recentered_round"] = True
        bounds = bounds_eff
        initial_unit = init_unit_eff
        search_ranges = ranges_cur
        timings["widening_s"] = round(time.monotonic() - start, 3)
    # Per-constant line search (paper A.3.3 one-direction-at-a-time idea).
    # Opt-in: on the dev set it improved silhouettes but reduced exact
    # parameter recovery (3/20 -> 1/20), so it is off by default.
    if use_camera:
        cam_units_final = (best_cam.detach().clone() if best_cam is not None
                           else _identity_cam_units(n_camera_views, device=device))
    else:
        cam_units_final = None

    def _static_views(cam_u):
        if cam_u is None or base_T is None:
            return camera_views
        with torch.no_grad():
            cam_T = corrected_transforms(base_T, cam_u[None])
            return _views_with_camera_transforms(camera_views, cam_T)

    views_final = _static_views(cam_units_final)
    if bool(config.get("gradient", {}).get("line_search", False)):
        sweep = list(search_names)
        top_k = int(config.get("gradient", {}).get("line_search_top_k", 0))
        if top_k > 0 and len(sweep) > top_k:
            # Most sensitive constants first: the sweep is O(9) per constant,
            # so the budget only allows the strongest ones (p2s_design).
            def _sensitivity(name):
                info = identifiability[name]
                return max(info.get("delta_mean_iou", {"": 0}).values() or [0]) \
                    + max(info.get("delta_depth_loss", {"": 0}).values() or [0])
            sweep = sorted(sweep, key=_sensitivity, reverse=True)[:top_k]
        best_unit = _line_search(
            program, bounds, sweep, search_ranges, best_unit, best_pose,
            views_final, targets, search_res, config, base_scene, device)

    values = {name: float(b.lo + b.width * best_unit[i])
              for i, (name, b) in enumerate(bounds.items())}
    scene_final = _make_scene(program, bounds, best_unit, best_pose, device=device)
    xyz, rpy = pose_from_unit(best_pose)

    # Admission at score resolution.
    score_targets = resize_targets(targets, score_res, score_res, batch=1,
                                   device=device)
    out_before = rasterize([base_scene], camera_views, score_res, device=device)
    out_after = rasterize([scene_final], views_final, score_res, device=device)
    before_iou = _per_view_iou(out_before, score_targets["object_mask"][0])
    after_iou = _per_view_iou(out_after, score_targets["object_mask"][0])
    raw_edge, norm_edge = edge_growth(base_scene, scene_final)
    admitted, reasons, diag = _admit(
        before_iou, after_iou, raw_edge, norm_edge, values, bounds, rpy, xyz,
        config,
        camera_units=(cam_units_final if use_camera else None))

    from p2s.optimizer.score import framed_iou as _framed
    target_masks = [(score_targets["object_mask"][0, i] > 0.5).cpu().numpy()
                    for i in range(len(cameras["views"]))]

    def score_state(output):
        pred = [(output.alpha[0, i, :, :, 0] > 0.5).cpu().numpy()
                for i in range(len(cameras["views"]))]
        return _framed(pred, target_masks)

    candidate_framed, candidate_mean = score_state(out_after)
    candidate_values = dict(values)
    kept_initial = not admitted
    parsimony_cfg = dict(config.get("parsimony") or {})
    parsimony_payload: dict[str, Any] = {
        "enabled": bool(parsimony_cfg.get("enabled", True)),
        "max_mean_iou_loss": float(parsimony_cfg.get("max_mean_iou_loss", 0.002)),
        "evaluated": 0, "reverted": 0, "losses": {},
        "reverted_constants": [],
    }
    camera_parsimony_payload: dict[str, Any] = {
        "enabled": False, "max_mean_iou_loss": float(
            parsimony_cfg.get("max_mean_iou_loss", 0.002)),
        "evaluated": 0, "reverted": 0, "losses": {},
        "reverted_views": []}
    if kept_initial:
        # P7 step 6: a rejected fit keeps the original state.
        values = {name: float(b.lo + b.width * float(initial_unit[i]))
                  for i, (name, b) in enumerate(bounds.items())}
        xyz, rpy = pose_from_unit(pose_unit)
        after_iou = list(before_iou)
        framed, average = score_state(out_before)
        losses = compute_losses(out_before, score_targets, config)
        parsimony_payload["skipped"] = "kept_initial"
        if use_camera:
            cam_units_final = _identity_cam_units(n_camera_views, device=device)
            views_final = _static_views(cam_units_final)
            camera_parsimony_payload["skipped"] = "kept_initial"
    else:
        framed, average = candidate_framed, candidate_mean
        losses = compute_losses(out_after, score_targets, config)
        # Paper A.3.3: revert constants whose removal is silhouette-free.
        base_mean_iou = _mean_iou(out_after, score_targets)
        parsimony_payload, best_unit = _parsimony(
            program, bounds, best_unit, initial_unit, best_pose,
            views_final, score_targets, score_res, config, device,
            search_names, base_mean_iou)
        if parsimony_payload["reverted"]:
            values = {name: float(b.lo + b.width * float(best_unit[i]))
                      for i, (name, b) in enumerate(bounds.items())}
            scene_final = _make_scene(program, bounds, best_unit, best_pose,
                                      device=device)
            out_after = rasterize([scene_final], views_final, score_res,
                                  device=device)
            after_iou = _per_view_iou(out_after,
                                      score_targets["object_mask"][0])
            framed, average = score_state(out_after)
            losses = compute_losses(out_after, score_targets, config)
            timings["parsimony_s"] = round(time.monotonic() - start, 3)
        # Phase 16 P1: camera corrections must also pass parsimony.
        if use_camera and cam_units_final is not None:
            cam_base_mean_iou = _mean_iou(out_after, score_targets)
            camera_parsimony_payload, cam_units_final = _camera_parsimony(
                program, bounds, best_unit, best_pose, cam_units_final,
                base_T, camera_active, camera_views, score_targets, score_res,
                config, device, cam_base_mean_iou,
                max_mean_iou_loss=float(
                    parsimony_cfg.get("max_mean_iou_loss", 0.002)))
            if camera_parsimony_payload.get("reverted"):
                views_final = _static_views(cam_units_final)
                out_after = rasterize([scene_final], views_final, score_res,
                                      device=device)
                after_iou = _per_view_iou(out_after,
                                          score_targets["object_mask"][0])
                framed, average = score_state(out_after)
                losses = compute_losses(out_after, score_targets, config)
                timings["camera_parsimony_s"] = round(
                    time.monotonic() - start, 3)

    # Phase 16 P1 camera-correction record (identity when disabled).
    camera_per_view: dict[str, Any] = {}
    reverted_views = {item.get("view") for item in
                      camera_parsimony_payload.get("reverted_views") or []}
    any_camera_correction = False
    for index, view in enumerate(camera_views):
        name = str(view["name"])
        ident = camera_identifiability.get(name) or {}
        entry = {
            "identifiable": bool(ident.get("identifiable", False)),
            "changed_pixels": ident.get("changed_pixels"),
            "parsimony_reverted": name in reverted_views,
        }
        if use_camera and cam_units_final is not None:
            unit = [float(v) for v in cam_units_final[index].detach().cpu().tolist()]
            rpy_c, trans_c = corrections_from_units(
                torch.tensor([[unit]], dtype=torch.float64))
            entry["unit"] = unit
            entry["rpy_deg"] = [math.degrees(float(v)) for v in rpy_c[0, 0]]
            entry["translation_m"] = [float(v) for v in trans_c[0, 0]]
            if max(abs(float(v) - CAMERA_UNIT_IDENTITY) for v in unit) > 1e-9:
                any_camera_correction = True
        camera_per_view[name] = entry
    result = {
        "program": str(program_path),
        "evidence": str(evidence),
        "evidence_kind": targets["kind"],
        "seed": int(seed),
        "parameters": values,
        "bounds": {name: [b.lo, b.hi] for name, b in bounds.items()},
        "search_ranges": search_ranges,
        "identifiable": identifiability,
        "pose": {"rpy": rpy.detach().cpu().tolist(),
                 "xyz": xyz.detach().cpu().tolist()},
        "iou_per_view": after_iou,
        "iou_before": before_iou,
        "mean_iou": average,
        "framed_iou": framed,
        "losses": {k: float(v.detach().mean()) for k, v in losses.items()},
        "candidate_framed_iou": candidate_framed,
        "candidate_mean_iou": candidate_mean,
        "candidate_parameters": candidate_values,
        "kept_initial": kept_initial,
        "parsimony": parsimony_payload,
        "reverted_constants": parsimony_payload.get("reverted_constants", []),
        "search_widening": widening_record,
        "hinge_objective": hinge_record,
        "camera_correction": {
            "enabled": bool(use_camera),
            "bounds": {"rotation_deg": CAMERA_ROT_DEG,
                       "translation_m": CAMERA_TRANS_M},
            "active_views": [str(camera_views[i]["name"])
                             for i in camera_active],
            "per_view": camera_per_view,
            "identifiability": camera_identifiability,
            "parsimony": camera_parsimony_payload,
            "fully_reverted": bool(use_camera and not any_camera_correction),
        },
        "duration_s": round(time.monotonic() - start, 3),
        "admitted": admitted,
        "rejection_reasons": reasons,
        "admission": diag,
        "search_loss": grad_loss,
        "cem_loss": cem_loss,
        "adam_best_mean_iou": adam_iou[0],
        "timings": timings,
        "determinism": {
            "mode": str(determinism.get("mode", "analytic")),
            "fd_eps": determinism.get("fd_eps"),
            "fd_active": determinism.get("fd_active", "identifiable"),
            "fd_adaptive": bool(determinism.get("fd_adaptive", False)),
            "fd_max_eps": determinism.get("fd_max_eps"),
            "ignore_deadline": bool(determinism.get("ignore_deadline", False)),
            "active_unit_indices": active_unit_indices,
        },
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def fit_program(program_path: str | Path, evidence_dir: str | Path,
                out_path: str | Path, max_seconds: float = 30.0,
                seed: int = 0, config_path: str | Path = "configs/optimizer.yaml",
                device: str = "cuda", cameras_path: str | Path | None = None,
                initial_values: Mapping[str, float] | None = None,
                initial_pose: Mapping[str, Any] | None = None,
                quality_path: str | Path | None = None,
                pose_base_xy: tuple[float, float] | None = None,
                camera_correction: bool | None = None,
                search_widening: bool | None = None,
                hinge_admission: bool | None = None
                ) -> dict[str, Any]:
    """Fit constants and 5D pose; honour measured initial pose placement.

    Phase 7 P5 fix: `initial_pose.xyz[2]` is the measured world placement
    offset (real-photo adapted frame z is camera-forward depth ~0.8-1.0 m).
    Phase 8: optional ``pose_base_xy`` centres the searched 2-D lateral pose
    on the measured world x/y (scene-scale placement); when omitted the
    Phase 1-7 behaviour (base (0,0), z offset only) is bit-identical.
    """
    from p2s.optimizer.params import POSE_XY_BASE

    z_offset = 0.0
    if initial_pose is not None:
        xyz0 = list(initial_pose.get("xyz", (0.0, 0.0, 0.0)))
        if len(xyz0) >= 3:
            z_offset = float(xyz0[2])
    token_z = POSE_Z_OFFSET.set(z_offset)
    token_xy = POSE_XY_BASE.set(tuple(pose_base_xy) if pose_base_xy else (0.0, 0.0))
    try:
        result = _fit_program_impl(
            program_path, evidence_dir, out_path, max_seconds=max_seconds,
            seed=seed, config_path=config_path, device=device,
            cameras_path=cameras_path, initial_values=initial_values,
            initial_pose=initial_pose, quality_path=quality_path,
            camera_correction=camera_correction,
            search_widening=search_widening,
            hinge_admission=hinge_admission)
        if isinstance(result, dict):
            result["pose_z_offset"] = z_offset
            result.setdefault("determinism", {})["pose_z_offset"] = z_offset
            if pose_base_xy:
                result.setdefault("determinism", {})["pose_base_xy"] = list(pose_base_xy)
        return result
    finally:
        POSE_Z_OFFSET.reset(token_z)
        POSE_XY_BASE.reset(token_xy)
