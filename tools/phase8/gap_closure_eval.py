#!/usr/bin/env python3
"""Phase 8 P5/P6/P7 shared: paired paper-metric evaluation of P3 run arms.

Consumes the P3 run structure (full arm at the scene run dir; derived arms at
``derived/<arm>/``) and computes the P1 paper metric stack:

* placement Obj@25% / Pair@10cm / OCD — evaluation-side similarity alignment
  from estimated cameras to GT cameras (Umeyama on the 16 camera centres,
  eval-only; never fed back), predicted objects assigned to semantically
  compatible GT objects by box proximity and merged per GT object (E.3.3);
* Closed (paper E.7 delivered surface-area weighting; coverage-penalty
  report-only variant using GT box areas, disclosed);
* paper E.6 P-Pen (manifold3d d>0.005, all link pairs no exemption; primary
  link-pair percent + object-pair percent) and state-union penetrating
  objects (``--state-mode all`` for F6 ②);
* v1 Table 5 P-Pen variant (object constituent-part self-intersection;
  delta comparison only, absolute values not comparable);
* Scene DINOv3 (16 fixed view IDs; prediction rendered with the estimated
  runtime cameras; reference = raw RGB-only package RGB);
* optional MLLM judge (gpt-6-luna; soft comparison only);
* interaction test (free-object push etc.) for disclosure.

All GT reads are evaluation-side only; run directories and raw input packages
are never modified except the evaluation output directory.
"""

from __future__ import annotations

import os
os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import datetime as _dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_SCENE_ROOT = Path("/mnt/E/pixel2sim/scenes_p8")
DEFAULT_P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
ARMS = ("full", "w_o_fitting", "w_o_repair", "w_o_both")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# camera similarity alignment (evaluation side only)
# --------------------------------------------------------------------------

def scene_similarity_alignment(estimated_cameras: Path, gt_cameras: Path) -> dict[str, Any]:
    from tools.phase8.eval_camera_quality import _center_and_rotation, umeyama_similarity

    est = _read_json(estimated_cameras)
    gt = _read_json(gt_cameras)
    est_views = {str(v["name"]): v for v in est.get("views") or []}
    gt_views = {str(v["name"]): v for v in gt.get("views") or []}
    names = [n for n in gt_views if n in est_views]
    if not names:
        raise ValueError("no common camera views for alignment")
    src = np.stack([_center_and_rotation(est_views[n])[0] for n in names])
    dst = np.stack([_center_and_rotation(gt_views[n])[0] for n in names])
    result = umeyama_similarity(src, dst)
    result["views"] = names
    return result


# --------------------------------------------------------------------------
# predicted object boxes
# --------------------------------------------------------------------------

def predicted_object_boxes(scene_xml: str | Path) -> dict[str, dict[str, Any]]:
    """World-frame visual-geometry AABB per delivered object in scene.xml."""
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    boxes: dict[str, dict[str, Any]] = {}
    for geom_id in range(int(model.ngeom)):
        is_visual = int(model.geom_group[geom_id]) == 2 or (
            int(model.geom_contype[geom_id]) == 0
            and int(model.geom_conaffinity[geom_id]) == 0)
        if not is_visual:
            continue
        body_id = int(model.geom_bodyid[geom_id])
        body = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" not in body or body.startswith(("p8_backdrop", "room__")):
            continue
        object_id = body.split("__", 1)[0]
        aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
        center = aabb[:3]
        half = aabb[3:]
        corners = np.asarray([[center[0] + sx * half[0],
                               center[1] + sy * half[1],
                               center[2] + sz * half[2]]
                              for sx in (-1, 1) for sy in (-1, 1)
                              for sz in (-1, 1)])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id], dtype=float)
        lo, hi = world.min(axis=0), world.max(axis=0)
        entry = boxes.get(object_id)
        if entry is None:
            boxes[object_id] = {"min": lo.tolist(), "max": hi.tolist()}
        else:
            entry["min"] = np.minimum(entry["min"], lo).tolist()
            entry["max"] = np.maximum(entry["max"], hi).tolist()
    for entry in boxes.values():
        lo, hi = np.asarray(entry["min"]), np.asarray(entry["max"])
        entry["center"] = ((lo + hi) / 2.0).tolist()
        entry["size"] = (hi - lo).tolist()
    return boxes


def transform_box(box: Mapping[str, Any], alignment: Mapping[str, Any]
                  ) -> dict[str, Any]:
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    lo, hi = np.asarray(box["min"], dtype=float), np.asarray(box["max"], dtype=float)
    corners = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                          for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    world = s * (corners @ R.T) + t
    lo_t, hi_t = world.min(axis=0), world.max(axis=0)
    return {"min": lo_t.tolist(), "max": hi_t.tolist(),
            "center": ((lo_t + hi_t) / 2.0).tolist(),
            "size": (hi_t - lo_t).tolist()}


def _box_distance(center_a: np.ndarray, box_b: Mapping[str, Any]) -> float:
    lo = np.asarray(box_b.get("min", box_b.get("bbox_min")), dtype=float)
    hi = np.asarray(box_b.get("max", box_b.get("bbox_max")), dtype=float)
    outside = np.maximum(0.0, np.maximum(lo - center_a, center_a - hi))
    if np.any(outside > 0):
        return float(np.linalg.norm(outside))
    return 0.0


def _is_free_entry(entry: Mapping[str, Any] | None, object_id: str) -> bool:
    if entry is not None and entry.get("free"):
        return True
    if object_id.startswith("p3_free"):
        return True
    text = " ".join(str((entry or {}).get(key) or "") for key in (
        "category", "description", "segmentation_prompt", "object_id")).lower()
    return ("small box" in text or "small cylinder" in text
            or object_id.startswith("free_"))


# Phase 10 P0 instrument correction (design ruling 2026-12-24, "instrument
# fix" protocol): E.3.3 assigns predicted components to *semantically
# compatible* GT objects by proximity.  Phase 8's implementation only checked
# the free flag and silently broke containment ties by GT row order (large GT
# boxes swallowed many predictions).  The table below maps each GT category
# to the set of plan categories semantically compatible with it.  Categories
# not listed are treated as compatible only with an exact string match.
SEMANTIC_COMPATIBILITY: dict[str, set[str]] = {
    "kitchen cabinet": {
        "cabinet", "kitchen cabinet", "kitchen cabinets", "wall cabinet",
        "wall cabinets", "kitchen island", "island", "range", "kitchen range",
        "range hood", "microwave", "oven", "oven and microwave",
        "oven and microwave stack", "built-in oven and microwave",
        "kitchen sink", "sink", "stovetop", "cooktop",
        "cooktop and range hood", "countertop", "kitchen counter",
        "sink counter",
    },
    "kitchen counter": {
        "kitchen counter", "countertop", "sink counter", "kitchen sink",
        "sink", "stovetop", "cooktop", "cooktop and range hood",
        "kitchen island", "range", "kitchen range",
    },
    "refrigerator": {"refrigerator"},
    "dishwasher": {"dishwasher"},
    "oven": {
        "oven", "range", "kitchen range", "oven and microwave",
        "oven and microwave stack", "built-in oven and microwave",
        "cooktop", "stovetop", "cooktop and range hood",
    },
    "coffee machine": {"coffee machine"},
    "small box": {"box", "small box", "p3_free_box"},
    "small cylinder": {"cylinder", "small cylinder", "p3_free_cylinder"},
}


def _category_compatible(pred_entry: Mapping[str, Any] | None, pred_id: str,
                         gt_row: Mapping[str, Any]) -> bool:
    """E.3.3 semantic compatibility between a prediction and a GT object."""
    pcat = str((pred_entry or {}).get("category") or "").strip().lower()
    gcat = str(gt_row.get("category") or "").strip().lower()
    if not pcat or not gcat:
        return True
    if pcat == gcat:
        return True
    if gcat in SEMANTIC_COMPATIBILITY:
        return pcat in SEMANTIC_COMPATIBILITY[gcat]
    return False


def _box_iou(box_a: Mapping[str, Any], gt_row: Mapping[str, Any]) -> float:
    a_lo = np.asarray(box_a.get("min", box_a.get("bbox_min")), dtype=float)
    a_hi = np.asarray(box_a.get("max", box_a.get("bbox_max")), dtype=float)
    g_lo = np.asarray(gt_row.get("bbox_min", gt_row.get("min")), dtype=float)
    g_hi = np.asarray(gt_row.get("bbox_max", gt_row.get("max")), dtype=float)
    lo = np.maximum(a_lo, g_lo)
    hi = np.minimum(a_hi, g_hi)
    inter = float(np.prod(np.maximum(hi - lo, 0.0)))
    va = float(np.prod(np.maximum(a_hi - a_lo, 1e-9)))
    vb = float(np.prod(np.maximum(g_hi - g_lo, 1e-9)))
    return float(inter / (va + vb - inter + 1e-12))


def assign_predictions_to_gt(
    gt_objects: Sequence[Mapping[str, Any]],
    predicted: Mapping[str, Mapping[str, Any]],
    plan_objects: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    version: str = "semantic_v2",
) -> dict[str, Any]:
    """E.3.3 semantic-compatible proximity assignment + per-GT merging.

    ``version="semantic_v2"`` (Phase 10 primary instrument): category
    compatibility table + containment tie-break by box IoU then stable GT
    order.  ``version="v1_legacy"`` reproduces the Phase 8/9 instrument
    (free-flag only, distance-only, row-order tie) for dual-column disclosure.
    """
    if version not in ("semantic_v2", "v1_legacy"):
        raise ValueError(f"unknown assignment version: {version!r}")
    gt_rows = [dict(item) for item in gt_objects]
    plan_objects = dict(plan_objects or {})
    assignments: dict[str, list[str]] = {str(row["id"]): [] for row in gt_rows}
    unassigned: list[str] = []
    for pred_id, pred_box in sorted(predicted.items()):
        pred_entry = plan_objects.get(pred_id)
        pred_free = _is_free_entry(pred_entry, pred_id)
        center = np.asarray(pred_box["center"], dtype=float)
        best = None
        for index, row in enumerate(gt_rows):
            gt_free = bool(row.get("free"))
            if pred_free != gt_free:
                continue
            if version == "semantic_v2" and not _category_compatible(
                    pred_entry, pred_id, row):
                continue
            distance = _box_distance(center, row)
            if version == "semantic_v2":
                key = (distance, -_box_iou(pred_box, row), index)
            else:
                key = (distance, index)
            if best is None or key < best[0]:
                best = (key, str(row["id"]))
        if best is None:
            unassigned.append(pred_id)
            continue
        assignments[best[1]].append(pred_id)
    merged: dict[str, dict[str, Any]] = {}
    for row in gt_rows:
        gt_id = str(row["id"])
        ids = assignments.get(gt_id) or []
        if not ids:
            continue
        los = [np.asarray(predicted[pid]["min"], dtype=float) for pid in ids]
        his = [np.asarray(predicted[pid]["max"], dtype=float) for pid in ids]
        lo = np.min(np.stack(los), axis=0)
        hi = np.max(np.stack(his), axis=0)
        merged[gt_id] = {
            "id": gt_id,
            "center": ((lo + hi) / 2.0).tolist(),
            "bbox_min": lo.tolist(), "bbox_max": hi.tolist(),
            "components": ids,
        }
    return {"merged": merged, "assignments": assignments,
            "unassigned": unassigned,
            "unmatched_gt": [str(row["id"]) for row in gt_rows
                             if not assignments.get(str(row["id"]))],
            "version": version}


# --------------------------------------------------------------------------
# evaluation
# --------------------------------------------------------------------------

def _scene_alignment(est_cameras: Path, gt_cameras: Path, p2_dir: Path,
                     gt_dir: Path, method: str) -> dict[str, Any]:
    """Evaluation-side runtime->GT frame alignment (Phase 10 instruments)."""
    if method == "umeyama":
        return scene_similarity_alignment(est_cameras, gt_cameras)
    if method in ("plane_anchored", "plane_anchored_or_umeyama"):
        from p2s.metrics.alignment import align_plane_anchored, gt_floor_plane_z

        est = _read_json(est_cameras)
        gt = _read_json(gt_cameras)
        depth_dir = p2_dir / "runtime_input" / "depth"
        depths = {}
        if depth_dir.is_dir():
            import numpy as np

            for path in sorted(depth_dir.glob("*.npy")):
                depths[path.stem] = np.load(path)
        gt_xml = gt_dir / "scene.xml"
        floor_z = gt_floor_plane_z(str(gt_xml)) if gt_xml.exists() else 0.0
        return align_plane_anchored(est, gt, depths, gt_floor_z=floor_z)
    raise ValueError(f"unknown alignment method: {method!r}")


def evaluate_run(run_dir: str | Path, *, scene_id: str,
                 scene_dir: str | Path, p2_dir: str | Path,
                 gt_dir: str | Path, arm: str = "full",
                 state_mode: str = "rest",
                 mllm: bool = False, mllm_repeats: int = 1,
                 out: str | Path | None = None,
                 alignment_method: str = "plane_anchored",
                 assignment_version: str = "semantic_v2") -> dict[str, Any]:
    from p2s.metrics.closure import scene_closure_from_run
    from p2s.metrics.placement import evaluate_placement
    from p2s.metrics.ppen_paper import evaluate_scene, evaluate_scene_v1
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3

    run_dir = Path(run_dir)
    scene_dir = Path(scene_dir)
    p2_dir = Path(p2_dir)
    gt_dir = Path(gt_dir)
    xml = run_dir / "scene" / "scene.xml"
    result: dict[str, Any] = {
        "stage": "phase8_eval",
        "arm": arm,
        "scene_id": scene_id,
        "run_dir": str(run_dir),
        "evaluated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "errors": [],
    }
    plan_path = run_dir / "scene" / "plan.json"
    plan = _read_json(plan_path) if plan_path.exists() else {}
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    planned_ids = [str(e.get("object_id")) for e in plan.get("objects") or []]
    result["planned_objects"] = len(planned_ids)

    # --- alignment (eval-only) -------------------------------------------
    est_cameras = p2_dir / "runtime_input" / "cameras.json"
    if not est_cameras.exists():
        est_cameras = p2_dir / "estimated_cameras.json"
    gt_cameras = gt_dir / "cameras.json"
    alignment = _scene_alignment(est_cameras, gt_cameras, p2_dir, gt_dir,
                                 alignment_method)
    result["gt_alignment"] = alignment
    result["alignment_method"] = alignment.get("method", alignment_method)
    result["assignment_version"] = assignment_version

    # --- placement -------------------------------------------------------
    gt_objects = (_read_json(gt_dir / "gt_objects.json").get("objects")
                  if (gt_dir / "gt_objects.json").exists() else [])
    predicted: dict[str, dict[str, Any]] = {}
    if xml.exists():
        try:
            raw_boxes = predicted_object_boxes(xml)
            predicted = {oid: transform_box(box, alignment)
                         for oid, box in raw_boxes.items()}
        except Exception as exc:
            result["errors"].append(f"predicted boxes: {type(exc).__name__}: {exc}")
    assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                          version=assignment_version)
    result["predicted_objects_in_gt_frame"] = predicted
    result["assignment"] = {
        "assignments": assignment["assignments"],
        "unassigned": assignment["unassigned"],
        "unmatched_gt": assignment["unmatched_gt"],
    }
    placement = evaluate_placement(gt_objects, assignment["merged"])
    result["placement"] = {
        "obj_at_25": placement["obj_at_25"],
        "pair_at_10cm": placement["pair_at_10cm"],
        "ocd_cm": placement["ocd_cm"],
        "matched_objects": placement["matched_objects"],
        "total_gt_objects": placement["total_gt_objects"],
    }
    result["placement_details"] = {
        "obj_at_25": placement["obj_at_25_details"],
        "pair_at_10cm": placement["pair_at_10cm_details"],
        "ocd": placement["ocd_details"],
    }

    # --- Closed ----------------------------------------------------------
    gt_box_areas = {}
    for row in gt_objects:
        lo, hi = np.asarray(row["bbox_min"]), np.asarray(row["bbox_max"])
        size = np.maximum(hi - lo, 0.0)
        gt_box_areas[str(row["id"])] = float(
            2.0 * (size[0] * size[1] + size[0] * size[2] + size[1] * size[2]))
    delivered_ids = set(predicted)
    missing_gt_areas = {}
    for row in gt_objects:
        gt_id = str(row["id"])
        comps = assignment["assignments"].get(gt_id) or []
        if not any(cid in delivered_ids for cid in comps):
            missing_gt_areas[gt_id] = gt_box_areas[gt_id]
    closure = scene_closure_from_run(
        run_dir, delivered_objects=[str(row["id"]) for row in gt_objects],
        gt_areas=gt_box_areas)
    # Recompute coverage penalty from GT-assignment-aware missing GT areas.
    primary = closure
    passing_area = float(primary.get("passing_area") or 0.0)
    total_area = float(primary.get("total_area") or 0.0)
    missing_area = float(sum(missing_gt_areas.values()))
    denom = total_area + missing_area
    result["closed"] = {
        "primary_percent": primary.get("closed_percent"),
        "passing_area": passing_area,
        "total_delivered_area": total_area,
        "passing_mesh_count": primary.get("passing_mesh_count"),
        "mesh_count": primary.get("mesh_count"),
        "coverage_penalty": {
            "closed_percent": (100.0 * passing_area / denom) if denom > 0 else None,
            "missing_gt_area": missing_area,
            "gt_area_source": "gt_bbox_surface_area",
            "missing_gt_ids": sorted(missing_gt_areas),
            "report_only": True,
        },
        "meshes": primary.get("meshes"),
    }

    # --- penetration metrics --------------------------------------------
    if xml.exists():
        try:
            paper_ppen = evaluate_scene(xml, state_mode=state_mode)
            result["ppen_paper"] = {
                "state_mode": state_mode,
                "ppen_percent": paper_ppen.get("ppen_percent"),
                "object_pair_percent": paper_ppen.get("object_pair_percent"),
                "penetrating_objects_rest":
                    paper_ppen.get("penetrating_objects_rest"),
                "penetrating_objects_any":
                    paper_ppen.get("penetrating_objects_any"),
                "n_penetrating_objects_any": len(
                    paper_ppen.get("penetrating_objects_any") or []),
                "rest": paper_ppen.get("rest"),
                "states": paper_ppen.get("states"),
                "unmeasured_components": paper_ppen.get("unmeasured_components"),
                "objects": paper_ppen.get("objects"),
            }
        except Exception as exc:
            result["errors"].append(f"ppen_paper: {type(exc).__name__}: {exc}")
        try:
            result["ppen_v1"] = evaluate_scene_v1(xml)
        except Exception as exc:
            result["errors"].append(f"ppen_v1: {type(exc).__name__}: {exc}")
    else:
        result["errors"].append("scene.xml missing in run dir")

    # --- Scene DINOv3 ----------------------------------------------------
    try:
        pred_rgb_dir = run_dir / "evaluation" / "rgb16"
        dino = evaluate_scene_dinov3(
            scene_dir, run_dir, cameras_path=est_cameras,
            out_dir=pred_rgb_dir)
        result["scene_dinov3"] = {
            "value": dino.get("scene_dinov3"),
            "n_pairs": dino.get("n_pairs"),
            "per_view": dino.get("per_view"),
            "errors": dino.get("errors"),
            "prediction_cameras": str(est_cameras),
        }
        if mllm:
            from p2s.metrics.mllm_score import judge_scene

            judged = judge_scene(scene_dir, pred_rgb_dir,
                                 repeats=int(mllm_repeats))
            result["mllm"] = judged
    except Exception as exc:
        result["errors"].append(f"scene_dinov3: {type(exc).__name__}: {exc}")

    # --- interaction test (disclosure) ----------------------------------
    if xml.exists():
        try:
            import importlib.util

            path = ROOT / "tools" / "phase3_interaction_test.py"
            spec = importlib.util.spec_from_file_location("p3_interaction", path)
            module = importlib.util.module_from_spec(spec)
            assert spec.loader is not None
            spec.loader.exec_module(module)
            free_ids = [str(e.get("object_id")) for e in plan.get("objects") or []
                        if e.get("free") or str(e.get("object_id")).startswith("p3_free")]
            inter = module.run(str(xml), free_objects=set(free_ids), anchored=False)
            result["interaction"] = {
                "ok": inter.get("ok"),
                "joints_checked": inter.get("joints_checked"),
                "free_bodies_pushed": inter.get("free_bodies_pushed"),
                "failures": inter.get("failures"),
            }
        except Exception as exc:
            result["errors"].append(f"interaction: {type(exc).__name__}: {exc}")

    out_path = Path(out) if out else run_dir / "evaluation" / f"metrics_{arm}.json"
    _write_json(out_path, result)
    result["metrics_path"] = str(out_path)
    return result


def evaluate_arms(full_run_dir: str | Path, *, scene_id: str,
                  scene_dir: str | Path, p2_dir: str | Path,
                  gt_dir: str | Path, state_mode: str = "rest",
                  mllm: bool = False, mllm_repeats: int = 1,
                  alignment_method: str = "plane_anchored",
                  assignment_version: str = "semantic_v2") -> dict[str, Any]:
    full_run_dir = Path(full_run_dir)
    summary: dict[str, Any] = {"scene_id": scene_id, "arms": {}}
    for arm in ARMS:
        run_dir = full_run_dir if arm == "full" else full_run_dir / "derived" / arm
        if not (run_dir / "scene" / "scene.xml").exists():
            summary["arms"][arm] = {"missing": str(run_dir)}
            continue
        metrics = evaluate_run(run_dir, scene_id=scene_id, scene_dir=scene_dir,
                               p2_dir=p2_dir, gt_dir=gt_dir, arm=arm,
                               state_mode=state_mode, mllm=mllm,
                               mllm_repeats=mllm_repeats,
                               alignment_method=alignment_method,
                               assignment_version=assignment_version)
        summary["arms"][arm] = {
            "metrics_path": metrics.get("metrics_path"),
            "placement": metrics.get("placement"),
            "closed_primary": (metrics.get("closed") or {}).get("primary_percent"),
            "closed_coverage": ((metrics.get("closed") or {}).get(
                "coverage_penalty") or {}).get("closed_percent"),
            "ppen_paper_percent": (metrics.get("ppen_paper") or {}).get("ppen_percent"),
            "ppen_object_pair_percent": (metrics.get("ppen_paper") or {}).get(
                "object_pair_percent"),
            "penetrating_objects_any": (metrics.get("ppen_paper") or {}).get(
                "penetrating_objects_any"),
            "ppen_v1_percent": (metrics.get("ppen_v1") or {}).get("ppen_v1_percent"),
            "scene_dinov3": (metrics.get("scene_dinov3") or {}).get("value"),
            "interaction_ok": (metrics.get("interaction") or {}).get("ok"),
            "errors": metrics.get("errors"),
        }
    out = full_run_dir / "evaluation" / "arms_summary.json"
    _write_json(out, summary)
    summary["path"] = str(out)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("arm", help="evaluate one arm run directory")
    one.add_argument("--run-dir", required=True)
    one.add_argument("--arm", default="full")
    one.add_argument("--scene-id", required=True)
    one.add_argument("--scene-dir", default=None)
    one.add_argument("--p2-dir", default=None)
    one.add_argument("--gt-dir", default=None)
    one.add_argument("--state-mode", default="rest", choices=["rest", "all"])
    one.add_argument("--mllm", action="store_true")
    one.add_argument("--mllm-repeats", type=int, default=1)
    one.add_argument("--alignment-method", default="plane_anchored",
                     choices=["umeyama", "plane_anchored"])
    one.add_argument("--assignment-version", default="semantic_v2",
                     choices=["semantic_v2", "v1_legacy"])
    one.add_argument("--out", default=None)
    arms = sub.add_parser("arms", help="evaluate full + derived arms of one scene")
    arms.add_argument("--full-run-dir", required=True)
    arms.add_argument("--scene-id", required=True)
    arms.add_argument("--scene-dir", default=None)
    arms.add_argument("--p2-dir", default=None)
    arms.add_argument("--gt-dir", default=None)
    arms.add_argument("--state-mode", default="rest", choices=["rest", "all"])
    arms.add_argument("--mllm", action="store_true")
    arms.add_argument("--mllm-repeats", type=int, default=1)
    arms.add_argument("--alignment-method", default="plane_anchored",
                      choices=["umeyama", "plane_anchored"])
    arms.add_argument("--assignment-version", default="semantic_v2",
                      choices=["semantic_v2", "v1_legacy"])
    args = parser.parse_args(argv)
    scene_id = args.scene_id
    scene_dir = Path(args.scene_dir or (DEFAULT_SCENE_ROOT / scene_id))
    p2_dir = Path(args.p2_dir or (DEFAULT_P2_ROOT / scene_id))
    gt_dir = Path(args.gt_dir or (DEFAULT_SCENE_ROOT / "_gt" / scene_id))
    if args.command == "arm":
        result = evaluate_run(
            args.run_dir, scene_id=scene_id, scene_dir=scene_dir, p2_dir=p2_dir,
            gt_dir=gt_dir, arm=args.arm, state_mode=args.state_mode,
            mllm=args.mllm, mllm_repeats=args.mllm_repeats, out=args.out,
            alignment_method=args.alignment_method,
            assignment_version=args.assignment_version)
        print(json.dumps({
            "metrics_path": result.get("metrics_path"),
            "placement": result.get("placement"),
            "closed": {k: (result.get("closed") or {}).get(k) for k in (
                "primary_percent", "mesh_count", "passing_mesh_count")},
            "ppen_paper": {k: (result.get("ppen_paper") or {}).get(k) for k in (
                "ppen_percent", "object_pair_percent", "penetrating_objects_any")},
            "ppen_v1_percent": (result.get("ppen_v1") or {}).get("ppen_v1_percent"),
            "scene_dinov3": (result.get("scene_dinov3") or {}).get("value"),
            "errors": result.get("errors"),
        }, indent=2, ensure_ascii=False, default=float))
        return 0
    summary = evaluate_arms(
        args.full_run_dir, scene_id=scene_id, scene_dir=scene_dir,
        p2_dir=p2_dir, gt_dir=gt_dir, state_mode=args.state_mode,
        mllm=args.mllm, mllm_repeats=args.mllm_repeats,
        alignment_method=args.alignment_method,
        assignment_version=args.assignment_version)
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
