"""Cross-view scale alignment (P5 step 4, paper A.5).

Each view gets one positive scale ``s_j``.  With cameras known and metric
positions, the global scale is fixed by the camera baselines; only per-view
model bias remains.  We fit ``log s_j`` by least squares over pairwise
reprojection ratios, using object-mask pixels only.

Simplifications from the plan: no per-view translation, a fixed 10% log-ratio
truncation instead of annealing, and SAM 3 object masks.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

TRUNCATION = 0.1
MAX_SAMPLES = 3000


def _backproject(u, v, depth, k):
    fx, fy, cx, cy = k[0, 0], k[1, 1], k[0, 2], k[1, 2]
    x = (u - cx) * depth / fx
    y = (v - cy) * depth / fy
    return np.stack([x, y, depth], axis=-1)


def _pair_ratios(j: dict[str, Any], k: dict[str, Any],
                 depth_j: np.ndarray, depth_k: np.ndarray,
                 mask_j: np.ndarray, mask_k: np.ndarray,
                 rng: np.random.Generator) -> tuple[float, int]:
    ys, xs = np.nonzero(mask_j & np.isfinite(depth_j) & (depth_j > 1e-6))
    if len(xs) == 0:
        return float("nan"), 0
    if len(xs) > MAX_SAMPLES:
        pick = rng.choice(len(xs), size=MAX_SAMPLES, replace=False)
        xs, ys = xs[pick], ys[pick]
    kj = np.asarray(j["K"], dtype=float)
    kj_t = np.asarray(j["T_world_to_cam"], dtype=float)
    kk = np.asarray(k["K"], dtype=float)
    kk_t = np.asarray(k["T_world_to_cam"], dtype=float)
    points_cam = _backproject(xs + 0.5, ys + 0.5, depth_j[ys, xs], kj)
    world = (points_cam - kj_t[:3, 3]) @ kj_t[:3, :3]  # R^T (p - t)
    cam_k = world @ kk_t[:3, :3].T + kk_t[:3, 3]
    z = cam_k[:, 2]
    valid = z > 1e-6
    if not valid.any():
        return float("nan"), 0
    uk = kk[0, 0] * cam_k[:, 0] / z + kk[0, 2]
    vk = kk[1, 1] * cam_k[:, 1] / z + kk[1, 2]
    ui = np.rint(uk).astype(int)
    vi = np.rint(vk).astype(int)
    h, w = depth_k.shape
    ok = valid & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
    if not ok.any():
        return float("nan"), 0
    ui, vi, zok = ui[ok], vi[ok], z[ok]
    sampled = depth_k[vi, ui]
    ok2 = mask_k[vi, ui] & np.isfinite(sampled) & (sampled > 1e-6)
    if not ok2.any():
        return float("nan"), 0
    ratio = sampled[ok2] / zok[ok2]
    ok3 = np.isfinite(ratio) & (ratio > 0)
    if not ok3.any():
        return float("nan"), 0
    logs = np.log(np.clip(ratio[ok3], 1e-6, 1e6))
    # r = s_k / s_j; keep the central 90% and apply the 10% truncation.
    keep = np.abs(logs - np.median(logs)) <= math.log1p(TRUNCATION)
    keep &= np.abs(logs) <= math.log1p(10 * TRUNCATION)
    if not keep.any():
        return float("nan"), 0
    return float(np.median(logs[keep])), int(keep.sum())


def align_scales(depths: dict[str, np.ndarray], views: list[dict[str, Any]],
                 masks: dict[str, np.ndarray],
                 seed: int = 0) -> dict[str, Any]:
    names = [v["name"] for v in views]
    index = {name: i for i, name in enumerate(names)}
    by_name = {v["name"]: v for v in views}
    rng = np.random.default_rng(seed)
    equations = []
    diagnostics = {}
    for a in range(len(names)):
        for b in range(a + 1, len(names)):
            na, nb = names[a], names[b]
            logs, count = _pair_ratios(by_name[na], by_name[nb], depths[na],
                                       depths[nb], masks[na], masks[nb], rng)
            diagnostics[f"{na}->{nb}"] = {"log_ratio": logs, "samples": count}
            if count > 0 and np.isfinite(logs):
                # ratio = raw_b / z_pred = s_a / s_b, so
                # log s_b - log s_a = -logs.
                equations.append((b, a, -logs, count))

    # Least squares with log s_0 = 0 fixed.
    if equations:
        rows, rhs, weights = [], [], []
        for b, a, value, count in equations:
            row = np.zeros(len(names))
            row[b] += 1.0
            row[a] -= 1.0
            rows.append(row)
            rhs.append(value)
            weights.append(math.sqrt(count))
        rows.append(np.eye(len(names))[0])
        rhs.append(0.0)
        weights.append(1e6)  # pin view 0
        m = np.asarray(rows) * np.asarray(weights)[:, None]
        y = np.asarray(rhs) * np.asarray(weights)
        log_scales, *_ = np.linalg.lstsq(m, y, rcond=None)
    else:
        log_scales = np.zeros(len(names))
    scales = {name: float(math.exp(log_scales[index[name]])) for name in names}
    return {"scales": scales, "log_scales": {n: float(log_scales[index[n]])
                                             for n in names},
            "pairs": diagnostics}
