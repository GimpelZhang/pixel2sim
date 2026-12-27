"""Phase 16 P3: issue discovery mechanisms (paper A.2.3).

Three independently switched, deterministic, GT-free checks on the runtime
render vs the observed views:

1. **Shape discovery critic** (critic agent, <=5 calls/scene, gpt-6-luna):
   regions where the scene and the views' depth disagree are summarised in a
   whitelisted runtime payload (no GT) and sent to the critic; a new object is
   measured with those views and admitted to the plan when they hold it.
   New objects are authored by the Object Author (mimo-v2.6-pro); the
   deterministic measured-box fallback is used only as a failure/budget-fuse
   fallback and is marked ``measured_box_fallback`` (never counted as authored).
2. **Escapes**: a view that looks out of the model where the images see a
   surface raises a room issue (owner ``room``) that enters the repair-round
   dispatch.  An escape counts as fixed only when the model there agrees with
   the views' depth within 0.1 m, not when the view is merely blocked.
3. **Camera check**: views whose residual stands at 3x the scene median or
   more in two consecutive rounds point to a camera problem; a per-view
   floor/wall comparison against the scene marks views untrusted, and
   untrusted views are excluded from the copy fit and the frame check.

Every check is best-effort and returns structured results; missing cameras,
depth or render support yields a skip entry instead of raising.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np

BACKGROUND_DEPTH_M = 50.0
ESCAPE_DEPTH_AGREEMENT_M = 0.10
CAMERA_RESIDUAL_MULTIPLIER = 3.0
CAMERA_CONSECUTIVE_ROUNDS = 2
DEPTH_DISAGREEMENT_TOL_M = 0.10
SHAPE_DISCOVERY_MAX_CALLS = 5
NEW_OBJECTS_MAX = 2
FORBIDDEN_MARKERS = ("scenes_p8/_gt", "gt_objects", "gt_cameras",
                     "gt_scene", "fixture_boxes", "ground_truth")


def issue_discovery_enabled() -> bool:
    return str(os.environ.get("P2S_ISSUE_DISCOVERY") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def _sub_enabled(env_name: str) -> bool:
    raw = os.environ.get(env_name)
    if raw is None:
        return issue_discovery_enabled()
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def shape_discovery_enabled() -> bool:
    return _sub_enabled("P2S_SHAPE_DISCOVERY")


def escapes_enabled() -> bool:
    return _sub_enabled("P2S_ESCAPES")


def camera_check_enabled() -> bool:
    return _sub_enabled("P2S_CAMERA_CHECK")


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


# ---------------------------------------------------------------------------
# render vs observed depth
# ---------------------------------------------------------------------------

def _observed_depths(scene_input: Path,
                     views: Sequence[str]) -> dict[str, np.ndarray]:
    directory = None
    for name in ("depth", "depth_raw", "depth_moge"):
        candidate = scene_input / name
        if candidate.is_dir() and any(candidate.glob("*.npy")):
            directory = candidate
            break
    if directory is None:
        return {}
    out = {}
    for view in views:
        path = directory / f"{view}.npy"
        if path.exists():
            out[str(view)] = np.load(path).astype(np.float32)
    return out


def _valid(depth: np.ndarray) -> np.ndarray:
    depth = np.asarray(depth, dtype=np.float32)
    return np.isfinite(depth) & (depth > 0.05) & (depth < BACKGROUND_DEPTH_M)


def _align_observed_to_scene(observed: np.ndarray, rendered: np.ndarray,
                             model_mask: np.ndarray
                             ) -> tuple[np.ndarray, dict[str, float]]:
    """Robust per-view scale/offset aligning observed (MoGe) depth to the
    reconstructed scene depth on pixels covered by the model.

    The runtime observation depth lives on the MoGe gauge (cross-view scales
    only); the renders live in the scene metric frame.  A robust affine
    ``scene = (obs - b) / r`` is estimated on model-covered pixels so residual
    checks compare like with like; the alignment is disclosed per view.
    """
    obs = np.asarray(observed, dtype=np.float64)
    pred = np.asarray(rendered, dtype=np.float64)
    valid = (model_mask & _valid(obs) & _valid(pred)
             & np.isfinite(pred) & (pred < 20.0))
    if int(valid.sum()) < 50:
        return obs.astype(np.float32), {"r": 1.0, "b": 0.0,
                                        "n_pixels": int(valid.sum())}
    ratio = float(np.median(obs[valid] / np.maximum(pred[valid], 1e-6)))
    ratio = max(ratio, 1e-3)
    offset = float(np.median(obs[valid] - ratio * pred[valid]))
    aligned = (obs - offset) / ratio
    return aligned.astype(np.float32), {
        "r": ratio, "b": offset, "n_pixels": int(valid.sum())}


def render_vs_observed(run_dir: str | Path, scene_input: str | Path,
                       *, views: Sequence[str] | None = None
                       ) -> dict[str, Any]:
    """Render scene depth + segmentation and compare with observed depth.

    Model coverage comes from MuJoCo segmentation (background = -1) so the
    depth-renderer far background never masquerades as a surface.  Observed
    depth is aligned to the scene metric frame per view (robust affine on
    model-covered pixels) before residuals are computed.
    """
    from p2s.scene_loop.render import render_scene

    run_dir = Path(run_dir)
    scene_input = Path(scene_input)
    cameras_path = scene_input / "cameras.json"
    if not cameras_path.exists():
        return {"ok": False, "reason": "missing_cameras"}
    cameras = _read(cameras_path)
    names = list(views) if views is not None else [
        str(v["name"]) for v in cameras.get("views") or []]
    observed = _observed_depths(scene_input, names)
    if not observed:
        return {"ok": False, "reason": "missing_observed_depth"}
    try:
        rendered = render_scene(run_dir, cameras_path, views=list(observed),
                                modes=("depth", "segmentation"))
    except Exception as exc:
        return {"ok": False,
                "reason": f"render_failed:{type(exc).__name__}: {exc}"}
    view_by_name = {str(v["name"]): v for v in cameras.get("views") or []}
    per_view: dict[str, Any] = {}
    residuals: dict[str, float] = {}
    model_masks: dict[str, np.ndarray] = {}
    aligned_observed: dict[str, np.ndarray] = {}
    alignments: dict[str, dict[str, float]] = {}
    for name, obs in observed.items():
        pred = (rendered.get("depth") or {}).get(name)
        seg = (rendered.get("segmentation") or {}).get(name)
        if pred is None or seg is None:
            continue
        pred = np.asarray(pred, dtype=np.float32)
        seg_arr = np.asarray(seg)
        gids = seg_arr[..., 0] if seg_arr.ndim == 3 else seg_arr
        model_mask = gids >= 0
        if pred.shape != obs.shape or model_mask.shape != obs.shape:
            continue
        obs_aligned, align = _align_observed_to_scene(obs, pred, model_mask)
        valid_both = model_mask & _valid(pred) & _valid(obs_aligned)
        if valid_both.any():
            residuals[name] = float(np.median(
                np.abs(pred[valid_both] - obs_aligned[valid_both])))
        per_view[name] = {
            "residual_m": residuals.get(name),
            "valid_both_pixels": int(valid_both.sum()),
            "model_pixels": int(model_mask.sum()),
        }
        model_masks[name] = model_mask
        aligned_observed[name] = obs_aligned
        alignments[name] = align
    return {"ok": True, "views": list(observed), "cameras": view_by_name,
            "cameras_doc": cameras,
            "rendered": rendered.get("depth") or {},
            "observed": observed,
            "observed_aligned": aligned_observed,
            "model_mask": model_masks,
            "alignment": alignments,
            "residual_m": residuals, "per_view": per_view}


# ---------------------------------------------------------------------------
# shape discovery: depth disagreement regions + critic payload
# ---------------------------------------------------------------------------

def _backproject_mask(mask: np.ndarray, depth: np.ndarray,
                      view: Mapping[str, Any]) -> np.ndarray:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    vs, us = np.nonzero(mask)
    if len(us) == 0:
        return np.zeros((0, 3))
    z = np.asarray(depth, dtype=float)[vs, us]
    x = (us - k[0, 2]) / k[0, 0] * z
    y = (vs - k[1, 2]) / k[1, 1] * z
    cam = np.stack([x, y, z], axis=1)
    return (cam - t[:3, 3]) @ t[:3, :3]


def _cluster_points(points: np.ndarray, voxel_m: float = 0.25
                    ) -> list[dict[str, Any]]:
    if len(points) == 0:
        return []
    cells = np.floor(points / max(voxel_m, 1e-3)).astype(np.int64)
    groups: dict[tuple[int, int, int], list[int]] = {}
    for index, cell in enumerate(map(tuple, cells)):
        groups.setdefault(cell, []).append(index)
    # merge 26-connected occupied cells
    occupied = set(groups)
    seen: set[tuple[int, int, int]] = set()
    clusters = []
    for cell in sorted(occupied):
        if cell in seen:
            continue
        stack = [cell]
        seen.add(cell)
        member_cells = []
        while stack:
            cur = stack.pop()
            member_cells.append(cur)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        nb = (cur[0] + dx, cur[1] + dy, cur[2] + dz)
                        if nb in occupied and nb not in seen:
                            seen.add(nb)
                            stack.append(nb)
        indices = [i for c in member_cells for i in groups[c]]
        pts = points[indices]
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        clusters.append({
            "n_pixels": int(len(indices)),
            "center": ((lo + hi) / 2.0).tolist(),
            "extent": (hi - lo).tolist(),
            "min": lo.tolist(), "max": hi.tolist(),
        })
    clusters.sort(key=lambda c: -c["n_pixels"])
    return clusters


def discover_depth_disagreement(run_dir: str | Path,
                                scene_input: str | Path, *,
                                depth_tol_m: float | None = None,
                                min_pixels: int = 80,
                                max_regions: int = 5
                                ) -> dict[str, Any]:
    """Regions where the scene and the views' depth disagree (3D clusters).

    ``depth_tol_m=None`` resolves the tolerance adaptively as
    ``max(0.10 m, 3 x scene median residual)`` because the reconstructed
    runtime scene is coarse (median residual ~0.25 m); a fixed 0.1 m would
    flag the whole scene.  The resolved value is recorded.
    """
    cmp = render_vs_observed(run_dir, scene_input)
    if not cmp.get("ok"):
        return {"ok": False, "reason": cmp.get("reason"), "regions": []}
    if depth_tol_m is None:
        med = (float(np.median(list((cmp.get("residual_m") or {}).values())))
               if cmp.get("residual_m") else None)
        resolved_tol = (max(DEPTH_DISAGREEMENT_TOL_M, 3.0 * med)
                        if med is not None else DEPTH_DISAGREEMENT_TOL_M)
    else:
        resolved_tol = float(depth_tol_m)
    depth_tol_m = resolved_tol
    points_all = []
    view_support: dict[int, set[str]] = {}
    gaps_all = []
    for name in cmp["views"]:
        pred = cmp["rendered"].get(name)
        obs = (cmp.get("observed_aligned") or {}).get(name)
        model_mask = (cmp.get("model_mask") or {}).get(name)
        view = cmp["cameras"].get(name)
        if pred is None or obs is None or view is None or model_mask is None:
            continue
        pred = np.asarray(pred, dtype=np.float32)
        obs = np.asarray(obs, dtype=np.float32)
        valid_both = model_mask & _valid(pred) & _valid(obs)
        gap = np.abs(pred - obs)
        disagree = valid_both & (gap > depth_tol_m)
        if int(disagree.sum()) < int(min_pixels):
            continue
        pts = _backproject_mask(disagree, obs, view)
        if len(pts) == 0:
            continue
        start = len(points_all)
        points_all.append(pts)
        view_support[start] = {name}
        gaps_all.append(float(np.median(gap[disagree])))
    if not points_all:
        return {"ok": True, "regions": [], "n_views": len(cmp["views"])}
    points = np.concatenate(points_all, axis=0)
    clusters = _cluster_points(points, voxel_m=0.25)
    regions = []
    for index, cluster in enumerate(clusters[:max_regions]):
        if cluster["n_pixels"] < int(min_pixels):
            continue
        regions.append({
            "region_id": f"r{index}",
            **cluster,
            "depth_gap_median_m": float(np.median(gaps_all)),
            "depth_tol_m": float(depth_tol_m),
        })
    return {"ok": True, "regions": regions, "n_views": len(cmp["views"]),
            "depth_tol_m": depth_tol_m}


def runtime_object_table(run_dir: str | Path) -> list[dict[str, Any]]:
    """GT-free runtime object table (ids, categories, runtime box summary)."""
    run_dir = Path(run_dir)
    plan = _read(run_dir / "scene" / "plan.json")
    rows = []
    for entry in plan.get("objects") or []:
        oid = str(entry.get("object_id"))
        facts = _read(run_dir / "objects" / oid / "facts.json")
        bbox = facts.get("bbox") or {}
        rows.append({
            "object_id": oid,
            "category": entry.get("category"),
            "measured_center_m": ([round(float(v), 4) for v in bbox["center"]]
                                  if bbox.get("center") else None),
            "measured_size_m": ([round(float(v), 4) for v in bbox["size"]]
                                if bbox.get("size") else None),
        })
    return rows


def scan_payload_gt_free(payload: Any) -> dict[str, Any]:
    """Payload scan assertion (P10 ``gt_in_input_verified`` method)."""
    blob = json.dumps(payload, ensure_ascii=False, default=str).lower()
    hits = [marker for marker in FORBIDDEN_MARKERS if marker.lower() in blob]
    return {"gt_in_input_verified": not hits, "markers_hit": hits}


def build_critic_payload(regions: Sequence[Mapping[str, Any]],
                         run_dir: str | Path) -> dict[str, Any]:
    return {
        "task": "shape_discovery",
        "instructions": (
            "Regions below are 3D clusters where the reconstructed scene and "
            "the input views' depth disagree (runtime frame metres).  Decide "
            "whether any region is an object missing from the plan; for each "
            "candidate return an object_id, category, segmentation_prompt and "
            "the region ids that support it.  Return JSON "
            '{"new_objects": [{"object_id": "...", "category": "...", '
            '"segmentation_prompt": "...", "region_ids": [...], '
            '"confidence": 0.0}], "notes": "..."}.'),
        "regions": [dict(r) for r in regions],
        "runtime_object_table": runtime_object_table(run_dir),
        "allowed_inputs": ["runtime_rgb", "runtime_depth", "evidence_masks",
                           "rendered_images", "runtime_object_table",
                           "depth_disagreement_regions"],
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    text = str(text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start:end + 1])
            return data if isinstance(data, dict) else None
        except ValueError:
            return None
    return None


def shape_discovery_round(run_dir: str | Path, scene_input: str | Path, *,
                          critic_call: Callable[[dict[str, Any]], str] | None = None,
                          max_calls: int = SHAPE_DISCOVERY_MAX_CALLS,
                          calls_used: int = 0,
                          images: Sequence[Any] | None = None,
                          round_index: int = 1,
                          depth_tol_m: float = DEPTH_DISAGREEMENT_TOL_M
                          ) -> dict[str, Any]:
    """Discover disagreement regions and ask the critic (<=5 calls/scene)."""
    run_dir = Path(run_dir)
    result: dict[str, Any] = {
        "stage": "phase16_p3_shape_discovery",
        "regions": [], "critic_calls": 0, "calls_used": int(calls_used),
        "new_objects": [], "parse_errors": 0,
        "gt_in_input_verified": False,
    }
    discovered = discover_depth_disagreement(
        run_dir, scene_input, depth_tol_m=depth_tol_m)
    result["regions"] = discovered.get("regions") or []
    result["discovery_ok"] = bool(discovered.get("ok"))
    if not result["regions"] or critic_call is None:
        result["critic_skipped"] = ("no_regions" if not result["regions"]
                                    else "no_critic_call")
        return result
    remaining = max(0, int(max_calls) - int(calls_used))
    if remaining <= 0:
        result["critic_skipped"] = "call_cap_reached"
        return result
    payload = build_critic_payload(result["regions"], run_dir)
    scan = scan_payload_gt_free(payload)
    result["payload_scan"] = scan
    result["gt_in_input_verified"] = bool(scan["gt_in_input_verified"])
    if not scan["gt_in_input_verified"]:
        result["critic_skipped"] = "payload_gt_scan_failed"
        return result
    receipts = []
    parsed = None
    attempts = 0
    max_attempts = min(remaining, 2)  # parse failure: at most one retry
    while attempts < max_attempts:
        attempts += 1
        call_seq = int(calls_used) + attempts
        try:
            text = critic_call(payload)
        except Exception as exc:
            receipts.append({"object_id": "scene", "round": int(round_index),
                             "role": "critic", "call_seq": call_seq,
                             "ok": False,
                             "error": f"{type(exc).__name__}: {exc}"})
            break
        parsed = _extract_json(text)
        receipts.append({"object_id": "scene", "round": int(round_index),
                         "role": "critic", "call_seq": call_seq,
                         "ok": parsed is not None,
                         "prompt_sha256": _sha_text(json.dumps(payload, sort_keys=True)),
                         "text_chars": len(str(text))})
        if parsed is not None:
            break
        result["parse_errors"] += 1
    result["critic_calls"] = attempts
    result["calls_used"] = int(calls_used) + attempts
    result["receipts"] = receipts
    if receipts:
        _append_receipts(run_dir, receipts)
    if parsed is None:
        return result
    candidates = []
    for item in (parsed.get("new_objects") or [])[:NEW_OBJECTS_MAX]:
        if not isinstance(item, dict):
            continue
        oid = str(item.get("object_id") or "").strip()
        if not oid:
            continue
        candidates.append({
            "object_id": oid,
            "category": item.get("category"),
            "segmentation_prompt": item.get("segmentation_prompt"),
            "region_ids": list(item.get("region_ids") or []),
            "confidence": item.get("confidence"),
            "source": "object_author",  # authored path unless fallback used
        })
    result["new_objects"] = candidates
    return result


def _sha_text(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _append_receipts(run_dir: Path, receipts: Sequence[Mapping[str, Any]]) -> None:
    path = run_dir / "traces" / "critic_receipts.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for record in receipts:
            fh.write(json.dumps(dict(record), ensure_ascii=False) + "\n")


def dedup_receipt_count(receipts_path: str | Path) -> dict[str, Any]:
    """Count critic receipts with the P10 dedup key."""
    path = Path(receipts_path)
    seen: set[tuple] = set()
    total = 0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            total += 1
            key = (rec.get("object_id"), rec.get("round"), rec.get("role"),
                   rec.get("call_seq"))
            seen.add(key)
    return {"total_lines": total, "unique_calls": len(seen),
            "dedup_key": ["object_id", "round", "role", "call_seq"]}


def measure_new_object_from_regions(run_dir: str | Path,
                                    scene_input: str | Path,
                                    candidate: Mapping[str, Any],
                                    regions: Sequence[Mapping[str, Any]]
                                    ) -> dict[str, Any] | None:
    """Measure a candidate new object from the supporting disagreement views.

    Deterministic, GT-free: back-projects the observed depth of the critic's
    admitted region(s) across their views; requires >=3 supporting views.
    """
    region_ids = set(candidate.get("region_ids") or [])
    chosen = [r for r in regions if r.get("region_id") in region_ids]
    if not chosen:
        return None
    cmp = render_vs_observed(run_dir, scene_input)
    if not cmp.get("ok"):
        return None
    lo = np.min([r["min"] for r in chosen], axis=0)
    hi = np.max([r["max"] for r in chosen], axis=0)
    # Inflate the cluster box slightly (points are only the disagreeing set).
    pad = 0.05
    lo, hi = lo - pad, hi + pad
    views = set()
    for name in cmp["views"]:
        pred = cmp["rendered"].get(name)
        obs = (cmp.get("observed_aligned") or {}).get(name)
        model_mask = (cmp.get("model_mask") or {}).get(name)
        view = cmp["cameras"].get(name)
        if pred is None or obs is None or view is None or model_mask is None:
            continue
        pred = np.asarray(pred, dtype=np.float32)
        obs = np.asarray(obs, dtype=np.float32)
        valid_both = model_mask & _valid(pred) & _valid(obs)
        disagree = valid_both & (np.abs(pred - obs) > DEPTH_DISAGREEMENT_TOL_M)
        if int(disagree.sum()) < 30:
            continue
        pts = _backproject_mask(disagree, obs, view)
        if len(pts) == 0:
            continue
        inside = np.all((pts >= lo) & (pts <= hi), axis=1)
        if int(inside.sum()) >= 30:
            views.add(name)
    if len(views) < 3:
        return None
    center = ((lo + hi) / 2.0).tolist()
    size = np.maximum(hi - lo, 0.05).tolist()
    return {
        "object_id": candidate.get("object_id"),
        "category": candidate.get("category"),
        "segmentation_prompt": candidate.get("segmentation_prompt"),
        "views": sorted(views),
        "bbox": {"min": lo.tolist(), "max": hi.tolist(),
                 "center": center, "size": size},
        "source": "measured_from_depth_disagreement_views",
        "n_views": len(views),
    }


def admit_new_object_to_plan(run_dir: str | Path,
                             measured: Mapping[str, Any],
                             *, authored: bool,
                             fallback_source: str | None = None
                             ) -> dict[str, Any]:
    """Add a measured new object to the plan with provenance."""
    run_dir = Path(run_dir)
    plan_path = run_dir / "scene" / "plan.json"
    plan = _read(plan_path)
    oid = str(measured["object_id"])
    objects = [e for e in plan.get("objects") or []
               if str(e.get("object_id")) != oid]
    entry = {
        "object_id": oid,
        "category": measured.get("category"),
        "description": f"shape-discovery new object ({measured.get('category')})",
        "segmentation_prompt": measured.get("segmentation_prompt"),
        "dependencies": [], "region": None, "free": True,
        "expected_joints": 0, "asset_source": "rebuild",
        "plan_origin": "shape_discovery_critic",
        "measure_mode": "object",
        "new_object_provenance": (
            "object_author" if authored else (fallback_source
                                              or "measured_box_fallback")),
    }
    objects.append(entry)
    plan["objects"] = objects
    _write(plan_path, plan)
    object_dir = run_dir / "objects" / oid
    object_dir.mkdir(parents=True, exist_ok=True)
    _write(object_dir / "object.json", {
        "object_id": oid, "category_name": measured.get("category"),
        "segmentation_prompt": measured.get("segmentation_prompt"),
        "measure_mode": "object",
    })
    facts = {
        "object_id": oid,
        "source": {"kind": "observed",
                   "method": measured.get("source")},
        "confidence": {"kind": "medium", "untrusted": False,
                       "n_views": measured.get("n_views"),
                       "views_used": measured.get("views")},
        "bbox": measured.get("bbox"),
        "links": {}, "views": measured.get("views") or [],
        "notes": ["phase16 shape discovery"],
        "provenance": entry["new_object_provenance"],
    }
    _write(object_dir / "facts.json", facts)
    return {"plan_entry": entry, "object_dir": str(object_dir),
            "provenance": entry["new_object_provenance"]}


# ---------------------------------------------------------------------------
# escapes (A.2.3)
# ---------------------------------------------------------------------------

def escape_pixels(rendered_depth: np.ndarray, observed_depth: np.ndarray
                  ) -> np.ndarray:
    """Pixels where the model looks out (no surface) but the image sees one."""
    pred = np.asarray(rendered_depth, dtype=np.float32)
    obs = np.asarray(observed_depth, dtype=np.float32)
    model_absent = ~_valid(pred)
    return model_absent & _valid(obs)


def escape_fix_status(model_depth: np.ndarray, observed_depth: np.ndarray,
                      mask: np.ndarray,
                      *, tol_m: float = ESCAPE_DEPTH_AGREEMENT_M
                      ) -> dict[str, Any]:
    """An escape is fixed only when model agrees with views' depth <= 0.1 m.

    A view that is merely blocked (model surface present but far from the
    observed depth) is NOT fixed.
    """
    mask = np.asarray(mask, dtype=bool)
    pred = np.asarray(model_depth, dtype=np.float32)
    obs = np.asarray(observed_depth, dtype=np.float32)
    valid = mask & _valid(pred) & _valid(obs)
    total = int(mask.sum())
    if total == 0:
        return {"fixed": True, "agreement_fraction": 1.0,
                "median_abs_diff_m": 0.0, "n_pixels": 0, "blocked": False}
    if not valid.any():
        return {"fixed": False, "agreement_fraction": 0.0,
                "median_abs_diff_m": None, "n_pixels": 0, "blocked": True}
    diff = np.abs(pred[valid] - obs[valid])
    agree = diff <= float(tol_m)
    fraction = float(agree.sum()) / float(total)
    # Fixed requires the model to cover the region and agree within 0.1 m on
    # the overwhelming majority of pixels; a blocked view fails this.
    fixed = bool(fraction >= 0.5 and float(np.median(diff)) <= float(tol_m))
    return {"fixed": fixed, "agreement_fraction": fraction,
            "median_abs_diff_m": float(np.median(diff)),
            "n_pixels": int(valid.sum()),
            "blocked": bool(not fixed and valid.any()),
            "tol_m": float(tol_m)}


def escape_check(run_dir: str | Path, scene_input: str | Path, *,
                 depth_tol_m: float = ESCAPE_DEPTH_AGREEMENT_M,
                 min_pixels: int = 80
                 ) -> dict[str, Any]:
    """Raise room issues for views that look out of the model."""
    cmp = render_vs_observed(run_dir, scene_input)
    if not cmp.get("ok"):
        return {"ok": False, "reason": cmp.get("reason"), "issues": []}
    issues = []
    per_view = {}
    for name in cmp["views"]:
        pred = cmp["rendered"].get(name)
        obs = (cmp.get("observed_aligned") or {}).get(name)
        model_mask = (cmp.get("model_mask") or {}).get(name)
        view = cmp["cameras"].get(name)
        if pred is None or obs is None or view is None or model_mask is None:
            continue
        pred = np.asarray(pred, dtype=np.float32)
        obs = np.asarray(obs, dtype=np.float32)
        pixels = ((~model_mask) & _valid(obs)
                  & np.isfinite(pred) & (pred > 0))
        count = int(pixels.sum())
        per_view[name] = {"escape_pixels": count}
        if count < int(min_pixels):
            continue
        pts = _backproject_mask(pixels, obs, view)
        center = None
        if len(pts):
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            center = ((lo + hi) / 2.0).tolist()
        status = escape_fix_status(pred, obs, pixels, tol_m=depth_tol_m)
        issues.append({
            "kind": "room_escape",
            "owner": "room",
            "object_id": None,
            "view": name,
            "n_pixels": count,
            "center": center,
            "depth_agreement_m": float(depth_tol_m),
            "status": "open",
            "fix_status": status,
        })
    return {"ok": True, "issues": issues, "per_view": per_view,
            "depth_agreement_m": float(depth_tol_m)}


# ---------------------------------------------------------------------------
# camera check (A.2.3)
# ---------------------------------------------------------------------------

def two_consecutive_rounds_flag(history: Sequence[Mapping[str, float]],
                                *, multiplier: float = CAMERA_RESIDUAL_MULTIPLIER,
                                consecutive_rounds: int = CAMERA_CONSECUTIVE_ROUNDS
                                ) -> list[str]:
    """Views whose residual >= multiplier x scene median in consecutive rounds."""
    if len(history) < consecutive_rounds:
        return []
    recent = list(history)[-int(consecutive_rounds):]
    flagged: set[str] = set()
    for round_residuals in recent:
        values = [float(v) for v in round_residuals.values()
                  if v is not None and np.isfinite(float(v))]
        if not values:
            continue
        median = float(np.median(values))
        if median <= 0:
            continue
        bad = {name for name, value in round_residuals.items()
               if value is not None and float(value) >= multiplier * median}
        flagged = bad if not flagged else (flagged & bad)
    return sorted(flagged)


def floor_wall_residuals(rendered: Mapping[str, np.ndarray],
                         observed: Mapping[str, np.ndarray],
                         cameras: Mapping[str, Any],
                         *, tol_m: float = 0.01, min_inliers: int = 200
                         ) -> dict[str, Any]:
    """Per-view floor/wall residual: compare each view's own floor and walls
    with the scene's rendered depth on the same surfaces."""
    from p2s.measurement.planes import fit_planes
    from p2s.scene.room_structure import orbit_up

    up, _center = orbit_up(cameras)
    up = np.asarray(up, dtype=float)
    per_view: dict[str, Any] = {}
    for name in sorted(observed):
        pred = rendered.get(name)
        obs = observed.get(name)
        if pred is None or obs is None:
            continue
        view = {str(v["name"]): v for v in cameras.get("views") or []}.get(name)
        if view is None:
            continue
        obs_depth = np.asarray(obs, dtype=np.float32)
        pred_depth = np.asarray(pred, dtype=np.float32)
        if obs_depth.shape != pred_depth.shape:
            continue
        try:
            fitted = fit_planes({name: obs_depth}, [view], max_planes=3,
                                tol_m=tol_m, min_inliers=min_inliers)
        except Exception as exc:
            per_view[name] = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
            continue
        plane_masks = []
        for plane in fitted.get("planes") or []:
            normal = np.asarray(plane["normal"], dtype=float)
            cos_up = abs(float(normal @ up))
            if cos_up >= 0.9 or cos_up <= 0.2:
                offset = float(plane["offset"])
                norm = max(float(np.linalg.norm(normal)), 1e-9)
                # backproject valid pixels and select plane inliers
                valid = _valid(obs_depth)
                pts = _backproject_mask(valid, obs_depth, view)
                if len(pts) == 0:
                    continue
                dist = np.abs(pts @ (normal / norm) + offset / norm)
                vs, us = np.nonzero(valid)
                inlier_mask = np.zeros_like(valid, dtype=bool)
                sel = dist <= tol_m
                inlier_mask[vs[sel], us[sel]] = True
                if inlier_mask.any():
                    plane_masks.append(inlier_mask)
        if not plane_masks:
            per_view[name] = {"ok": True, "residual_m": None,
                              "floor_wall_pixels": 0}
            continue
        mask = np.zeros(obs_depth.shape, dtype=bool)
        for m in plane_masks:
            mask |= m
        both = mask & _valid(obs_depth) & _valid(pred_depth)
        residual = (float(np.median(np.abs(pred_depth[both] - obs_depth[both])))
                    if both.any() else None)
        per_view[name] = {
            "ok": True, "residual_m": residual,
            "floor_wall_pixels": int(both.sum()),
            "n_planes": len(plane_masks),
        }
    return {"ok": True, "up": up.tolist(), "per_view": per_view}


def camera_check(run_dir: str | Path, scene_input: str | Path, *,
                 residual_history: Sequence[Mapping[str, float]] | None = None,
                 multiplier: float = CAMERA_RESIDUAL_MULTIPLIER,
                 consecutive_rounds: int = CAMERA_CONSECUTIVE_ROUNDS,
                 floor_wall_tol_m: float = 0.10,
                 apply: bool = False) -> dict[str, Any]:
    """Camera check: residual history flagging + per-view floor/wall check."""
    from p2s.scene_loop.monitor import view_residuals  # local import

    cmp = render_vs_observed(run_dir, scene_input)
    if not cmp.get("ok"):
        return {"ok": False, "reason": cmp.get("reason"),
                "untrusted_views": [], "camera_issue_views": []}
    residuals = dict(cmp.get("residual_m") or {})
    history = [dict(h) for h in (residual_history or [])] + [residuals]
    camera_issue_views = two_consecutive_rounds_flag(
        history, multiplier=multiplier, consecutive_rounds=consecutive_rounds)
    cameras_doc = cmp.get("cameras_doc") or {
        "views": list((cmp.get("cameras") or {}).values())}
    fw = floor_wall_residuals(cmp["rendered"],
                              cmp.get("observed_aligned") or cmp["observed"],
                              cameras_doc)
    fw_vals = [float(info["residual_m"]) for info in
               (fw.get("per_view") or {}).values()
               if info.get("residual_m") is not None]
    fw_median = float(np.median(fw_vals)) if fw_vals else None
    fw_threshold = (max(float(floor_wall_tol_m), 3.0 * fw_median)
                    if fw_median is not None else float(floor_wall_tol_m))
    floor_wall_untrusted = sorted(
        name for name, info in (fw.get("per_view") or {}).items()
        if info.get("residual_m") is not None
        and float(info["residual_m"]) > fw_threshold)
    untrusted = sorted(set(camera_issue_views) | set(floor_wall_untrusted))
    payload = {
        "stage": "phase16_p3_camera_check",
        "ok": True,
        "residual_m": residuals,
        "residual_history": history,
        "scene_median_m": (float(np.median(list(residuals.values())))
                           if residuals else None),
        "multiplier": float(multiplier),
        "consecutive_rounds": int(consecutive_rounds),
        "camera_issue_views": camera_issue_views,
        "floor_wall": fw,
        "floor_wall_tol_m": float(floor_wall_tol_m),
        "floor_wall_untrusted_views": floor_wall_untrusted,
        "floor_wall_residual_median_m": fw_median,
        "floor_wall_residual_threshold_m": fw_threshold,
        "untrusted_views": untrusted,
    }
    if apply:
        _write(Path(run_dir) / "scene" / "camera_check.json", payload)
    return payload


def load_untrusted_views(run_dir: str | Path) -> list[str]:
    """Read the untrusted views written by the last camera check."""
    doc = _read(Path(run_dir) / "scene" / "camera_check.json")
    return [str(v) for v in (doc.get("untrusted_views") or [])]


def filter_untrusted_views(views: Iterable[Mapping[str, Any]],
                           untrusted: Iterable[str] | None) -> list[dict[str, Any]]:
    """Exclude untrusted views from a copy fit / measurement view list."""
    blocked = {str(v) for v in (untrusted or [])}
    out = []
    for view in views:
        name = str(view.get("name") or "")
        if name and name in blocked:
            continue
        out.append(dict(view))
    return out


def harness_room_issues(run_dir: str | Path,
                        scene_input: str | Path) -> dict[str, Any]:
    """Record escape issues in the issue ledger with owner=room (repair input)."""
    from p2s.scene_loop.issues import IssueLedger

    report = escape_check(run_dir, scene_input)
    ledger = IssueLedger(Path(run_dir) / "scene" / "issues.json")
    opened = []
    for issue in report.get("issues") or []:
        entry = ledger.open(
            "room_escape", None, views=[issue["view"]],
            detail={"owner": "room", "center": issue.get("center"),
                    "n_pixels": issue.get("n_pixels"),
                    "depth_agreement_m": issue.get("depth_agreement_m"),
                    "fix_status": issue.get("fix_status")})
        entry["owner"] = "room"
        opened.append(entry)
    ledger.save()
    return {"ok": report.get("ok"), "issues": report.get("issues") or [],
            "opened_issue_ids": [e.get("id") for e in opened],
            "owner": "room"}
