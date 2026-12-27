#!/usr/bin/env python3
"""Shared helpers for the Phase 19 P0 diagnostics (evaluation-side only).

All functions here read GT (masks/depth/boxes) only for evaluation-side
diagnostics; nothing returned is fed back to runtime artifacts.  Zero model
calls.
"""

from __future__ import annotations

import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
RUNS_P19 = DATA_ROOT / "runs_p19"
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
ORACLE_P4 = DATA_ROOT / "runs_p13" / "p4"
ORACLE_INPUT = ORACLE_P4 / "oracle_input"
ORACLE_P1 = ORACLE_P4 / "oracle_p1"
ORACLE_P2 = ORACLE_P4 / "oracle_p2"
ORACLE_ARM = ORACLE_P4 / "oracle_perception"
ORACLE_CACHE = ORACLE_P4 / "cache"
ORACLE_AUDIT = RUNS_P18 / "p0" / "oracle_arm_audit.json"
REPRO_RUN = DATA_ROOT / "runs_p12" / "p2"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
GT_DEPTH_CACHE = ORACLE_CACHE / "gt_depth"
SCENES = [
    "robocasa_layout02_style01", "robocasa_layout03_style01",
    "robocasa_layout04_style03", "robocasa_layout05_style05",
    "robocasa_layout06_style01", "robocasa_layout07_style07",
    "robocasa_layout08_style01", "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
VOXEL_M = 0.02
POINT_LOW_PCT = 5.0
POINT_HIGH_PCT = 95.0
OBJ_MIN_TOL_M = 0.10
SIZE_FRACTION = 0.25
P0_OUT = RUNS_P19 / "p0"


def now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def write_json(path: str | Path, payload: Any) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                            default=float) + "\n", encoding="utf-8")
    return p


# --------------------------------------------------------------------------
# plan / GT accessors
# --------------------------------------------------------------------------

def plan_map(scene: str, root: Path = OFF_ARM) -> dict[str, dict[str, Any]]:
    plan = read_json(root / scene / "scene" / "plan.json")
    return {str(e.get("object_id")): e for e in plan.get("objects") or []}


def gt_objects(scene: str) -> list[dict[str, Any]]:
    return read_json(GT_ROOT / scene / "gt_objects.json").get("objects") or []


def gt_by_id(scene: str) -> dict[str, dict[str, Any]]:
    return {str(o["id"]): o for o in gt_objects(scene)}


def gt_center(gt: dict[str, Any]) -> np.ndarray:
    lo = np.asarray(gt["bbox_min"], dtype=float)
    hi = np.asarray(gt["bbox_max"], dtype=float)
    if gt.get("center") is not None:
        return np.asarray(gt["center"], dtype=float)
    return (lo + hi) / 2.0


def gt_diag(gt: dict[str, Any]) -> float:
    lo = np.asarray(gt["bbox_min"], dtype=float)
    hi = np.asarray(gt["bbox_max"], dtype=float)
    return float(gt.get("diagonal") or np.linalg.norm(hi - lo))


def gt_tol(gt: dict[str, Any]) -> float:
    return max(SIZE_FRACTION * gt_diag(gt), OBJ_MIN_TOL_M)


def gt_views(scene: str) -> dict[str, dict[str, Any]]:
    cams = read_json(GT_ROOT / scene / "cameras.json")
    return {str(v["name"]): v for v in cams.get("views") or []}


def gt_depths(scene: str) -> dict[str, np.ndarray]:
    d = GT_DEPTH_CACHE / scene
    return {p.stem: np.load(p).astype(np.float64)
            for p in sorted(d.glob("*.npy"))}


def alignment(scene: str) -> dict[str, Any]:
    cached = read_json(ORACLE_CACHE / f"{scene}__umeyama.json")
    if cached:
        return cached
    from tools.phase8.gap_closure_eval import scene_similarity_alignment
    return scene_similarity_alignment(
        P2_ROOT / scene / "runtime_input" / "cameras.json",
        GT_ROOT / scene / "cameras.json")


def mapping0(scene: str, pmap: dict[str, Any] | None = None
             ) -> dict[str, str]:
    from tools.phase13.ceiling_arm_eval import _plan_to_gt_mapping
    pm = pmap if pmap is not None else plan_map(scene)
    return _plan_to_gt_mapping(scene, pm, ORACLE_CACHE)


def pred_boxes_mapping_source(scene: str) -> dict[str, dict[str, Any]]:
    """Delivered boxes from the same source as _plan_to_gt_mapping."""
    from tools.phase8.gap_closure_eval import (predicted_object_boxes,
                                               transform_box)
    raw = predicted_object_boxes(REPRO_RUN / scene / "scene" / "scene.xml")
    align = alignment(scene)
    return {oid: transform_box(box, align) for oid, box in raw.items()}


def delivered_boxes(root: Path, scene: str) -> dict[str, dict[str, Any]]:
    from tools.phase8.gap_closure_eval import (predicted_object_boxes,
                                               transform_box)
    raw = predicted_object_boxes(Path(root) / scene / "scene" / "scene.xml")
    align = alignment(scene)
    return {oid: transform_box(box, align) for oid, box in raw.items()}


def facts_box_center(root: Path, scene: str, oid: str
                     ) -> tuple[np.ndarray, dict[str, Any]] | None:
    """Facts bbox centre transformed to the GT frame via _alignment."""
    from tools.phase8.gap_closure_eval import transform_box
    facts = read_json(Path(root) / scene / "objects" / oid / "facts.json")
    bbox = facts.get("bbox") or {}
    if bbox.get("min") is None or bbox.get("max") is None:
        return None
    tb = transform_box({"min": bbox["min"], "max": bbox["max"]},
                       alignment(scene))
    return np.asarray(tb["center"], dtype=float), tb


# --------------------------------------------------------------------------
# oracle audit flaw sets
# --------------------------------------------------------------------------

def flaw_sets(audit_path: Path = ORACLE_AUDIT
              ) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """(scene, plan_object_id) sets for flaw_1 fallback and flaw_2 shared."""
    audit = read_json(audit_path)
    fallback: set[tuple[str, str]] = set()
    for row in audit.get("rows") or []:
        if row.get("runtime_mask_fallback"):
            fallback.add((str(row["scene_id"]), str(row["object_id"])))
    shared: set[tuple[str, str]] = set()
    for group in ((audit.get("flaw_2_shared_gt_masks") or {})
                  .get("groups") or []):
        sc = str(group.get("scene_id"))
        for _gid, oids in (group.get("shared_gt_mask") or {}).items():
            if len(oids) > 1:
                for oid in oids:
                    shared.add((sc, str(oid)))
    return fallback, shared


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------

def robust_box_center(points: np.ndarray, low: float = POINT_LOW_PCT,
                      high: float = POINT_HIGH_PCT
                      ) -> np.ndarray | None:
    if points is None or len(points) == 0:
        return None
    lo = np.percentile(points, low, axis=0)
    hi = np.percentile(points, high, axis=0)
    return (lo + hi) / 2.0


def robust_box(points: np.ndarray, low: float = POINT_LOW_PCT,
               high: float = POINT_HIGH_PCT, min_points: int = 1
               ) -> tuple[np.ndarray, np.ndarray] | None:
    if points is None or len(points) < min_points:
        return None
    lo = np.percentile(points, low, axis=0)
    hi = np.percentile(points, high, axis=0)
    return lo, hi


def voxel_keys_raw(points: np.ndarray,
                   voxel_m: float = VOXEL_M) -> np.ndarray:
    if points is None or len(points) == 0:
        return np.zeros(0, dtype=np.int64)
    pts = np.asarray(points, dtype=float)
    finite = np.isfinite(pts).all(axis=1)
    vox = np.zeros((len(pts), 3), dtype=np.int64)
    if not finite.any():
        return np.zeros(0, dtype=np.int64)
    voxf = np.floor(pts[finite] / float(voxel_m)).astype(np.int64)
    vx = np.clip(voxf[:, 0], -524288, 524287) + 524288
    vy = np.clip(voxf[:, 1], -524288, 524287) + 524288
    vz = np.clip(voxf[:, 2], -524288, 524287) + 524288
    return (vx << 40) | (vy << 20) | vz


def voxel_keys(points: np.ndarray, voxel_m: float = VOXEL_M) -> np.ndarray:
    return np.unique(voxel_keys_raw(points, voxel_m))


def voxel_overlap(va: np.ndarray, vb: np.ndarray) -> dict[str, float | int]:
    na, nb = int(len(va)), int(len(vb))
    if na == 0 or nb == 0:
        return {"inter": 0, "union": na + nb, "iou": 0.0,
                "containment": 0.0, "n_voxels_a": na, "n_voxels_b": nb}
    inter = int(np.intersect1d(va, vb, assume_unique=True).size)
    union = na + nb - inter
    iou = float(inter / union) if union else 0.0
    containment = float(inter / min(na, nb)) if min(na, nb) else 0.0
    return {"inter": inter, "union": union, "iou": iou,
            "containment": containment, "n_voxels_a": na, "n_voxels_b": nb}


def backproject_masks(masks: dict[str, np.ndarray],
                      depths: dict[str, np.ndarray],
                      views: dict[str, dict[str, Any]]
                      ) -> dict[str, np.ndarray]:
    """Per-view back-projected points for boolean masks (GT or runtime depth)."""
    from p2s.measurement.carving import backproject_view
    out: dict[str, np.ndarray] = {}
    for name in sorted(masks):
        mask = np.asarray(masks[name], dtype=bool)
        depth = depths.get(name)
        view = views.get(name)
        if depth is None or view is None or mask.shape != depth.shape:
            continue
        valid = mask & np.isfinite(depth) & (depth > 1e-6)
        if not valid.any():
            continue
        pts = backproject_view(valid, depth, view)
        pts = pts[np.isfinite(pts).all(axis=1)]
        if len(pts):
            out[name] = pts
    return out


def load_sam_masks(scene: str, oid: str,
                   root: Path = OFF_ARM) -> dict[str, np.ndarray]:
    md = Path(root) / scene / "objects" / oid / "evidence" / "mask"
    if not md.is_dir():
        return {}
    out = {}
    for mp in sorted(md.glob("*.npy")):
        try:
            out[mp.stem] = np.load(mp).astype(bool)
        except (OSError, ValueError):
            continue
    return out


def gt_masks_points(scene: str) -> tuple[dict[str, dict[str, np.ndarray]],
                                         dict[str, dict[str, np.ndarray]]]:
    from tools.phase17.identity_binding_audit import _gt_masks_for_scene
    return _gt_masks_for_scene(scene)


def depth_region_mask(depth: np.ndarray, percentile: float = 80.0
                      ) -> np.ndarray:
    """Per-view near-surface mask used by recheck when SAM is empty."""
    valid = np.isfinite(depth) & (depth > 0.1)
    if not valid.any():
        return valid
    cutoff = float(np.percentile(depth[valid], percentile))
    return valid & (depth <= cutoff)
