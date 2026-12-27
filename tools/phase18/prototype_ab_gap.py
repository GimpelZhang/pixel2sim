#!/usr/bin/env python3
"""Phase 18 CP0b diagnostic A: A/B coverage gap attribution (zero model calls).

Evaluation-side only.  Re-runs the P1 fusion on the CP0b prototype scenes
(layout02 + layout03) using the frozen preprocess cameras/depths and attributes
the A/B gap to three candidate causes:

  1. component fragmentation / largest-component filter (recompute coverage
     with all components >= 5% of the largest component area);
  2. pose offset (mesh centroid vs visible-mask back-projection centroid);
  3. completion-cap interaction (observed-only post-cap mesh vs full pre-cap
     mesh).

    tools/run.sh python tools/phase18/prototype_ab_gap.py
"""

from __future__ import annotations

import argparse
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
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
GT_DEPTH_CACHE = DATA_ROOT / "runs_p13" / "p4" / "cache" / "gt_depth"
PROTOTYPE_ROOT = RUNS_P18 / "p0" / "prototype_gate"
DEFAULT_OUT = RUNS_P18 / "p0" / "prototype_gate_ab_gap.json"


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _components(verts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, list[dict[str, Any]]]:
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from p2s.perception.instance_fusion import _triangle_areas
    n = len(verts)
    rows = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2]])
    cols = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0]])
    graph = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)),
                       shape=(n, n))
    n_comp, labels = connected_components(graph, directed=False)
    face_comp = labels[faces[:, 0]]
    areas = _triangle_areas(verts, faces)
    comp_area = np.bincount(face_comp, weights=areas, minlength=n_comp)
    order = np.argsort(-comp_area)
    largest = float(comp_area[order[0]]) if len(order) else 0.0
    kept = [int(c) for c in order if comp_area[c] >= 0.05 * largest] if largest > 0 else []
    stats = {
        "n_components": int(n_comp),
        "largest_component_area_m2": largest,
        "n_components_ge_5pct_largest": len(kept),
        "kept_component_area_m2": float(sum(comp_area[c] for c in kept)),
        "largest_area_share": (largest / float(areas.sum()) if len(areas)
                               else None),
    }
    keep_mask = np.isin(face_comp, kept)
    faces_kept = faces[keep_mask]
    used = np.unique(faces_kept) if len(faces_kept) else np.zeros(0, dtype=int)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    verts_kept = verts[used]
    faces_kept = remap[faces_kept].astype(np.int32) if len(faces_kept) else faces_kept
    return np.asarray([verts_kept, faces_kept], dtype=object), stats


def _visible_coverage(verts: np.ndarray, faces: np.ndarray,
                      gt_masks: dict[str, np.ndarray],
                      gt_cameras: dict[str, Any],
                      alignment: dict[str, Any]) -> float:
    from tools.phase18.prototype_gate import _mesh_samples, _transform_points
    if len(faces) == 0:
        return 0.0
    pts = _transform_points(_mesh_samples(verts, faces), alignment)
    views = {str(v["name"]): v for v in gt_cameras.get("views") or []}
    weights, covs = [], []
    for vname, mask in gt_masks.items():
        mask = np.asarray(mask, dtype=bool)
        if int(mask.sum()) == 0:
            continue
        view = views.get(vname)
        if view is None:
            continue
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        cam = pts @ t[:3, :3].T + t[:3, 3]
        z = cam[:, 2]
        pos = z > 1e-6
        if not pos.any():
            continue
        ui = np.rint(k[0, 0] * cam[pos, 0] / z[pos] + k[0, 2]).astype(int)
        vi = np.rint(k[1, 1] * cam[pos, 1] / z[pos] + k[1, 2]).astype(int)
        h, w = mask.shape
        ok = (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
        if not ok.any():
            continue
        rendered = np.zeros((h, w), dtype=bool)
        rendered[vi[ok], ui[ok]] = True
        fill = rendered.copy()
        fill[1:, :] |= rendered[:-1, :]
        fill[:-1, :] |= rendered[1:, :]
        fill[:, 1:] |= rendered[:, :-1]
        fill[:, :-1] |= rendered[:, 1:]
        cov = float((fill & mask).sum() / mask.sum())
        weights.append(float(mask.sum()))
        covs.append(cov)
    if not covs:
        return 0.0
    wsum = sum(weights)
    return float(sum(w * c for w, c in zip(weights, covs)) / wsum)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from p2s.perception import instance_fusion as fusion
    from tools.phase18.prototype_gate import _gt_visibility
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               scene_similarity_alignment,
                                               transform_box)

    proto = json.loads((PROTOTYPE_ROOT / "prototype_gate.json").read_text())
    out_scenes: dict[str, Any] = {}
    for scene_summary in proto["scenes"]:
        scene = scene_summary["scene_id"]
        print(f"[ab-gap] {scene}: start", flush=True)
        scene_dir = OFF_ARM / scene
        plan = json.loads((scene_dir / "scene" / "plan.json").read_text())
        oids = [str(e["object_id"]) for e in plan.get("objects") or []]
        obj_dir0 = scene_dir / "objects" / oids[0]
        ev0 = fusion.load_object_evidence(obj_dir0)
        depths_in = ev0["depths"]
        cameras_saved = json.loads(
            (PROTOTYPE_ROOT / scene / "runtime_input" /
             "estimated_cameras.p1.json").read_text())
        # reproduce the scale-aligned depths used by the prototype run
        scene_masks = {oid: fusion.load_object_evidence(
            scene_dir / "objects" / oid)["masks"] for oid in oids}
        scale_res = fusion.align_depth_scales(scene_masks, depths_in,
                                              ev0["cameras"])
        depths_used = scale_res["depths"]
        cameras_used = cameras_saved

        gt_vis = _gt_visibility(scene)
        alignment = scene_similarity_alignment(
            PROTOTYPE_ROOT / scene / "runtime_input" /
            "estimated_cameras.p1.json", GT_ROOT / scene / "cameras.json")
        gt_cameras = json.loads((GT_ROOT / scene / "cameras.json").read_text())
        eval_rows = {r["gt_id"]: r for r in scene_summary["eval_rows"]}

        per_object: dict[str, Any] = {}
        raw_boxes: dict[str, dict[str, Any]] = {}
        for oid in oids:
            obj_dir = scene_dir / "objects" / oid
            ev = fusion.load_object_evidence(obj_dir)
            fu = fusion.fuse_tsdf(ev["masks"], depths_used, cameras_used)
            if not fu.get("ok"):
                per_object[oid] = {"ok": False, "reason": fu.get("reason")}
                continue
            from scipy.ndimage import gaussian_filter
            field = gaussian_filter(np.asarray(fu["tsdf"], dtype=np.float32),
                                    sigma=fusion.TSDF_SMOOTH_SIGMA_VOX,
                                    mode="nearest").astype(np.float32)
            tr = float(fu["trunc_m"])
            field[0, :, :] = field[-1, :, :] = tr
            field[:, 0, :] = field[:, -1, :] = tr
            field[:, :, 0] = field[:, :, -1] = tr
            verts, faces = fusion.marching_tetrahedra(field, fu["origin"],
                                                      fu["voxel_m"])
            verts_l, faces_l, comp_info = fusion.keep_largest_component(
                verts, faces)
            completion = fusion.mark_and_cap_completion(
                verts_l, faces_l, fu["observed_points"], cameras=cameras_used,
                masks=ev["masks"], depths=depths_used)
            # all components >=5% of the largest component
            _, frag_stats = _components(verts, faces)
            big = []
            if frag_stats["n_components"] > 0:
                from scipy.sparse import coo_matrix
                from scipy.sparse.csgraph import connected_components
                n_v = len(verts)
                rows = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2]])
                cols = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0]])
                graph = coo_matrix((np.ones(len(rows), dtype=np.int8),
                                    (rows, cols)), shape=(n_v, n_v))
                n_comp, labels = connected_components(graph, directed=False)
                face_comp = labels[faces[:, 0]]
                areas = fusion._triangle_areas(verts, faces)
                comp_area = np.bincount(face_comp, weights=areas,
                                        minlength=n_comp)
                largest = float(comp_area.max())
                kept = [int(c) for c in np.argsort(-comp_area)
                        if comp_area[c] >= 0.05 * largest]
                keep_mask = np.isin(face_comp, kept)
                f_keep = faces[keep_mask]
                used = np.unique(f_keep)
                remap = -np.ones(len(verts), dtype=np.int64)
                remap[used] = np.arange(len(used))
                verts_all = verts[used]
                faces_all = remap[f_keep].astype(np.int32)
            else:
                verts_all, faces_all = verts_l, faces_l
            # observed-only (post-cap) mesh
            keep_obs = ~np.asarray(completion["face_completed"], dtype=bool)
            f_obs = completion["faces"][keep_obs]
            used = np.unique(f_obs) if len(f_obs) else np.zeros(0, dtype=int)
            remap = -np.ones(len(completion["verts"]), dtype=np.int64)
            remap[used] = np.arange(len(used))
            v_obs = completion["verts"][used]
            f_obs = remap[f_obs].astype(np.int32) if len(f_obs) else f_obs
            # pose offset: mesh centroid vs visible-point centroid
            obs_pts = fu["observed_points"]
            vis_centroid = obs_pts.mean(axis=0)
            mesh_centroid = completion["verts"].mean(axis=0)
            centroid_offset = float(np.linalg.norm(mesh_centroid - vis_centroid))
            # bbox offsets
            mesh_box_center = ((completion["verts"].min(axis=0)
                                + completion["verts"].max(axis=0)) / 2.0)
            vis_box_center = ((obs_pts.min(axis=0) + obs_pts.max(axis=0))
                              / 2.0)
            bbox_offset = float(np.linalg.norm(mesh_box_center
                                               - vis_box_center))
            per_object[oid] = {
                "ok": True,
                "n_views": fu["n_views"],
                "fragmentation": frag_stats,
                "pre_cap_completion_fraction":
                    completion["completion_fraction"],
                "pre_cap_area_growth": completion["area_growth_vs_observed"],
                "centroid_offset_m": centroid_offset,
                "bbox_center_offset_m": bbox_offset,
                "_verts_largest": completion["verts"],
                "_faces_largest": completion["faces"],
                "_verts_observed": v_obs,
                "_faces_observed": f_obs,
                "_verts_all_components": verts_all,
                "_faces_all_components": faces_all,
                "_mesh_box": {
                    "min": completion["verts"].min(axis=0).tolist(),
                    "max": completion["verts"].max(axis=0).tolist()},
            }
            lo, hi = completion["verts"].min(axis=0), completion["verts"].max(axis=0)
            raw_boxes[oid] = {"min": lo.tolist(), "max": hi.tolist(),
                              "center": ((lo + hi) / 2.0).tolist(),
                              "size": (hi - lo).tolist()}
        # GT-instance-level attribution
        mapping = {}
        try:
            predicted = {oid: transform_box(box, alignment)
                         for oid, box in raw_boxes.items()}
            plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
            gt_objects = json.loads(
                (GT_ROOT / scene / "gt_objects.json").read_text()).get("objects") or []
            assignment = assign_predictions_to_gt(gt_objects, predicted,
                                                  plan_map, version="semantic_v2")
            mapping = {str(g): [str(c) for c in comps]
                       for g, comps in (assignment.get("assignments") or {}).items()}
        except Exception:
            mapping = {}
        rows = []
        eligible = 0
        counts = {"base_largest": 0, "all_components": 0, "pre_cap_full": 0,
                  "observed_only": 0}
        for gid, info in sorted(gt_vis.items()):
            if not info["eligible"]:
                continue
            eligible += 1
            comps = mapping.get(gid) or []
            oid = comps[0] if comps else None
            rec = per_object.get(oid) if oid else None
            row: dict[str, Any] = {
                "gt_id": gid, "mapped_object": oid,
                "gt_visible_views": info["gt_visible_views"],
                "visible_rate_V": info["visible_rate_V"],
                "prototype_reconstructed": bool(
                    (eval_rows.get(gid) or {}).get("reconstructed")),
            }
            if rec and rec.get("ok"):
                cov_l = _visible_coverage(rec["_verts_largest"],
                                          rec["_faces_largest"],
                                          info["gt_masks"], gt_cameras,
                                          alignment)
                cov_all = _visible_coverage(rec["_verts_all_components"],
                                            rec["_faces_all_components"],
                                            info["gt_masks"], gt_cameras,
                                            alignment)
                cov_obs = _visible_coverage(rec["_verts_observed"],
                                            rec["_faces_observed"],
                                            info["gt_masks"], gt_cameras,
                                            alignment)
                row.update({
                    "visible_coverage_base_largest": cov_l,
                    "visible_coverage_all_components": cov_all,
                    "visible_coverage_pre_cap_full": cov_l,
                    "visible_coverage_observed_only": cov_obs,
                    "coverage_gain_all_components": cov_all - cov_l,
                    "coverage_delta_cap_interaction": cov_obs - cov_l,
                    "fragmentation": rec["fragmentation"],
                    "centroid_offset_m": rec["centroid_offset_m"],
                    "bbox_center_offset_m": rec["bbox_center_offset_m"],
                    "pre_cap_completion_fraction":
                        rec["pre_cap_completion_fraction"],
                })
                for key, cov in (("base_largest", cov_l),
                                 ("all_components", cov_all),
                                 ("pre_cap_full", cov_l),
                                 ("observed_only", cov_obs)):
                    if cov >= 0.5:
                        counts[key] += 1
            rows.append(row)
        for oid, rec in per_object.items():
            for k in list(rec):
                if k.startswith("_"):
                    rec.pop(k)
        out_scenes[scene] = {
            "eligible_gt_instances": eligible,
            "coverage_b_by_variant": {
                k: (v / eligible if eligible else 0.0)
                for k, v in counts.items()},
            "counts": counts,
            "rows": rows,
            "objects": per_object,
        }
        print(f"[ab-gap] {scene}: eligible={eligible} counts={counts}",
              flush=True)

    # aggregate
    total_elig = sum(s["eligible_gt_instances"] for s in out_scenes.values())
    agg_counts = {}
    for key in ("base_largest", "all_components", "pre_cap_full",
                "observed_only"):
        agg_counts[key] = sum(s["counts"][key] for s in out_scenes.values())
    payload = {
        "stage": "phase18_cp0b_ab_gap_diagnosis",
        "generated_at": _now(),
        "diagnostic_note": (
            "Evaluation-side only re-analysis of the CP0b prototype; GT masks "
            "used for coverage only; never fed to runtime."),
        "candidates": {
            "component_fragmentation": (
                "recompute coverage keeping all connected components >= 5% "
                "of the largest component area"),
            "pose_offset": (
                "distance between reconstructed mesh centroid/bbox centre and "
                "the visible-mask back-projected point centroid/bbox centre"),
            "completion_cap_interaction": (
                "observed-only post-cap mesh vs full pre-cap mesh coverage"),
        },
        "scenes": out_scenes,
        "aggregate": {
            "eligible_gt_instances": total_elig,
            "coverage_b_by_variant": {
                k: (v / total_elig if total_elig else 0.0)
                for k, v in agg_counts.items()},
            "counts": agg_counts,
        },
    }
    _write(Path(args.out), payload)
    print(json.dumps(payload["aggregate"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
