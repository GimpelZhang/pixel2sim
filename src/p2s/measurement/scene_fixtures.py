"""Phase 6 P1: calibrated scene-fixture measurement and placement.

The five RoboCasa scene inputs are rendered RGB + calibrated cameras + MoGe
depth.  This module measures every non-free plan fixture from those inputs
without model calls or ground truth:

1. **Metric depth calibration** - the injected pure-colour free objects are
   known 3D anchors in the input package (``free_objects.json``).  For each
   view whose free-object colour component sits at the projected anchor, the
   per-view metric depth scale is ``z_true / median(raw_depth)``.  Views
   without a visible free object inherit the median calibrated scale.
2. **Vertical face runs** - depth normals (oriented toward the camera) select
   axis-aligned vertical faces; clustering by plane coordinate, height band
   (base/upper) and a tangent occupancy profile yields wall furniture runs.
   Wall planes themselves (same plane in both bands) are excluded.
3. **Prior-constrained placement** - runs are split at support dips, tiled
   into cabinet-width copies using ``copy_pose.row_initial_poses``, and boxes
   are completed with category depth/height priors and wall/floor/counter
   constraints from ``configs/fixture_priors.yaml``.
4. **Plan assignment** - plan names are classified into base wall cabinets,
   island cabinets and upper cabinets; the highest-support non-overlapping
   tiles are assigned per class.  Entries without a measured tile receive a
   prior box (untrusted fallback) so every planned fixture is represented.

The ``legacy`` mode reproduces the Phase 5 background fallback (whole-view
depth percentile clamped by the old SIZE_CAPS table) for the before/after
comparison on the new inputs.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
from scipy import ndimage

from p2s.measurement.fixture_priors import category_prior, load_fixture_priors
from p2s.scene.copy_pose import Pose, row_initial_poses

TILE_WIDTH_M = 1.0
WALL_ATTACHED_MAX_M = 1.5
BASE_HEIGHT_M = 0.89
UPPER_HEIGHT_M = 0.92
MISSING_SCALE_FALLBACK = 1.0
PROFILE_BIN_M = 0.03
VALLEY_FRACTION = 0.18
VALLEY_RATIO = 0.35
SPLIT_MIN_LEN_M = 0.22

# Phase 5 background caps retained only for the legacy before comparison.
LEGACY_SIZE_CAPS = {
    "refrigerator": (0.95, 0.85, 2.05),
    "dishwasher": (0.90, 0.70, 0.90),
    "oven": (0.80, 0.70, 0.90),
    "microwave": (0.65, 0.55, 0.50),
    "toaster": (0.40, 0.30, 0.30),
    "hamper": (0.75, 0.65, 0.90),
    "rack": (0.80, 0.60, 0.60),
    "cabinet": (1.20, 0.65, 0.90),
    "drawer": (1.20, 0.65, 0.90),
    "organizer": (0.80, 0.65, 0.90),
    "storage": (1.20, 0.65, 0.90),
}


# --------------------------------------------------------------------------
# metric calibration from free-object anchors
# --------------------------------------------------------------------------

def _free_color_mask(image: np.ndarray, color: str) -> np.ndarray:
    rgb = np.asarray(image, dtype=np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if color == "green":
        return (g > 80) & (g > 1.4 * np.maximum(r, b))
    return (b > 80) & (b > 1.4 * np.maximum(r, g))


def calibrate_depth_from_free_objects(scene_input: str | Path,
                                      cameras: Mapping[str, Any],
                                      *, tolerance_px: float = 18.0,
                                      loose_color_fallback: bool = False
                                      ) -> dict[str, Any]:
    """Return per-view metric depth correction factors and diagnostics."""
    from PIL import Image

    scene_input = Path(scene_input)
    free_path = scene_input / "free_objects.json"
    anchors = []
    if free_path.exists():
        try:
            payload = json.loads(free_path.read_text(encoding="utf-8"))
        except ValueError:
            payload = {}
        for item in payload.get("free_objects") or []:
            anchors.append(item)
    scales: dict[str, float] = {}
    details: dict[str, Any] = {}
    if anchors:
        for view in cameras.get("views") or []:
            name = str(view["name"])
            image_path = scene_input / "rgb" / f"{name}.png"
            if not image_path.exists():
                continue
            depth_path = scene_input / "depth" / f"{name}.npy"
            if not depth_path.exists():
                continue
            k = np.asarray(view["K"], dtype=float)
            t = np.asarray(view["T_world_to_cam"], dtype=float)
            depth = np.load(depth_path).astype(np.float64)
            image = np.asarray(Image.open(image_path).convert("RGB"))
            candidates = []
            for item in anchors:
                pos = np.asarray(item.get("pos"), dtype=float)
                color = str(item.get("color") or "")
                if pos.shape != (3,) or color not in ("green", "blue"):
                    continue
                pc = t[:3, :3] @ pos + t[:3, 3]
                if pc[2] <= 0.05:
                    continue
                u = k[0, 0] * pc[0] / pc[2] + k[0, 2]
                v = k[1, 1] * pc[1] / pc[2] + k[1, 2]
                mask = _free_color_mask(image, color)
                labels, count = ndimage.label(mask)
                best = None
                nearest = None
                for label in range(1, count + 1):
                    ys, xs = np.nonzero(labels == label)
                    if len(xs) < 30:
                        continue
                    dist = float(math.hypot(xs.mean() - u, ys.mean() - v))
                    if nearest is None or dist < nearest[0]:
                        nearest = (dist, label, len(xs))
                    if dist <= tolerance_px and (best is None or dist < best[0]):
                        best = (dist, label, len(xs))
                if best is None:
                    if loose_color_fallback and nearest is not None:
                        best = nearest
                    else:
                        continue
                ys, xs = np.nonzero(labels == best[1])
                z_raw = float(np.median(depth[ys, xs]))
                if not np.isfinite(z_raw) or z_raw <= 0.05:
                    continue
                candidates.append((pc[2] / z_raw, best[2], color, best[0]))
            if candidates:
                scales[name] = float(np.median([item[0] for item in candidates]))
                details[name] = [
                    {"color": item[2], "scale": round(float(item[0]), 4),
                     "pixels": int(item[1]), "anchor_offset_px": round(float(item[3]), 1)}
                    for item in candidates]
    if not scales:
        scales = {str(view["name"]): MISSING_SCALE_FALLBACK
                  for view in cameras.get("views") or []}
    else:
        default = float(np.median(list(scales.values())))
        for view in cameras.get("views") or []:
            scales.setdefault(str(view["name"]), default)
    return {"scales": scales, "details": details,
            "missing": sorted(str(v["name"]) for v in cameras.get("views") or []
                              if str(v["name"]) not in details)}


# --------------------------------------------------------------------------
# vertical face run extraction
# --------------------------------------------------------------------------

def _extract_runs(scene_input: Path, cameras: Mapping[str, Any],
                  scales: Mapping[str, float]) -> dict[str, Any]:
    plane_pts: dict[tuple[int, int], list[np.ndarray]] = {}
    allp: list[np.ndarray] = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        depth_path = scene_input / "depth" / f"{name}.npy"
        valid_path = scene_input / "valid" / f"{name}.npy"
        if not depth_path.exists():
            continue
        scale = float(scales.get(name, 1.0))
        depth = np.load(depth_path).astype(np.float64) * scale
        valid = (np.load(valid_path).astype(bool)
                 if valid_path.exists() else np.ones_like(depth, dtype=bool))
        height, width = depth.shape
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        r = t[:3, :3]
        cam = -r.T @ t[:3, 3]
        mask = np.isfinite(depth) & (depth > 0.1) & valid
        yy, xx = np.mgrid[0:height, 0:width]
        zz = depth.copy()
        zz[~mask] = np.nan
        px = (xx + 0.5 - k[0, 2]) * zz / k[0, 0]
        py = (yy + 0.5 - k[1, 2]) * zz / k[1, 1]
        pw = (np.stack([px, py, zz], axis=-1) - t[:3, 3]) @ r
        dx = np.pad(pw[:, 2:, :] - pw[:, :-2, :], ((0, 0), (1, 1), (0, 0)),
                    constant_values=np.nan)
        dy = np.pad(pw[2:, :, :] - pw[:-2, :, :], ((1, 1), (0, 0), (0, 0)),
                    constant_values=np.nan)
        normals = np.cross(dx, dy)
        norm = np.linalg.norm(normals, axis=-1, keepdims=True)
        normals = normals / np.maximum(norm, 1e-12)
        flip = np.sum(normals * (cam[None, None, :] - pw), axis=-1) < 0
        normals[flip] *= -1.0
        med = ndimage.median_filter(zz, size=5)
        smooth = np.abs(zz - med) < 0.04
        good = (mask & smooth & np.isfinite(norm[..., 0])
                & (zz > 0.1) & (zz < 8.0))
        pp = pw[good]
        nn = normals[good]
        keep = (pp[:, 2] > 0.02) & (pp[:, 2] < 2.65)
        pp = pp[keep]
        nn = nn[keep]
        if len(pp) == 0:
            continue
        allp.append(pp[::max(1, len(pp) // 30000)])
        if len(pp) > 60000:
            pick = np.random.default_rng(0).choice(len(pp), 60000, replace=False)
            pp = pp[pick]
            nn = nn[pick]
        for axis in (0, 1):
            sel = (np.abs(nn[:, axis]) > 0.85) & (np.abs(nn[:, 2]) < 0.32)
            if not sel.any():
                continue
            signs = np.where(nn[sel, axis] > 0, 1, -1)
            for sign in (1, -1):
                if (signs == sign).sum() < 100:
                    continue
                plane_pts.setdefault((axis, sign), []).append(
                    pp[sel][signs == sign])
    points = np.concatenate(allp) if allp else np.zeros((0, 3))
    bounds: dict[int, list[float]] = {}
    for axis in (0, 1):
        if len(points):
            lo, hi = np.percentile(points[:, axis], [0.5, 99.5])
        else:
            lo, hi = 0.0, 1.0
        bounds[axis] = [float(lo), float(hi)]
    runs: list[dict[str, Any]] = []
    for (axis, sign), items in plane_pts.items():
        pts = np.concatenate(items)
        vals = pts[:, axis]
        bins = np.arange(vals.min(), vals.max() + 0.02, 0.025)
        hist, edges = np.histogram(vals, bins=bins)
        sm = np.convolve(hist, [1, 2, 3, 2, 1], mode="same")
        threshold = max(150.0, 0.002 * len(vals))
        peaks = [float((edges[i] + edges[i + 1]) / 2.0)
                 for i in range(1, len(sm) - 1)
                 if sm[i] >= sm[i - 1] and sm[i] >= sm[i + 1]
                 and sm[i] > threshold]
        merged: list[float] = []
        for peak in sorted(peaks):
            if merged and peak - merged[-1] < 0.14:
                continue
            merged.append(peak)
        other = 1 - axis
        for peak in merged:
            pp = pts[np.abs(vals - peak) < 0.09]
            if len(pp) < 200:
                continue
            coord = float(np.median(pp[:, axis]))
            for band, z_low_band, z_high_band in (("base", 0.02, 1.10),
                                                  ("upper", 1.15, 2.65)):
                q = pp[(pp[:, 2] >= z_low_band) & (pp[:, 2] <= z_high_band)]
                if len(q) < 150:
                    continue
                tv = q[:, other]
                # Phase 7 P1: merge the whole plane/band into one wall run
                # (fine profile bins); narrow support valleys are resolved
                # later in ``_split_runs``.
                tlo, thi = np.percentile(tv, [1, 99])
                if thi - tlo < SPLIT_MIN_LEN_M:
                    continue
                z02, z98 = np.percentile(q[:, 2], [2, 98])
                if z98 - z02 < 0.18:
                    continue
                n_bins = max(1, int(np.ceil((thi - tlo) / PROFILE_BIN_M)))
                pedges = np.linspace(tlo, thi, n_bins + 1)
                prof, _ = np.histogram(tv, bins=pedges)
                z95: list[float | None] = []
                z05: list[float | None] = []
                for bi in range(n_bins):
                    bm = ((tv >= pedges[bi]) & (tv <= pedges[bi + 1]))
                    if bm.sum() >= 5:
                        z95.append(round(float(np.percentile(q[bm, 2], 95)), 3))
                        z05.append(round(float(np.percentile(q[bm, 2], 5)), 3))
                    else:
                        z95.append(None)
                        z05.append(None)
                runs.append({
                    "axis": axis, "sign": sign, "coord": coord,
                    "t0": float(tlo), "t1": float(thi),
                    "z0": float(z02), "z1": float(z98), "band": band,
                    "n": int(len(q)),
                    "profile": [int(v) for v in prof],
                    "pz95": z95, "pz05": z05})
    return {"bounds": bounds, "runs": runs}


def _filter_wall_pairs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for index, run in enumerate(runs):
        paired = False
        for other_index, other in enumerate(runs):
            if index == other_index:
                continue
            if (run["axis"] != other["axis"] or run["sign"] != other["sign"]
                    or run["band"] == other["band"]):
                continue
            if abs(run["coord"] - other["coord"]) > 0.15:
                continue
            overlap = min(run["t1"], other["t1"]) - max(run["t0"], other["t0"])
            if overlap <= 0:
                continue
            union = max(run["t1"], other["t1"]) - min(run["t0"], other["t0"])
            if overlap / max(union, 1e-9) > 0.8:
                paired = True
                break
        if not paired:
            out.append(run)
    return out


def _split_runs(runs: list[dict[str, Any]], *, fraction: float = VALLEY_FRACTION,
                valley_ratio: float = VALLEY_RATIO,
                min_len: float = SPLIT_MIN_LEN_M) -> list[dict[str, Any]]:
    """Split merged wall runs at support valleys (fine-profile resolution).

    Cuts are placed at low-support gaps (below ``max(2, fraction*median)``) and
    at significant local support valleys (``<= valley_ratio * min(peaks)``);
    the cut bin is dropped so adjacent tiles keep a small gap.
    """
    out = []
    kernel = np.asarray([1.0, 2.0, 3.0, 2.0, 1.0])
    kernel /= kernel.sum()
    for run in runs:
        profile = np.asarray(run.get("profile") or [], dtype=float)
        z95 = run.get("pz95") or []
        z05 = run.get("pz05") or []
        length = len(profile)
        if length < 2:
            out.append(run)
            continue
        smooth = np.convolve(profile, kernel, mode="same")
        positive = smooth[smooth > 0]
        median = float(np.median(positive)) if len(positive) else 0.0
        threshold = max(2.0, fraction * median)
        edges = np.linspace(run["t0"], run["t1"], length + 1)
        cuts = [0]
        below = smooth < threshold
        labels, count = ndimage.label(below)
        for label in range(1, count + 1):
            indices = np.where(labels == label)[0]
            if indices[0] == 0 and indices[-1] == length - 1:
                continue
            cuts.append(int(round((indices[0] + indices[-1]) / 2.0)))
        for index in range(1, length - 1):
            value = float(smooth[index])
            if (value <= float(smooth[index - 1])
                    and value <= float(smooth[index + 1]) and value > 0):
                left_peak = float(np.max(smooth[:index + 1]))
                right_peak = float(np.max(smooth[index:]))
                if (value <= valley_ratio * min(left_peak, right_peak)
                        and min(left_peak, right_peak) > 2.0 * threshold):
                    cuts.append(index)
        cuts = sorted(set(cut for cut in cuts if 0 <= cut < length))
        segments: list[tuple[int, int]] = []
        for start_bin, end_bin in zip(cuts, cuts[1:] + [length]):
            # Drop the cut bin on the right side -> a one-bin gap between tiles.
            first = start_bin if start_bin == 0 else start_bin + 1
            if first >= end_bin:
                continue
            if float(edges[end_bin]) - float(edges[first]) < min_len:
                continue
            segments.append((first, end_bin))
        kept = 0
        for i0, i1 in segments:
            start_t = float(edges[i0])
            end_t = float(edges[i1])
            child = dict(run)
            child["t0"] = start_t
            child["t1"] = end_t
            child["profile"] = [int(v) for v in profile[i0:i1]]
            child["pz95"] = [z95[i] for i in range(i0, i1) if i < len(z95)]
            child["pz05"] = [z05[i] for i in range(i0, i1) if i < len(z05)]
            child["n"] = int(sum(profile[i0:i1]))
            out.append(child)
            kept += 1
        if kept == 0:
            out.append(run)
    return out


# --------------------------------------------------------------------------
# tile boxes and prior completion
# --------------------------------------------------------------------------

def _band_prior(band: str, wall_dist: float, coord: float | None = None
                ) -> tuple[float, float, float]:
    """Return (depth, z_low, z_high) prior for a measured face tile."""
    if band == "base":
        depth = wall_dist if 0.35 <= wall_dist <= 0.9 else 0.65
        return depth, 0.0, BASE_HEIGHT_M
    depth = wall_dist if 0.3 <= wall_dist <= 0.95 else 0.45
    return depth, 0.0, 0.0


def _generate_tiles(bounds: Mapping[int, list[float]],
                    runs: list[dict[str, Any]],
                    *, tile_width: float = TILE_WIDTH_M) -> list[dict[str, Any]]:
    tiles: list[dict[str, Any]] = []
    for run in runs:
        axis = int(run["axis"])
        sign = int(run["sign"])
        other = 1 - axis
        band = str(run["band"])
        z_span = run["z1"] - run["z0"]
        if band == "base":
            if not (z_span >= 0.45 and run["z0"] <= 0.5 and run["z1"] >= 0.65):
                continue
        else:
            if not (z_span >= 0.30 and run["z0"] >= 1.1):
                continue
        length = run["t1"] - run["t0"]
        if length < 0.22:
            continue
        b = bounds[axis]
        wall_dist = min(abs(run["coord"] - b[0]), abs(run["coord"] - b[1]))
        wall_attached = wall_dist <= WALL_ATTACHED_MAX_M
        if band == "base":
            depth = wall_dist if 0.35 <= wall_dist <= 0.9 else 0.65
            z_low, z_high = 0.0, BASE_HEIGHT_M
        else:
            depth = wall_dist if 0.3 <= wall_dist <= 0.95 else 0.45
            z_low = min(max(run["z0"], 1.2), 1.85)
            z_high = min(z_low + UPPER_HEIGHT_M, 2.66)
        count = max(1, int(round(length / tile_width)))
        step = length / count
        profile = run.get("profile") or []
        z95 = run.get("pz95") or []
        z05 = run.get("pz05") or []
        bin_width = length / len(profile) if profile else 1.0
        # Same-class copies along the wall-parallel axis use copy_pose rows.
        facing = 90.0 if axis == 1 else 0.0
        if axis == 0:
            anchor = Pose((float(run["coord"]), float(run["t0"] + step / 2.0), 0.0), 0.0)
        else:
            anchor = Pose((float(run["t0"] + step / 2.0), float(run["coord"]), 0.0), 0.0)
        poses = row_initial_poses(anchor, {"count": count, "spacing_m": step,
                                           "facing_deg": facing})
        for index, pose in enumerate(poses):
            t0 = float(run["t0"] + index * step)
            t1 = float(run["t0"] + (index + 1) * step)
            centre_t = pose.xyz[1] if axis == 0 else pose.xyz[0]
            t0 = centre_t - step / 2.0
            t1 = centre_t + step / 2.0
            if profile:
                i0 = max(0, int((t0 - run["t0"]) / bin_width))
                i1 = min(len(profile), max(i0 + 1, int((t1 - run["t0"]) / bin_width)))
                density = sum(profile[i0:i1]) / max(step, 1e-6)
                spans = [(z95[i], z05[i]) for i in range(i0, i1)
                         if i < len(z95) and z95[i] is not None]
                height = max((hi - lo for hi, lo in spans), default=0.0)
            else:
                density = run["n"] / max(length, 1e-9)
                height = z_span
            if band == "base":
                height_factor = min(1.0, height / 0.65)
            else:
                height_factor = 0.3 + 0.7 * min(1.0, height / 0.5)
            score = density * height_factor
            front = float(run["coord"])
            back = front - sign * depth
            lo = np.zeros(3)
            hi = np.zeros(3)
            lo[axis] = min(front, back)
            hi[axis] = max(front, back)
            lo[other] = t0
            hi[other] = t1
            lo[2] = z_low
            hi[2] = z_high
            tiles.append({
                "lo": lo, "hi": hi, "band": band, "wall": wall_attached,
                "axis": axis, "sign": sign, "coord": front,
                "t0": t0, "t1": t1, "score": score, "depth": depth,
                "height": height})
    return tiles


def _box_iou(a_lo: np.ndarray, a_hi: np.ndarray,
             b_lo: np.ndarray, b_hi: np.ndarray) -> float:
    inter = np.maximum(0.0, np.minimum(a_hi, b_hi) - np.maximum(a_lo, b_lo)).prod()
    va = np.prod(np.maximum(0.0, a_hi - a_lo))
    vb = np.prod(np.maximum(0.0, b_hi - b_lo))
    union = va + vb - inter
    return float(inter / union) if union > 1e-12 else 0.0


def _classify_entry(object_id: str, category: str | None) -> str:
    name = object_id.lower()
    if name.startswith("island"):
        return "island"
    if name.startswith("stack"):
        return "base"
    if "cab" in name or "fridge" in name or name == "top" or name == "side_bottom":
        return "upper"
    if name in ("bottom", "oven"):
        return "base"
    text = str(category or "").lower()
    if "upper" in text or "refrigerator" in text:
        return "upper"
    return "base"


def _prior_box(category: str | None, *, center: list[float] | None = None,
               priors: Mapping[str, Any] | None = None) -> dict[str, Any]:
    priors = priors if priors is not None else load_fixture_priors()
    prior = category_prior(category, priors)
    axes = prior.get("axes_m")
    if axes and len(axes) == 3:
        size = [0.5 * (float(axes[i][0]) + float(axes[i][1])) for i in range(3)]
    else:
        extent = prior.get("extent_m") or [0.2, 1.0]
        size = [min(0.9, float(extent[1])), 0.5, BASE_HEIGHT_M]
    size = [max(0.05, float(v)) for v in size]
    centre = list(center) if center is not None else [0.0, 0.0, 0.5 * size[2]]
    lo = [centre[i] - size[i] / 2.0 for i in range(3)]
    hi = [centre[i] + size[i] / 2.0 for i in range(3)]
    return {"min": lo, "max": hi, "size": size, "center": centre,
            "source": "prior_fallback", "untrusted": True}


def _tile_box(tile: Mapping[str, Any]) -> dict[str, Any]:
    lo = np.asarray(tile["lo"], dtype=float)
    hi = np.asarray(tile["hi"], dtype=float)
    size = hi - lo
    centre = (lo + hi) / 2.0
    return {
        "min": lo.tolist(), "max": hi.tolist(), "size": size.tolist(),
        "center": centre.tolist(), "source": "calibrated_face_tile",
        "untrusted": False, "band": tile["band"], "score": float(tile["score"]),
        "plane_axis": int(tile["axis"]), "plane_coord": float(tile["coord"]),
        "tangent": [float(tile["t0"]), float(tile["t1"])],
    }


def measure_plan_fixtures(scene_input: str | Path,
                          plan: Mapping[str, Any], *,
                          priors_path: str | Path | None = None,
                          legacy: bool = False,
                          untrusted_views: list[str] | None = None
                          ) -> dict[str, Any]:
    """Measure every non-free plan fixture; returns boxes keyed by object id.

    Phase 16 P3: cameras marked untrusted by the camera check are excluded
    from the fixture/copy measurement views.
    """
    scene_input = Path(scene_input)
    cameras = json.loads((scene_input / "cameras.json").read_text(encoding="utf-8"))
    if untrusted_views:
        blocked = {str(v) for v in untrusted_views}
        cameras["views"] = [v for v in cameras.get("views") or []
                            if str(v.get("name")) not in blocked]
    entries = [entry for entry in plan.get("objects") or []
               if not entry.get("free")]
    priors = load_fixture_priors(priors_path) if priors_path else load_fixture_priors()
    if legacy:
        return _legacy_measure(scene_input, cameras, entries, priors)
    calibration = calibrate_depth_from_free_objects(scene_input, cameras)
    extracted = _extract_runs(scene_input, cameras, calibration["scales"])
    bounds = extracted["bounds"]
    runs = _split_runs(_filter_wall_pairs(extracted["runs"]))
    tiles = _generate_tiles(bounds, runs)
    prose = {"base": [], "island": [], "upper": []}
    for entry in entries:
        prose[_classify_entry(str(entry.get("object_id")),
                              entry.get("category"))].append(entry)
    used: list[dict[str, Any]] = []
    measured: dict[str, Any] = {}
    centre_default = [
        0.5 * (bounds[0][0] + bounds[0][1]),
        0.5 * (bounds[1][0] + bounds[1][1]), 0.0]
    for band, group in prose.items():
        candidates = [tile for tile in tiles
                      if tile["band"] == tile["band"]
                      and ((band == "island" and tile["band"] == "base" and not tile["wall"])
                           or (band != "island" and tile["band"] == band and tile["wall"]))]
        picks: list[dict[str, Any]] = []
        for tile in sorted(candidates, key=lambda item: -item["score"]):
            if any(_box_iou(tile["lo"], tile["hi"], prev["lo"], prev["hi"]) > 0.5
                   for prev in used):
                continue
            picks.append(tile)
            used.append(tile)
            if len(picks) >= len(group):
                break
        for index, entry in enumerate(group):
            object_id = str(entry["object_id"])
            if index < len(picks):
                box = _tile_box(picks[index])
                box["plan_entry"] = object_id
                measured[object_id] = box
            else:
                box = _prior_box(entry.get("category"),
                                 center=[centre_default[0], centre_default[1],
                                         0.445], priors=priors)
                box["plan_entry"] = object_id
                measured[object_id] = box
    return {
        "boxes": measured,
        "calibration": calibration,
        "tile_count": len(tiles),
        "run_count": len(extracted["runs"]),
        "split_run_count": len(runs),
        "bounds": bounds,
        "scene_input": str(scene_input),
    }


def _legacy_measure(scene_input: Path, cameras: Mapping[str, Any],
                    entries: list[dict[str, Any]],
                    priors: Mapping[str, Any]) -> dict[str, Any]:
    """Phase 5 background measurement: full-view percentile + SIZE_CAPS."""
    from p2s.measurement.carving import backproject_view

    points = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        depth_path = scene_input / "depth" / f"{name}.npy"
        if not depth_path.exists():
            continue
        depth = np.load(depth_path).astype(np.float32)
        mask = np.isfinite(depth) & (depth > 0.1)
        pts = backproject_view(mask, depth, view)
        if len(pts):
            points.append(pts)
    if points:
        all_points = np.concatenate(points)
        lo = np.percentile(all_points, 2, axis=0)
        hi = np.percentile(all_points, 98, axis=0)
        centre = (lo + hi) / 2.0
        size = np.maximum(hi - lo, 0.05)
        longest = float(size.max())
        if longest > 1.5:
            size *= 1.5 / longest
    else:
        centre = np.zeros(3)
        size = np.array([1.0, 0.65, 0.9])
    boxes: dict[str, Any] = {}
    for entry in entries:
        object_id = str(entry["object_id"])
        category = str(entry.get("category") or "").lower()
        text = f"{category} {object_id}".lower()
        cap = (1.0, 0.8, 1.2)
        for keyword, values in LEGACY_SIZE_CAPS.items():
            if keyword in text:
                cap = values
                break
        capped = [max(0.05, min(float(size[i]), float(cap[i]))) for i in range(3)]
        bottom = max(-0.02, float(centre[2]) - 0.5 * float(size[2]))
        pos = [float(centre[0]), float(centre[1]), bottom + 0.5 * capped[2]]
        lo_b = [pos[i] - capped[i] / 2.0 for i in range(3)]
        hi_b = [pos[i] + capped[i] / 2.0 for i in range(3)]
        boxes[object_id] = {
            "min": lo_b, "max": hi_b, "size": capped, "center": pos,
            "source": "legacy_percentile_cap", "untrusted": False,
            "plan_entry": object_id}
    return {"boxes": boxes, "calibration": None, "tile_count": 0,
            "run_count": 0, "split_run_count": 0, "bounds": {},
            "scene_input": str(scene_input)}
