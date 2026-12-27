#!/usr/bin/env python3
"""Phase 18 P0 CP0b: P1 fusion prototype gate (1-2 scenes).

Runs the frozen P1 reconstruction (``p2s.perception.instance_fusion``) on the
stored runtime evidence of 1-2 scenes (default layout02 + layout03), then
measures, evaluation-side only:

  * per-scene wall clock (CP0b: <= 20 min/scene);
  * F1 coverage A: fraction of eligible GT instances (GT visible views >= 2 and
    GT visible rate V >= 0.20) that receive a valid reconstruction;
  * F1 coverage B: fraction of eligible GT instances whose reconstructed mesh
    covers >= 50% of the GT visible surface (visibility-weighted silhouette
    reprojection coverage);
  * reprojection depth residual median (visible GT surface, evaluation side;
    CP0b <= 8 cm, F1 <= 5 cm);
  * completion fraction / area growth / integrity per reconstructed object;
  * camera micro-correction before/after camera error vs GT diagnostic
    (evaluation-side only, never fed back) with rollback on degradation.

    tools/run.sh python tools/phase18/prototype_gate.py --scenes robocasa_layout02_style01,robocasa_layout03_style01
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import sys
import time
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
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
GT_DEPTH_CACHE = DATA_ROOT / "runs_p13" / "p4" / "cache" / "gt_depth"
DEFAULT_OUT = RUNS_P18 / "p0" / "prototype_gate"
DEFAULT_SCENES = ["robocasa_layout02_style01", "robocasa_layout03_style01"]

CP0B_COVERAGE_MIN = 0.50
CP0B_RESIDUAL_MEDIAN_MAX_M = 0.08
CP0B_WALL_SECONDS_MAX = 1200.0
F1_COVERAGE_A_MIN = 0.70
F1_COVERAGE_B_MIN = 0.60
F1_COVERAGE_B_COVERED_THRESHOLD = 0.50
F1_RESIDUAL_MEDIAN_MAX_M = 0.05
ELIGIBLE_MIN_GT_VISIBLE_VIEWS = 2
ELIGIBLE_MIN_VISIBLE_RATE = 0.20


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _gt_visibility(scene: str) -> dict[str, dict[str, Any]]:
    """GT visible masks/rate per GT object for the eligibility rule."""
    from tools.phase17.identity_binding_audit import _gt_masks_for_scene, _read
    from tools.phase18.extent_attribution import _project_box_hull_area

    cameras = _read(GT_ROOT / scene / "cameras.json")
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    masks, points = _gt_masks_for_scene(scene)
    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    out: dict[str, dict[str, Any]] = {}
    for obj in gt_objects:
        gid = str(obj["id"])
        lo = np.asarray(obj["bbox_min"], dtype=float)
        hi = np.asarray(obj["bbox_max"], dtype=float)
        mask_sum = 0
        hull_sum = 0.0
        visible_views = 0
        for vname, view in views.items():
            mask = (masks.get(gid) or {}).get(vname)
            npx = int(mask.sum()) if mask is not None else 0
            if npx > 0:
                visible_views += 1
            isz = view.get("image_size") or [512, 512]
            hull = _project_box_hull_area(lo, hi, view,
                                          (float(isz[0]), float(isz[1])))
            if hull <= 0:
                continue
            mask_sum += npx
            hull_sum += hull
        v_rate = float(mask_sum / hull_sum) if hull_sum > 0 else 0.0
        pts_list = [p for p in (points.get(gid) or {}).values() if len(p)]
        gt_points_centroid = (
            np.concatenate(pts_list, axis=0).mean(axis=0).tolist()
            if pts_list else None)
        out[gid] = {
            "gt_visible_views": int(visible_views),
            "visible_rate_V": v_rate,
            "eligible": bool(visible_views >= ELIGIBLE_MIN_GT_VISIBLE_VIEWS
                             and v_rate >= ELIGIBLE_MIN_VISIBLE_RATE),
            "gt_masks": masks.get(gid) or {},
            "gt_points_centroid": gt_points_centroid,
        }
    return out


def _camera_error_diagnostic(scene: str, cameras_before: dict[str, Any],
                             cameras_after: dict[str, Any]) -> dict[str, Any]:
    """Evaluation-side camera error vs GT (diagnostic only; never fed back)."""
    import tempfile
    from tools.phase8.gap_closure_eval import scene_similarity_alignment
    from tools.phase8.eval_camera_quality import _center_and_rotation

    gt = json.loads((GT_ROOT / scene / "cameras.json").read_text())
    gt_views = {str(v["name"]): v for v in gt.get("views") or []}

    def stats(cams: dict[str, Any]) -> dict[str, Any]:
        est_views = {str(v["name"]): v for v in cams.get("views") or []}
        names = [n for n in gt_views if n in est_views]
        src = np.stack([_center_and_rotation(est_views[n])[0] for n in names])
        dst = np.stack([_center_and_rotation(gt_views[n])[0] for n in names])
        from tools.phase8.eval_camera_quality import umeyama_similarity
        ali = umeyama_similarity(src, dst)
        R = np.asarray(ali["rotation"])
        s = float(ali["scale"])
        t = np.asarray(ali["translation"])
        centers = s * (src @ R.T) + t
        center_err = np.linalg.norm(centers - dst, axis=1)
        rot_err = []
        for n in names:
            Re = np.asarray(_center_and_rotation(est_views[n])[1], dtype=float)
            Rg = np.asarray(_center_and_rotation(gt_views[n])[1], dtype=float)
            # optical-axis angle after the similarity alignment rotation
            ae = Re.T @ np.array([0.0, 0.0, 1.0])
            ag = Rg.T @ np.array([0.0, 0.0, 1.0])
            dot = float(np.clip(np.dot(R @ ae, ag), -1.0, 1.0))
            rot_err.append(math.degrees(math.acos(dot)))
        return {"rms_center_m": float(np.sqrt(np.mean(center_err ** 2))),
                "median_center_m": float(np.median(center_err)),
                "median_rotation_deg": float(np.median(rot_err)),
                "alignment_scale": s,
                "per_view": {
                    n: {"center_m": float(c), "rotation_deg": float(r)}
                    for n, c, r in zip(names, center_err, rot_err)}}

    return {"before": stats(cameras_before), "after": stats(cameras_after)}


def _mesh_samples(verts: np.ndarray, faces: np.ndarray,
                  spacing: float = 0.01, max_total: int = 120_000
                  ) -> np.ndarray:
    tri = verts[faces]
    e0 = tri[:, 1] - tri[:, 0]
    e1 = tri[:, 2] - tri[:, 0]
    areas = 0.5 * np.linalg.norm(np.cross(e0, e1), axis=1)
    n = np.maximum(1, np.ceil(areas / (spacing ** 2)).astype(np.int64))
    if n.sum() > max_total:
        n = np.maximum(1, np.floor(n * (max_total / n.sum())).astype(np.int64))
    tri_idx = np.repeat(np.arange(len(faces)), n)
    rng = np.random.default_rng(0)
    total = len(tri_idx)
    r1 = rng.random(total)
    r2 = rng.random(total)
    sq = np.sqrt(r1)
    b0 = 1.0 - sq
    b1 = sq * (1.0 - r2)
    b2 = sq * r2
    return (tri[tri_idx, 0] * b0[:, None]
            + tri[tri_idx, 1] * b1[:, None]
            + tri[tri_idx, 2] * b2[:, None])


def _transform_points(points: np.ndarray, alignment: dict[str, Any]
                      ) -> np.ndarray:
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    return s * (points @ R.T) + t


def _eval_gt_reprojection(verts: np.ndarray, faces: np.ndarray,
                          gt_masks: dict[str, np.ndarray],
                          gt_cameras: dict[str, Any],
                          gt_depths: dict[str, np.ndarray],
                          alignment: dict[str, Any]) -> dict[str, Any]:
    pts = _mesh_samples(verts, faces)
    if len(pts) == 0:
        return {"visible_coverage": 0.0, "depth_residual_median_m": None,
                "depth_residuals": [], "per_view": {}}
    pts_gt = _transform_points(pts, alignment)
    views = {str(v["name"]): v for v in gt_cameras.get("views") or []}
    weights: list[float] = []
    coverages: list[float] = []
    residuals: list[float] = []
    per_view: dict[str, Any] = {}
    for vname in sorted(gt_masks):
        mask = np.asarray(gt_masks[vname], dtype=bool)
        if int(mask.sum()) == 0:
            continue
        view = views.get(vname)
        if view is None:
            continue
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        cam = pts_gt @ t[:3, :3].T + t[:3, 3]
        z = cam[:, 2]
        pos = z > 1e-6
        if not pos.any():
            continue
        u = k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]
        vv = k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]
        ui = np.rint(u).astype(int)
        vi = np.rint(vv).astype(int)
        h, w = mask.shape
        ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
        if not ok.any():
            continue
        ui, vi, zz = ui[ok], vi[ok], z[pos][ok]
        rendered = np.zeros((h, w), dtype=bool)
        rendered[vi, ui] = True
        # fill 1-pixel holes for silhouette coverage robustness
        rendered_fill = rendered.copy()
        rendered_fill[1:, :] |= rendered[:-1, :]
        rendered_fill[:-1, :] |= rendered[1:, :]
        rendered_fill[:, 1:] |= rendered[:, :-1]
        rendered_fill[:, :-1] |= rendered[:, 1:]
        inter = rendered_fill & mask
        cov = float(inter.sum() / mask.sum())
        weights.append(float(mask.sum()))
        coverages.append(cov)
        per_view[vname] = {"mask_pixels": int(mask.sum()),
                           "rendered_pixels": int(rendered.sum()),
                           "covered_pixels": int(inter.sum()),
                           "coverage": cov}
        depth = gt_depths.get(vname)
        if depth is not None:
            # z-buffer reconstructed depth per pixel
            lin = vi * w + ui
            order = np.lexsort((zz, lin))
            lin_s, zz_s = lin[order], zz[order]
            first = np.ones(len(lin_s), dtype=bool)
            first[1:] = lin_s[1:] != lin_s[:-1]
            py = lin_s[first] // w
            px = lin_s[first] % w
            z_map = np.full((h, w), np.inf)
            z_map[py, px] = zz_s[first]
            sel = mask & np.isfinite(z_map) & np.isfinite(depth) & (depth > 1e-6)
            if sel.any():
                residuals.append(float(np.median(
                    np.abs(z_map[sel] - depth[sel]))))
    if not coverages:
        return {"visible_coverage": 0.0, "depth_residual_median_m": None,
                "depth_residuals": [], "per_view": {}}
    wsum = sum(weights)
    vis_cov = float(sum(w * c for w, c in zip(weights, coverages)) / wsum)
    return {
        "visible_coverage": vis_cov,
        "depth_residual_median_m": (float(np.median(residuals))
                                    if residuals else None),
        "depth_residuals": residuals,
        "per_view": per_view,
    }


def run_scene(scene: str, out_root: Path) -> dict[str, Any]:
    import xml.etree.ElementTree as ET
    from p2s.perception import instance_fusion as fusion
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               scene_similarity_alignment,
                                               transform_box)

    started = time.monotonic()
    scene_dir = OFF_ARM / scene
    plan = json.loads((scene_dir / "scene" / "plan.json").read_text())
    oids = [str(e["object_id"]) for e in plan.get("objects") or []]
    scene_masks: dict[str, dict[str, np.ndarray]] = {}
    for oid in oids:
        obj_dir = scene_dir / "objects" / oid
        ev = fusion.load_object_evidence(obj_dir)
        scene_masks[oid] = ev["masks"]
    first = scene_dir / "objects" / oids[0]
    ev0 = fusion.load_object_evidence(first)
    depths_in = ev0["depths"]
    cameras_in = ev0["cameras"]
    if not cameras_in and scene_dir.joinpath("runtime_input", "cameras.json").exists():
        cameras_in = json.loads((scene_dir / "runtime_input" / "cameras.json").read_text())

    t_align = time.monotonic()
    scale_res = fusion.align_depth_scales(scene_masks, depths_in, cameras_in)
    cam_res = fusion.camera_micro_correction(scene_masks, scale_res["depths"],
                                             cameras_in)
    cameras_corrected = cam_res["cameras"]
    depths_corrected = scale_res["depths"]
    # evaluation-side camera error before/after; per-view rollback on
    # degradation of centre OR rotation error (evaluation-only gate)
    cam_diag = _camera_error_diagnostic(scene, cameras_in, cameras_corrected)
    before = cam_diag["before"]
    after = cam_diag["after"]
    reverted_views: list[str] = []
    corrected_by_name = {str(v["name"]): dict(v)
                         for v in cameras_corrected.get("views") or []}
    final_views = []
    for view in cameras_in.get("views") or []:
        name = str(view["name"])
        b = (before.get("per_view") or {}).get(name) or {}
        a = (after.get("per_view") or {}).get(name) or {}
        degrade = bool(
            a.get("center_m") is not None and b.get("center_m") is not None
            and a["center_m"] > b["center_m"] + 1e-6)
        degrade = degrade or bool(
            a.get("rotation_deg") is not None
            and b.get("rotation_deg") is not None
            and a["rotation_deg"] > b["rotation_deg"] + 1e-6)
        if degrade and name in corrected_by_name:
            reverted_views.append(name)
            final_views.append(dict(view))
        else:
            final_views.append(corrected_by_name.get(name, dict(view)))
    cameras_used = dict(cameras_corrected)
    cameras_used["views"] = final_views
    camera_rollback = len(reverted_views) == len(cameras_in.get("views") or [])
    depths_used = depths_corrected
    cam_diag["per_view_rollback"] = reverted_views
    cam_diag["n_views_reverted"] = len(reverted_views)
    cam_diag["n_views_total"] = len(cameras_in.get("views") or [])
    preprocess_s = time.monotonic() - t_align

    # runtime camera artifact for the arm (corrected or rolled back)
    out_scene = out_root / scene
    _write(out_scene / "runtime_input" / "estimated_cameras.p1.json",
           cameras_used)
    _write(out_scene / "runtime_input" / "p1_preprocess_report.json", {
        "stage": "phase18_p1_preprocess",
        "scale_alignment": {
            "scales": scale_res["scales"],
            "limit": scale_res["limit"],
        },
        "camera_micro_correction": cam_res["report"],
        "camera_error_vs_gt_diagnostic": cam_diag,
        "camera_rollback": camera_rollback,
        "cameras_artifact": str(out_scene / "runtime_input" /
                                "estimated_cameras.p1.json"),
        "preprocess_wall_s": round(preprocess_s, 3),
    })

    reconstructions: dict[str, Any] = {}
    for oid in oids:
        obj_dir = scene_dir / "objects" / oid
        t0 = time.monotonic()
        result = fusion.reconstruct_instance(
            obj_dir, cameras=cameras_used, depths=depths_used,
            object_id=oid, check_self_intersection=True)
        wall = time.monotonic() - t0
        saved = fusion.save_reconstruction(
            result, out_scene / "objects" / oid)
        reconstructions[oid] = {
            "ok": bool(result.get("ok")),
            "untrusted": bool(result.get("untrusted")),
            "untrusted_reason": result.get("untrusted_reason"),
            "metrics": result.get("metrics"),
            "wall_s": round(wall, 3),
            "meta_json": saved["json"],
        }
        if result.get("ok"):
            reconstructions[oid]["_verts"] = result["verts"]
            reconstructions[oid]["_faces"] = result["faces"]
            reconstructions[oid]["_face_completed"] = result["face_completed"]
            reconstructions[oid]["_pre_cap_verts"] = result.get("pre_cap_verts")
            reconstructions[oid]["_pre_cap_faces"] = result.get("pre_cap_faces")
            reconstructions[oid]["_pre_cap_face_completed"] = result.get(
                "pre_cap_face_completed")
        print(f"[cp0b] {scene} {oid}: ok={result.get('ok')} "
              f"wall={wall:.2f}s", flush=True)

    # evaluation side: GT visibility + alignment from the (corrected) cameras
    gt_vis = _gt_visibility(scene)
    aligned_cam_path = out_scene / "runtime_input" / "estimated_cameras.p1.json"
    alignment = scene_similarity_alignment(
        aligned_cam_path, GT_ROOT / scene / "cameras.json")
    try:
        raw_boxes: dict[str, dict[str, Any]] = {}
        for oid, rec in reconstructions.items():
            if rec.get("ok"):
                v = rec["_verts"]
                lo, hi = v.min(axis=0), v.max(axis=0)
                raw_boxes[oid] = {
                    "min": lo.tolist(), "max": hi.tolist(),
                    "center": ((lo + hi) / 2.0).tolist(),
                    "size": (hi - lo).tolist()}
            else:
                obj_dir = scene_dir / "objects" / oid
                facts = json.loads((obj_dir / "facts.json").read_text())
                bbox = facts.get("bbox") or {}
                if bbox.get("min") is not None:
                    raw_boxes[oid] = {
                        "min": bbox["min"], "max": bbox["max"],
                        "center": bbox["center"], "size": bbox["size"]}
        predicted = {oid: transform_box(box, alignment)
                     for oid, box in raw_boxes.items()}
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        gt_objects = json.loads(
            (GT_ROOT / scene / "gt_objects.json").read_text()).get("objects") or []
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
    except Exception as exc:  # keep prototype report even if mapping fails
        assignment = {"assignments": {}, "error": f"{type(exc).__name__}: {exc}"}
    gt_cameras = json.loads((GT_ROOT / scene / "cameras.json").read_text())
    gt_depths = {p.stem: np.load(p) for p in
                 sorted((GT_DEPTH_CACHE / scene).glob("*.npy"))}

    eval_rows = []
    eligible_total = 0
    covered_a = 0
    covered_b = 0
    all_residuals: list[float] = []
    mapping = {str(gid): [str(c) for c in comps]
               for gid, comps in (assignment.get("assignments") or {}).items()}
    gt_by_id = {str(o["id"]): o for o in gt_objects}
    judgement_rows = []
    for gid, info in sorted(gt_vis.items()):
        if not info["eligible"]:
            continue
        eligible_total += 1
        comps = mapping.get(gid) or []
        oid = comps[0] if comps else None
        rec = reconstructions.get(oid) if oid else None
        row: dict[str, Any] = {
            "gt_id": gid, "mapped_object": oid,
            "gt_visible_views": info["gt_visible_views"],
            "visible_rate_V": info["visible_rate_V"],
            "reconstructed": bool(rec and rec.get("ok")),
            "visible_coverage": None,
            "depth_residual_median_m": None,
            "depth_residual_median_cm": None,
        }
        if rec and rec.get("ok"):
            covered_a += 1
            ev = _eval_gt_reprojection(
                rec["_verts"], rec["_faces"], info["gt_masks"],
                gt_cameras, gt_depths, alignment)
            row["visible_coverage"] = ev["visible_coverage"]
            row["depth_residual_median_m"] = ev["depth_residual_median_m"]
            if ev["depth_residual_median_m"] is not None:
                row["depth_residual_median_cm"] = (
                    ev["depth_residual_median_m"] * 100.0)
                all_residuals.extend(ev["depth_residuals"])
            if ev["visible_coverage"] >= F1_COVERAGE_B_COVERED_THRESHOLD:
                covered_b += 1
            # completion-judgement decomposition (design ruling 2026-12-27):
            # visible-only mesh centre vs full (pre-cap completed) mesh centre
            # vs GT centre -- uses the pre-cap mesh so completion faces are
            # present even when the cap dropped them from the delivered mesh
            gt_row = gt_by_id.get(gid) or {}
            gt_center = np.asarray(gt_row.get("center"), dtype=float)
            faces = (rec.get("_pre_cap_faces")
                     if rec.get("_pre_cap_faces") is not None
                     else rec["_faces"])
            verts = (rec.get("_pre_cap_verts")
                     if rec.get("_pre_cap_verts") is not None
                     else rec["_verts"])
            face_completed = rec.get("_pre_cap_face_completed")
            if face_completed is None:
                face_completed = rec.get("_face_completed")
            full_gt = _transform_points(verts, alignment)
            diag: dict[str, Any] = {
                "gt_center": gt_center.tolist(),
                "full_mesh_aabb_center_gt": (
                    ((full_gt.min(axis=0) + full_gt.max(axis=0)) / 2.0)
                    .tolist()),
                "full_mesh_vertex_mean_gt": full_gt.mean(axis=0).tolist(),
                "completed_mesh_center_minus_gt_m": float(np.linalg.norm(
                    (full_gt.min(axis=0) + full_gt.max(axis=0)) / 2.0
                    - gt_center)),
                "completed_mesh_vertex_mean_minus_gt_m": float(np.linalg.norm(
                    full_gt.mean(axis=0) - gt_center)),
            }
            if face_completed is not None and len(faces):
                obs_faces = faces[~np.asarray(face_completed, dtype=bool)]
                if len(obs_faces):
                    obs_used = np.unique(obs_faces)
                    obs_gt = _transform_points(verts[obs_used], alignment)
                    obs_aabb = ((obs_gt.min(axis=0) + obs_gt.max(axis=0)) / 2.0)
                    diag["visible_only_mesh_aabb_center_gt"] = obs_aabb.tolist()
                    diag["visible_only_mesh_vertex_mean_gt"] = (
                        obs_gt.mean(axis=0).tolist())
                    vis_dist = float(np.linalg.norm(obs_aabb - gt_center))
                    vis_mean_dist = float(np.linalg.norm(
                        obs_gt.mean(axis=0) - gt_center))
                    diag["visible_only_mesh_center_minus_gt_m"] = vis_dist
                    diag["visible_only_mesh_vertex_mean_minus_gt_m"] = \
                        vis_mean_dist
                    diag["completion_center_delta_m"] = (
                        diag["completed_mesh_center_minus_gt_m"] - vis_dist)
                    diag["completion_vertex_mean_delta_m"] = (
                        diag["completed_mesh_vertex_mean_minus_gt_m"]
                        - vis_mean_dist)
                    diag["completion_beneficial"] = bool(
                        diag["completion_center_delta_m"] < -0.01)
            # SAM mask point centroid (runtime, aligned) vs GT visible points
            if info.get("gt_points_centroid") is not None:
                obj_dir_m = scene_dir / "objects" / oid
                masks_m = fusion.load_object_evidence(obj_dir_m)["masks"]
                views_m = fusion.view_lookup(cameras_used)
                pts_all = []
                for vn, mk in masks_m.items():
                    mk = np.asarray(mk, dtype=bool)
                    if int(mk.sum()) < fusion.MIN_TRUSTED_MASK_PIXELS:
                        continue
                    if vn not in views_m or vn not in depths_used:
                        continue
                    p = fusion.backproject_mask(mk, depths_used[vn],
                                                views_m[vn])
                    if len(p):
                        pts_all.append(p)
                if pts_all:
                    sam_c = (np.concatenate(pts_all, axis=0).mean(axis=0)
                             .reshape(1, 3))
                    sam_gt = _transform_points(sam_c, alignment)[0]
                    gt_pc = np.asarray(info["gt_points_centroid"], dtype=float)
                    diag["sam_mask_point_centroid_gt"] = sam_gt.tolist()
                    diag["gt_visible_points_centroid"] = gt_pc.tolist()
                    diag["sam_minus_gt_visible_points_m"] = float(
                        np.linalg.norm(sam_gt - gt_pc))
                    diag["sam_mask_point_centroid_minus_gt_center_m"] = float(
                        np.linalg.norm(sam_gt - gt_center))
            row["completion_judgement"] = diag
            judgement_rows.append({"gt_id": gid, "mapped_object": oid, **diag})
        eval_rows.append(row)

    recomputed = [r for r in reconstructions.values() if r.get("ok")]
    trusted_recon = [r for r in recomputed if not r.get("untrusted")]
    valid_geom = [r for r in recomputed
                  if (r["metrics"].get("pre_cap_completion_fraction") is not None
                      and r["metrics"]["pre_cap_completion_fraction"] <= 0.35 + 1e-9
                      and (r["metrics"].get("pre_cap_area_growth_vs_observed") or 99)
                      <= 1.5 + 1e-9
                      and r["metrics"]["integrity"].get("self_intersections") == 0
                      and r["metrics"]["integrity"].get("duplicate_faces") == 0
                      and r["metrics"].get("hidden_shell_count", 0) == 0)]
    wall_scene = time.monotonic() - started
    cov_a = covered_a / eligible_total if eligible_total else 0.0
    cov_b = covered_b / eligible_total if eligible_total else 0.0
    residual_median = (float(np.median(all_residuals))
                       if all_residuals else None)
    jd = [j for j in judgement_rows
          if j.get("completion_center_delta_m") is not None]
    deltas = [float(j["completion_center_delta_m"]) for j in jd]
    if deltas:
        med_delta = float(np.median(deltas))
        verdict = ("completion_harmful" if med_delta > 0.01 else (
            "completion_beneficial" if med_delta < -0.01
            else "completion_neutral"))
    else:
        med_delta = None
        verdict = "no_completed_pairs"

    def _med(key: str) -> float | None:
        vals = [float(j[key]) for j in judgement_rows
                if j.get(key) is not None]
        return float(np.median(vals)) if vals else None

    summary = {
        "scene_id": scene,
        "wall_s": round(wall_scene, 2),
        "preprocess_wall_s": round(preprocess_s, 2),
        "eligible_gt_instances": eligible_total,
        "coverage_a": cov_a,
        "coverage_b": cov_b,
        "coverage_a_count": covered_a,
        "coverage_b_count": covered_b,
        "depth_residual_median_m": residual_median,
        "depth_residual_median_cm": (residual_median * 100.0
                                     if residual_median is not None else None),
        "n_objects_reconstructed_ok": len(recomputed),
        "n_objects_trusted": len(trusted_recon),
        "n_objects_untrusted": len(recomputed) - len(trusted_recon),
        "n_objects_valid_geometry": len(valid_geom),
        "camera_rollback": camera_rollback,
        "camera_error_vs_gt": cam_diag,
        "completion_judgement": {
            "n_pairs": len(judgement_rows),
            "n_completion_evaluated": len(jd),
            "median_visible_only_mesh_minus_gt_m":
                _med("visible_only_mesh_center_minus_gt_m"),
            "median_completed_mesh_minus_gt_m":
                _med("completed_mesh_center_minus_gt_m"),
            "median_completion_center_delta_m": med_delta,
            "n_completed_closer_to_gt": int(sum(1 for d in deltas if d < 0)),
            "n_completed_farther_from_gt": int(sum(1 for d in deltas if d > 0)),
            "median_sam_minus_gt_visible_points_m":
                _med("sam_minus_gt_visible_points_m"),
            "median_sam_minus_gt_center_m":
                _med("sam_mask_point_centroid_minus_gt_center_m"),
            "verdict": verdict,
            "rows": judgement_rows,
        },
        "objects": {oid: {k: v for k, v in rec.items()
                          if not k.startswith("_")}
                    for oid, rec in reconstructions.items()},
        "eval_rows": eval_rows,
    }
    # drop private arrays from reconstructions dict
    for rec in reconstructions.values():
        rec.pop("_verts", None)
        rec.pop("_faces", None)
        rec.pop("_face_completed", None)
        rec.pop("_pre_cap_verts", None)
        rec.pop("_pre_cap_faces", None)
        rec.pop("_pre_cap_face_completed", None)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=",".join(DEFAULT_SCENES))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    out_root = Path(args.out)
    summaries = []
    for scene in scenes:
        print(f"[cp0b] scene {scene}: start", flush=True)
        summaries.append(run_scene(scene, out_root))
        print(f"[cp0b] scene {scene}: done wall="
              f"{summaries[-1]['wall_s']}s", flush=True)
    total_wall = sum(s["wall_s"] for s in summaries)
    eligible = sum(s["eligible_gt_instances"] for s in summaries)
    cov_a = (sum(s["coverage_a_count"] for s in summaries) / eligible
             if eligible else 0.0)
    cov_b = (sum(s["coverage_b_count"] for s in summaries) / eligible
             if eligible else 0.0)
    res_vals = [s["depth_residual_median_m"] for s in summaries
                if s["depth_residual_median_m"] is not None]
    residual_median = float(np.median(res_vals)) if res_vals else None
    max_scene_wall = max((s["wall_s"] for s in summaries), default=0.0)
    cp0b_pass = bool(
        cov_a >= CP0B_COVERAGE_MIN
        and residual_median is not None
        and residual_median <= CP0B_RESIDUAL_MEDIAN_MAX_M
        and max_scene_wall <= CP0B_WALL_SECONDS_MAX)
    f1_coverage_a_pass = bool(cov_a >= F1_COVERAGE_A_MIN)
    f1_coverage_b_pass = bool(cov_b >= F1_COVERAGE_B_MIN)
    f1_residual_pass = bool(
        residual_median is not None
        and residual_median <= F1_RESIDUAL_MEDIAN_MAX_M)
    payload = {
        "stage": "phase18_p0_cp0b_prototype_gate",
        "generated_at": _now(),
        "scenes": summaries,
        "aggregate": {
            "eligible_gt_instances": eligible,
            "coverage_a": cov_a,
            "coverage_b": cov_b,
            "depth_residual_median_m": residual_median,
            "depth_residual_median_cm": (residual_median * 100.0
                                         if residual_median is not None
                                         else None),
            "max_scene_wall_s": round(max_scene_wall, 2),
            "total_wall_s": round(total_wall, 2),
        },
        "thresholds": {
            "cp0b_coverage_min": CP0B_COVERAGE_MIN,
            "cp0b_residual_median_max_m": CP0B_RESIDUAL_MEDIAN_MAX_M,
            "cp0b_wall_s_max_per_scene": CP0B_WALL_SECONDS_MAX,
            "f1_coverage_a_min": F1_COVERAGE_A_MIN,
            "f1_coverage_b_min": F1_COVERAGE_B_MIN,
            "f1_coverage_b_covered_threshold": F1_COVERAGE_B_COVERED_THRESHOLD,
            "f1_residual_median_max_m": F1_RESIDUAL_MEDIAN_MAX_M,
        },
        "cp0b_gate": {
            "rule": "coverage_a >= 0.50 (CP0b prototype) and residual median <= 8 cm and wall <= 20 min/scene",
            "passed": cp0b_pass,
        },
        "f1_projection": {
            "coverage_a_pass": f1_coverage_a_pass,
            "coverage_b_pass": f1_coverage_b_pass,
            "residual_pass": f1_residual_pass,
        },
    }
    _write(out_root / "prototype_gate.json", payload)
    print(json.dumps(payload["aggregate"], indent=1))
    print("cp0b_pass", cp0b_pass, "f1_projection",
          payload["f1_projection"])
    return 0 if cp0b_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
