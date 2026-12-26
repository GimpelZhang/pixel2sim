"""Phase 15 P1: appearance-statistics instance fingerprint (observation only).

The fingerprint extracts **observed appearance statistics** (normalised RGB
colour histogram, luminance/texture statistics) from the runtime observation
images inside each object's evidence masks and uses them ONLY to:

* decide whether one delivered object's multi-view observations are
  appearance-consistent (one instance) or split into multiple distinct
  observed instances (instance disambiguation scoring);
* materialise additional runtime instances when a secondary observation
  cluster is multi-view supported, spatially separated from the primary
  cluster and appearance-distinct.

Hard boundary (clean-render fifth check): the fingerprint features never
enter the render / texture / material pipeline.  They are written only to the
diagnostic report ``scene/instance_fingerprint_report.json`` (not a render
asset); ``appearance_params.json`` and ``scene.xml`` are never touched by the
fingerprint logic.

Runtime discipline: GT-free (runtime RGB/depth/estimated cameras/evidence
masks only), deterministic (sorted iteration, fixed bins/thresholds), zero
model calls.  Thresholds are fixed in this module and frozen in
``configs/gate_p15.yaml``.
"""

from __future__ import annotations

import datetime as _dt
import json
import shutil
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

HIST_BINS = 4
HIST_INTERSECTION_MIN = 0.80
MIN_PIXELS_PER_VIEW = 50
MIN_CLUSTER_VIEWS = 2
MIN_SECONDARY_VIEWS = 3   # multi-view consensus required to materialise an extra instance
MIN_CLUSTER_PIXELS = 400
MAX_CLUSTER_DISPERSION_M = 0.35
MIN_SPATIAL_SEPARATION_M = 0.40
MAX_EXTRA_INSTANCES_PER_OBJECT = 2

SYMLINK_DIRS = {"meshes", "evidence", "observations"}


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


def color_histogram(pixels: np.ndarray, bins: int = HIST_BINS) -> list[float] | None:
    """Normalised RGB colour histogram (bins^3) of observed pixels."""
    if pixels is None:
        return None
    arr = np.asarray(pixels, dtype=np.float64)
    if arr.ndim == 2 and arr.shape[1] >= 3:
        arr = arr[:, :3]
    elif arr.ndim == 3 and arr.shape[2] >= 3:
        arr = arr[..., :3].reshape(-1, 3)
    else:
        return None
    if len(arr) == 0:
        return None
    idx = np.clip((arr / 256.0 * bins).astype(np.int64), 0, bins - 1)
    flat = (idx[:, 0] * bins + idx[:, 1]) * bins + idx[:, 2]
    hist = np.bincount(flat, minlength=bins ** 3).astype(np.float64)
    total = float(hist.sum())
    if total <= 0:
        return None
    return (hist / total).tolist()


def histogram_intersection(a: Sequence[float] | None,
                           b: Sequence[float] | None) -> float | None:
    if a is None or b is None or len(a) != len(b):
        return None
    va = np.asarray(a, dtype=float)
    vb = np.asarray(b, dtype=float)
    return float(np.minimum(va, vb).sum())


def texture_statistics(pixels: np.ndarray, image_shape: tuple[int, int]
                       ) -> dict[str, float] | None:
    """Observed luminance / high-frequency texture statistics of masked pixels.

    ``pixels`` are RGB samples in mask order; ``image_shape`` is the (H, W)
    image shape.  Statistics are computed on a simple luminance gradient over
    the masked region only (no image data is persisted).
    """
    arr = np.asarray(pixels, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] < 3 or len(arr) == 0:
        return None
    lum = 0.299 * arr[:, 0] + 0.587 * arr[:, 1] + 0.114 * arr[:, 2]
    mean = float(lum.mean())
    std = float(lum.std())
    # texture energy: inter-pixel luminance difference over the masked pixel
    # list (an observation statistic, order-approximate local gradient)
    if len(lum) >= 2:
        diff = np.abs(np.diff(lum))
        grad_mean = float(diff.mean())
        grad_std = float(diff.std())
        hf_ratio = float((diff > 12.0).mean())
    else:
        grad_mean = grad_std = hf_ratio = 0.0
    return {"lum_mean": mean, "lum_std": std,
            "grad_mean": grad_mean, "grad_std": grad_std,
            "hf_ratio": hf_ratio,
            "image_pixels": int(image_shape[0] * image_shape[1])}


def view_fingerprint(rgb_image: np.ndarray, mask: np.ndarray
                     ) -> dict[str, Any] | None:
    """Fingerprint of one observation view's masked pixels."""
    if rgb_image is None or mask is None:
        return None
    image = np.asarray(rgb_image)
    mask_b = np.asarray(mask, dtype=bool)
    if image.ndim != 3 or image.shape[:2] != mask_b.shape or not mask_b.any():
        return None
    pixels = image[mask_b]
    if len(pixels) < MIN_PIXELS_PER_VIEW:
        return None
    hist = color_histogram(pixels)
    if hist is None:
        return None
    arr = pixels.astype(np.float64)
    tex = texture_statistics(arr, mask_b.shape)
    return {
        "n_pixels": int(len(pixels)),
        "hist": hist,
        "mean_rgb": arr.mean(axis=0).tolist(),
        "texture": tex,
    }


def _robust_view_center(points: np.ndarray) -> list[float]:
    """Robust 3-D centre (5-95 percentile box centre) of backprojected points."""
    pts = np.asarray(points, dtype=float)
    lo = np.percentile(pts, 5.0, axis=0)
    hi = np.percentile(pts, 95.0, axis=0)
    return ((lo + hi) / 2.0).tolist()


def extract_object_view_fingerprints(run_dir: Path, object_id: str,
                                     p2_dir: Path) -> list[dict[str, Any]]:
    """Per-view observation fingerprints + spatial observation centres."""
    from PIL import Image
    from p2s.measurement.carving import _view_lookup, backproject_view

    if p2_dir is None:
        return []
    od = Path(run_dir) / "objects" / object_id
    mask_dir = od / "evidence" / "mask"
    depth_dir = od / "evidence" / "depth"
    p2_dir = Path(p2_dir)
    cameras_path = p2_dir / "runtime_input" / "cameras.json"
    cameras = _read(cameras_path)
    if not cameras or not mask_dir.is_dir():
        return []
    lookup = _view_lookup(cameras)
    rgb_dir = p2_dir / "runtime_input" / "rgb"
    runtime_depth = p2_dir / "runtime_input" / "depth"
    out: list[dict[str, Any]] = []
    for view_name in sorted(lookup):
        mask_path = mask_dir / f"{view_name}.npy"
        if not mask_path.exists():
            continue
        mask = np.load(mask_path)
        if mask.dtype != bool or not mask.any():
            continue
        depth = None
        for candidate in (depth_dir / f"{view_name}.npy",
                          runtime_depth / f"{view_name}.npy"):
            if candidate.exists():
                depth = np.load(candidate).astype(np.float64)
                break
        if depth is None or depth.shape != mask.shape:
            continue
        rgb_path = rgb_dir / f"{view_name}.png"
        if not rgb_path.exists():
            continue
        with Image.open(rgb_path) as im:
            rgb = np.asarray(im.convert("RGB"))
        if rgb.shape[:2] != mask.shape:
            continue
        fp = view_fingerprint(rgb, mask)
        if fp is None:
            continue
        finite = np.isfinite(depth) & (depth > 1e-6)
        if not finite.any():
            continue
        pts = backproject_view(mask & finite, depth, lookup[view_name])
        if len(pts) == 0:
            continue
        fp = dict(fp)
        fp["view"] = view_name
        fp["observation_center"] = _robust_view_center(pts)
        out.append(fp)
    return out


def cluster_view_fingerprints(fps: Sequence[Mapping[str, Any]],
                              *, intersection_min: float = HIST_INTERSECTION_MIN
                              ) -> list[dict[str, Any]]:
    """Group views by appearance similarity (union-find on hist intersection)."""
    n = len(fps)
    if n == 0:
        return []
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        for j in range(i + 1, n):
            inter = histogram_intersection(fps[i].get("hist"), fps[j].get("hist"))
            if inter is not None and inter >= intersection_min:
                union(i, j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    clusters: list[dict[str, Any]] = []
    for root in sorted(groups):
        idxs = sorted(groups[root], key=lambda k: str(fps[k].get("view")))
        views = [str(fps[k].get("view")) for k in idxs]
        centers = np.stack([np.asarray(fps[k]["observation_center"], dtype=float)
                            for k in idxs])
        center = np.median(centers, axis=0)
        dispersion = float(np.median(
            np.linalg.norm(centers - center, axis=1)))
        hists = np.stack([np.asarray(fps[k]["hist"], dtype=float) for k in idxs])
        mean_hist = hists.mean(axis=0)
        mean_hist = (mean_hist / max(mean_hist.sum(), 1e-12)).tolist()
        clusters.append({
            "views": views,
            "n_views": len(idxs),
            "n_pixels": int(sum(int(fps[k].get("n_pixels") or 0) for k in idxs)),
            "observation_center": center.tolist(),
            "dispersion_m": dispersion,
            "hist": mean_hist,
            "mean_rgb": np.mean([fps[k]["mean_rgb"] for k in idxs],
                                axis=0).tolist(),
            "texture": {
                "hf_ratio": float(np.mean([fps[k]["texture"]["hf_ratio"]
                                           for k in idxs])),
                "grad_mean": float(np.mean([fps[k]["texture"]["grad_mean"]
                                            for k in idxs])),
            },
        })
    clusters.sort(key=lambda c: (-c["n_views"], -c["n_pixels"],
                                 c["views"][0] if c["views"] else ""))
    return clusters


def plan_object_disambiguation(object_id: str, fps: Sequence[Mapping[str, Any]],
                               *, min_cluster_views: int = MIN_CLUSTER_VIEWS,
                               min_secondary_views: int | None = MIN_SECONDARY_VIEWS,
                               min_spatial_separation_m: float = MIN_SPATIAL_SEPARATION_M,
                               max_dispersion_m: float = MAX_CLUSTER_DISPERSION_M,
                               ) -> dict[str, Any]:
    """Decide whether one object's observations resolve to >1 instance."""
    clusters = cluster_view_fingerprints(fps)
    stable = [c for c in clusters
              if c["n_views"] >= min_cluster_views
              and c["n_pixels"] >= MIN_CLUSTER_PIXELS
              and c["dispersion_m"] <= max_dispersion_m]
    decision: dict[str, Any] = {
        "object_id": object_id,
        "n_views": len(fps),
        "n_clusters": len(clusters),
        "n_stable_clusters": len(stable),
        "primary_cluster": stable[0] if stable else None,
        "materialize": [],
        "disambiguated": False,
        "reason": "single_instance" if len(stable) <= 1 else "multi_instance_observed",
    }
    if len(stable) <= 1:
        return decision
    primary = stable[0]
    secondary_min = (int(min_secondary_views) if min_secondary_views is not None
                     else int(MIN_SECONDARY_VIEWS))
    primary_center = np.asarray(primary["observation_center"], dtype=float)
    extra: list[dict[str, Any]] = []
    for cluster in stable[1:]:
        if int(cluster.get("n_views") or 0) < secondary_min:
            continue
        sep = float(np.linalg.norm(
            np.asarray(cluster["observation_center"], dtype=float) - primary_center))
        inter = histogram_intersection(primary["hist"], cluster["hist"])
        if sep < min_spatial_separation_m:
            continue
        extra.append({
            "kind": "secondary_appearance_instance",
            "target_center_world": cluster["observation_center"],
            "source_views": cluster["views"],
            "n_views": cluster["n_views"],
            "separation_from_primary_m": sep,
            "fingerprint_similarity_to_primary": inter,
            "fingerprint_stats": {
                "mean_rgb": cluster["mean_rgb"],
                "texture": cluster["texture"],
                "color_histogram_sha256_note": "features stay in report only",
            },
        })
        if len(extra) >= MAX_EXTRA_INSTANCES_PER_OBJECT:
            break
    decision["materialize"] = extra
    decision["disambiguated"] = bool(extra)
    return decision


def _copy_tree_links(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for item in sorted(src.iterdir()):
        target = dst / item.name
        if item.is_dir() and item.name in SYMLINK_DIRS:
            if target.exists() or target.is_symlink():
                target.unlink()
            target.symlink_to(item.resolve(), target_is_directory=True)
        elif item.is_symlink():
            if target.exists() or target.is_symlink():
                target.unlink()
            target.symlink_to(item.resolve())
        elif item.is_dir():
            _copy_tree_links(item, target)
        else:
            shutil.copy2(item, target)


def _copy_object_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    _copy_tree_links(src, dst)


def _materialize_child(run_dir: Path, parent_id: str, child_id: str,
                       delta: np.ndarray, record: Mapping[str, Any]
                       ) -> dict[str, Any]:
    """Create a child runtime instance shifted by ``delta`` (world frame)."""
    parent_dir = run_dir / "objects" / parent_id
    child_dir = run_dir / "objects" / child_id
    _copy_object_dir(parent_dir, child_dir)
    # object.json
    obj = _read(child_dir / "object.json")
    obj["object_id"] = child_id
    _write(child_dir / "object.json", obj)
    # facts.json
    facts = _read(child_dir / "facts.json")
    facts["object_id"] = child_id
    bbox = dict(facts.get("bbox") or {})
    if bbox.get("min") is None or bbox.get("max") is None:
        raise ValueError(f"parent {parent_id} missing facts bbox")
    lo = np.asarray(bbox["min"], dtype=float) + delta
    hi = np.asarray(bbox["max"], dtype=float) + delta
    facts["bbox"] = {"min": lo.tolist(), "max": hi.tolist(),
                     "center": ((lo + hi) / 2.0).tolist(),
                     "size": (hi - lo).tolist()}
    conf = dict(facts.get("confidence") or {})
    conf.update({"phase10_refine": "phase15_instance_fingerprint_instance",
                 "phase10_refit": True})
    facts["confidence"] = conf
    facts.setdefault("placement_refine", {})[
        "phase15_instance_fingerprint_instance"] = {
            "delta": delta.tolist(),
            "parent_object_id": parent_id,
            "source_views": record.get("source_views"),
            "separation_m": record.get("separation_from_primary_m"),
        }
    _write(child_dir / "facts.json", facts)
    # fit.json pose translation
    fit = _read(child_dir / "fit.json")
    pose = dict(fit.get("pose") or {"xyz": [0.0, 0.0, 0.0],
                                    "rpy": [0.0, 0.0, 0.0]})
    xyz = np.asarray(pose.get("xyz") or [0.0, 0.0, 0.0], dtype=float) + delta
    pose["xyz"] = xyz.tolist()
    fit["pose"] = pose
    fit.setdefault("placement_refine", {})[
        "phase15_instance_fingerprint_instance"] = {
            "delta": delta.tolist(), "parent_object_id": parent_id}
    _write(child_dir / "fit.json", fit)
    return {"child_object_id": child_id, "delta": delta.tolist()}


def disambiguate_scene(run_dir: Path, p2_dir: Path, *, apply: bool = True,
                       enable: bool = True,
                       min_secondary_views: int | None = MIN_SECONDARY_VIEWS
                       ) -> dict[str, Any]:
    """Run observation-fingerprint instance disambiguation on one run dir.

    Returns a machine-readable per-object log (written to
    ``scene/instance_fingerprint_report.json`` when ``apply`` is true).
    """
    run_dir = Path(run_dir)
    p2_dir = Path(p2_dir) if p2_dir is not None else None
    plan_path = run_dir / "scene" / "plan.json"
    plan = _read(plan_path)
    plan_objects = list(plan.get("objects") or [])
    plan_map = {str(e.get("object_id")): e for e in plan_objects}
    report: dict[str, Any] = {
        "stage": "phase15_p1_instance_fingerprint",
        "run_dir": str(run_dir),
        "p2_dir": str(p2_dir) if p2_dir is not None else None,
        "boundary": ("observation statistics only for assignment decision / "
                     "instance disambiguation scoring; forbidden in render/"
                     "texture/material pipeline"),
        "thresholds": {
            "hist_bins": HIST_BINS,
            "hist_intersection_min": HIST_INTERSECTION_MIN,
            "min_cluster_views": MIN_CLUSTER_VIEWS,
            "min_secondary_views": (MIN_SECONDARY_VIEWS
                                    if min_secondary_views is None
                                    else int(min_secondary_views)),
            "max_cluster_dispersion_m": MAX_CLUSTER_DISPERSION_M,
            "min_spatial_separation_m": MIN_SPATIAL_SEPARATION_M,
            "max_extra_instances_per_object": MAX_EXTRA_INSTANCES_PER_OBJECT,
        },
        "model_calls": 0,
        "objects": {},
        "n_extra_instances": 0,
    }
    if not enable:
        report["enabled"] = False
        _write(run_dir / "scene" / "instance_fingerprint_report.json", report)
        return report
    report["enabled"] = True
    materialized: list[dict[str, Any]] = []
    for entry in sorted(plan_objects, key=lambda e: str(e.get("object_id"))):
        oid = str(entry.get("object_id"))
        if entry.get("free") or oid.startswith(("p3_free", "free_")):
            report["objects"][oid] = {"skipped": "free_object"}
            continue
        fps = extract_object_view_fingerprints(run_dir, oid, p2_dir)
        decision = plan_object_disambiguation(
            oid, fps, min_secondary_views=min_secondary_views)
        # Fingerprint vectors stay in this diagnostic report only.
        for cluster_key in ("primary_cluster",):
            c = decision.get(cluster_key)
            if c is not None:
                c["hist"] = [round(float(v), 6) for v in c["hist"]]
        objects_log: list[dict[str, Any]] = []
        if apply:
            for k, rec in enumerate(decision.get("materialize") or [], start=1):
                child_id = f"{oid}_inst{k}"
                if child_id in plan_map:
                    objects_log.append({"child_object_id": child_id,
                                        "skipped": "already_present"})
                    continue
                facts = _read(run_dir / "objects" / oid / "facts.json")
                old_center = np.asarray(
                    (facts.get("bbox") or {}).get("center") or [0.0, 0.0, 0.0],
                    dtype=float)
                target = np.asarray(rec["target_center_world"], dtype=float)
                delta = target - old_center
                if float(np.linalg.norm(delta)) < 1e-6:
                    objects_log.append({"child_object_id": child_id,
                                        "skipped": "zero_delta"})
                    continue
                made = _materialize_child(run_dir, oid, child_id, delta, rec)
                # Add plan entry with identical category/free semantics.
                child_entry = {
                    "object_id": child_id,
                    "category": entry.get("category"),
                    # secondary instance sits at its own observed location;
                    # inheriting the parent's support dependency could pull it
                    # toward the wrong surface in later support passes.
                    "dependencies": [],
                    "region": entry.get("region"),
                    "free": bool(entry.get("free")),
                    "instance_of": oid,
                    "instance_source": "phase15_instance_fingerprint",
                }
                plan_objects.append(child_entry)
                plan_map[child_id] = child_entry
                objects_log.append({**made, **rec})
                materialized.append({"parent": oid, **made})
        created = [r for r in objects_log if "skipped" not in r]
        skipped = [r for r in objects_log if "skipped" in r]
        report["objects"][oid] = {
            "n_views": decision.get("n_views"),
            "n_clusters": decision.get("n_clusters"),
            "n_stable_clusters": decision.get("n_stable_clusters"),
            "disambiguated": bool(decision.get("disambiguated")),
            "reason": decision.get("reason"),
            "primary_center_world": (decision.get("primary_cluster") or {}).get(
                "observation_center"),
            "materialized": created,
            "skipped_attempts": skipped,
        }
        report["n_extra_instances"] += (
            len(created) if apply else len(decision.get("materialize") or []))
    if materialized and apply:
        plan["objects"] = plan_objects
        _write(plan_path, plan)
        from p2s.scene.assembly import integrate
        integrate(run_dir)
    report["generated_at"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    report["materialized_instances"] = materialized
    if apply:
        _write(run_dir / "scene" / "instance_fingerprint_report.json", report)
    return report


def apply_instance_fingerprint(src_root: Path, dst_root: Path,
                               scenes: Sequence[str], p2_root: Path,
                               *, enable: bool = True,
                               min_secondary_views: int | None = MIN_SECONDARY_VIEWS,
                               copy_hardlink: bool = True) -> dict[str, Any]:
    """Build the P1 fingerprint arm from ``src_root`` into ``dst_root``."""
    from p2s.scene.placement_refine import copy_run_hardlink

    src_root, dst_root, p2_root = Path(src_root), Path(dst_root), Path(p2_root)
    summary: dict[str, Any] = {
        "stage": "phase15_p1_instance_fingerprint_arm",
        "src_root": str(src_root),
        "dst_root": str(dst_root),
        "enabled": bool(enable),
        "scenes": {},
        "model_calls": 0,
    }
    total = 0
    for scene in scenes:
        src = src_root / scene
        dst = dst_root / scene
        if copy_hardlink:
            copy_run_hardlink(src, dst)
        else:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, symlinks=True)
        report = disambiguate_scene(
            dst, p2_root / scene, apply=True, enable=enable,
            min_secondary_views=min_secondary_views)
        summary["scenes"][scene] = {
            "n_objects": len(report.get("objects") or {}),
            "n_extra_instances": report.get("n_extra_instances"),
            "disambiguated_objects": sorted(
                oid for oid, v in (report.get("objects") or {}).items()
                if isinstance(v, dict) and v.get("disambiguated")),
        }
        total += int(report.get("n_extra_instances") or 0)
    summary["n_extra_instances_total"] = total
    return summary
