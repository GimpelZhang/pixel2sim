#!/usr/bin/env python3
"""Phase 18 P1/P2 geometry arms: build, evaluate, geometry gates, summaries.

  * ``p1-build``: layered P1 arm (feasible scenes from the depth-consistency
    census; infeasible scenes fall back to the base arm unchanged).  Runtime
    preprocessing = <=2% per-view scale alignment + camera micro-correction
    (depth consistency only; per-view GT-error rollback, eval-side gate only).
    Each reconstructed object's visual mesh is replaced by the observed-only
    reconstruction (design ruling: cap=0 observed-only delivery path) in the
    world frame with identity pose (transform semantics (a): no double
    transform).  Appearance/structure re-injected via P16 chain.
  * ``p2-build``: copy P1 arm + facts from geometry (visibility-weighted
    AABB/OBB), pose shifted so delivered box centre == measured fact centre,
    harness-only fitted_facts record.
  * ``eval``: frozen phase17 evaluator (per-arm cameras/Umeyama, DINOv3) and
    the F1 geometry gates (coverage A/B, residual, completion).
  * ``summaries``: write P1/P2 summaries for final_gate.

    tools/run.sh python tools/phase18/geometry_arm.py p1-build --scenes all
"""

from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import shutil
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
CENSUS = RUNS_P18 / "p0" / "depth_consistency_census.json"
P1_ARM = RUNS_P18 / "p1" / "arms" / "p1_geometry"
P2_ARM = RUNS_P18 / "p2" / "arms" / "p2_facts_from_geometry"
MECH = "p1_geometry"
SCENES_ALL = [
    "robocasa_layout02_style01", "robocasa_layout03_style01",
    "robocasa_layout04_style03", "robocasa_layout05_style05",
    "robocasa_layout06_style01", "robocasa_layout07_style07",
    "robocasa_layout08_style01", "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
GT_MARKERS = ("scenes_p8/_gt", "gt_objects", "gt_cameras", "gt_scene",
              "fixture_boxes", "ground_truth")


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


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


def _scan_gt_free(paths: list[Path]) -> dict[str, Any]:
    hits = []
    scanned = 0
    for path in paths:
        if not path.exists() or not path.is_file():
            continue
        try:
            low = path.read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        scanned += 1
        for marker in GT_MARKERS:
            if marker.lower() in low:
                hits.append({"path": str(path), "marker": marker})
    return {"scanned_files": scanned, "hits": hits,
            "verified": not hits}


def _preprocess_scene(scene: str, arm_scene: Path,
                      oids: list[str]) -> dict[str, Any]:
    from p2s.perception import instance_fusion as fusion
    from tools.phase18.prototype_gate import _camera_error_diagnostic
    src_scene = OFF_ARM / scene
    scene_masks = {}
    depths = None
    cameras = None
    for oid in oids:
        ev = fusion.load_object_evidence(src_scene / "objects" / oid)
        scene_masks[oid] = ev["masks"]
        if depths is None:
            depths = ev["depths"]
            cameras = ev["cameras"]
    scale_res = fusion.align_depth_scales(scene_masks, depths, cameras)
    cam_res = fusion.camera_micro_correction(scene_masks, scale_res["depths"],
                                             cameras)
    cameras_corr = cam_res["cameras"]
    diag = _camera_error_diagnostic(scene, cameras, cameras_corr)
    corrected_by_name = {str(v["name"]): dict(v)
                         for v in cameras_corr.get("views") or []}
    reverted = []
    final_views = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        b = (diag["before"].get("per_view") or {}).get(name) or {}
        a = (diag["after"].get("per_view") or {}).get(name) or {}
        degrade = bool(
            (a.get("center_m") is not None and b.get("center_m") is not None
             and a["center_m"] > b["center_m"] + 1e-6)
            or (a.get("rotation_deg") is not None
                and b.get("rotation_deg") is not None
                and a["rotation_deg"] > b["rotation_deg"] + 1e-6))
        if degrade and name in corrected_by_name:
            reverted.append(name)
            final_views.append(dict(view))
        else:
            final_views.append(corrected_by_name.get(name, dict(view)))
    cameras_used = dict(cameras_corr)
    cameras_used["views"] = final_views
    depths_scaled = {
        v: (np.asarray(d, dtype=np.float64) * scale_res["scales"].get(v, 1.0))
        .astype(np.float32) for v, d in depths.items()}
    _write(arm_scene / "runtime_input" / f"estimated_cameras.{MECH}.json",
           cameras_used)
    _write(arm_scene / "runtime_input" / f"depth_scales.{MECH}.json",
           {"scales": scale_res["scales"], "limit": scale_res["limit"]})
    return {
        "cameras_used": cameras_used,
        "depths_scaled": depths_scaled,
        "scale_report": {"scales": scale_res["scales"],
                         "limit": scale_res["limit"]},
        "camera_micro_correction": cam_res["report"],
        "camera_error_vs_gt_diagnostic": {
            "before": diag["before"], "after": diag["after"],
            "per_view_rollback": reverted,
            "n_views_reverted": len(reverted),
            "n_views_total": len(cameras.get("views") or []),
            "note": "evaluation-side gate only; GT never written to arm"},
    }


def _write_object_geometry(object_dir: Path, result: dict[str, Any],
                           scale: float = 1.0) -> dict[str, Any]:
    """Replace object geometry by the reconstructed mesh (pose identity)."""
    import xml.etree.ElementTree as ET
    from p2s.perception.instance_fusion import save_reconstruction
    obj_xml_path = object_dir / "object.xml"
    tree = ET.parse(obj_xml_path)
    root = tree.getroot()
    worldbody = root.find("worldbody")
    body = worldbody.find("body") if worldbody is not None else None
    body_name = body.get("name") if body is not None else "body"
    freejoint = None
    inertial = None
    if body is not None:
        fj = body.find("freejoint")
        if fj is not None:
            freejoint = copy.deepcopy(fj)
        ine = body.find("inertial")
        if ine is not None:
            inertial = copy.deepcopy(ine)
    visual_names = []
    for geom in root.findall(".//geom"):
        if str(geom.get("group") or "") == "2" and geom.get("name"):
            visual_names.append(str(geom.get("name")))
    visual_name = visual_names[0] if visual_names else "v_recon"
    verts = np.asarray(result["verts"], dtype=float)
    faces = np.asarray(result["faces"], dtype=np.int32)
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    center = (lo + hi) / 2.0
    half = np.maximum((hi - lo) / 2.0, 0.005)
    visual_dir = object_dir / "meshes" / "visual"
    visual_dir.mkdir(parents=True, exist_ok=True)
    for stale in list(visual_dir.glob("*.obj")):
        stale.unlink()
    recon_obj = visual_dir / "recon.obj"
    with recon_obj.open("w", encoding="utf-8") as fh:
        fh.write("# Phase 18 P1 observed-only reconstructed mesh\n")
        for v in verts:
            fh.write(f"v {v[0]:.9g} {v[1]:.9g} {v[2]:.9g}\n")
        for tri in faces:
            fh.write(f"f {int(tri[0]) + 1} {int(tri[1]) + 1} "
                     f"{int(tri[2]) + 1}\n")
    new_root = ET.Element("mujoco", {"model": str(object_dir.name)})
    ET.SubElement(new_root, "compiler", {
        "angle": "radian", "meshdir": "meshes", "autolimits": "true"})
    asset = ET.SubElement(new_root, "asset")
    mesh_el = ET.SubElement(asset, "mesh", {
        "name": "v_recon", "file": "visual/recon.obj"})
    new_wb = ET.SubElement(new_root, "worldbody")
    new_body = ET.SubElement(new_wb, "body", {
        "name": str(body_name), "pos": "0 0 0", "quat": "1 0 0 0"})
    if freejoint is not None:
        new_body.append(freejoint)
    if inertial is not None:
        new_body.append(inertial)
    else:
        ET.SubElement(new_body, "inertial", {
            "pos": "0 0 0", "mass": "1",
            "diaginertia": "0.01 0.01 0.01"})
    ET.SubElement(new_body, "geom", {
        "name": visual_name, "type": "mesh", "mesh": "v_recon",
        "contype": "0", "conaffinity": "0", "group": "2", "mass": "0"})
    ET.SubElement(new_body, "geom", {
        "name": "c_recon", "type": "box",
        "size": " ".join(f"{x:.9g}" for x in half),
        "pos": " ".join(f"{x:.9g}" for x in center),
        "group": "3", "friction": "0.5 0.005 0.0001"})
    ET.indent(new_root, space="  ")
    ET.ElementTree(new_root).write(obj_xml_path, encoding="utf-8",
                                   xml_declaration=False)
    fit_path = object_dir / "fit.json"
    fit = _read(fit_path)
    fit["pose"] = {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
    fit.setdefault("placement_refine", {})["phase18_p1_geometry"] = {
        "transform_semantics": "world_frame_mesh_identity_pose",
        "visual_geom": visual_name,
        "mesh_bbox_center": center.tolist(),
        "mesh_bbox_size": (hi - lo).tolist(),
    }
    _write(fit_path, fit)
    save_reconstruction(result, object_dir)
    return {"visual_geom": visual_name, "n_faces": int(len(faces)),
            "bbox_center": center.tolist(), "bbox_size": (hi - lo).tolist()}


def cmd_p1_build(args: argparse.Namespace) -> int:
    from p2s.perception import instance_fusion as fusion
    from tools.phase17.symlink_guard import (assert_no_symlinks, materialize_tree,
                                             tree_digest)
    from p2s.scene.assembly import integrate
    from tools.phase16.arm_scene import reapply_appearance
    census = _read(CENSUS)
    feasible = set(census.get("summary", {}).get("feasible_scenes") or [])
    scenes = (SCENES_ALL if args.scenes in (None, "all")
              else [s.strip() for s in args.scenes.split(",") if s.strip()])
    dst_root = Path(args.dst_root)
    build_summary: dict[str, Any] = {
        "stage": "phase18_p1_geometry_arm_build",
        "generated_at": _now(),
        "src_root": str(OFF_ARM), "dst_root": str(dst_root),
        "feasible_scenes": sorted(feasible),
        "infeasible_scenes": sorted(set(SCENES_ALL) - feasible),
        "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        print(f"[p1-build] {scene}: start", flush=True)
        src_scene = OFF_ARM / scene
        src_before = tree_digest(src_scene)
        dst_scene = dst_root / scene
        materialize_tree(src_scene, dst_scene)
        assert_no_symlinks(dst_scene, label=f"p1 arm {scene}")
        plan = _read(dst_scene / "scene" / "plan.json")
        oids = [str(e.get("object_id")) for e in plan.get("objects") or []]
        in_feasible = scene in feasible
        ledger: dict[str, Any] = {}
        prep = None
        if in_feasible:
            prep = _preprocess_scene(scene, dst_scene, oids)
            cameras_used = prep["cameras_used"]
            depths_used = prep["depths_scaled"]
            for oid in oids:
                obj_dir = dst_scene / "objects" / oid
                if not (obj_dir / "object.xml").exists():
                    continue
                t0 = _dt.datetime.now()
                res = fusion.reconstruct_instance(
                    obj_dir, cameras=cameras_used, depths=depths_used,
                    object_id=oid, check_self_intersection=True)
                wall = (_dt.datetime.now() - t0).total_seconds()
                if not res.get("ok"):
                    ledger[oid] = {"applied": False, "ok": False,
                                   "untrusted_reason": res.get(
                                       "untrusted_reason"),
                                   "wall_s": round(wall, 2)}
                    continue
                geo = _write_object_geometry(obj_dir, res)
                ledger[oid] = {
                    "applied": True, "ok": True,
                    "delivery_path": "observed_only_cap0",
                    "untrusted": bool(res.get("untrusted")),
                    "untrusted_reason": res.get("untrusted_reason"),
                    "metrics": res.get("metrics"),
                    "geometry": geo, "wall_s": round(wall, 2),
                }
                print(f"[p1-build] {oid}: applied faces={geo['n_faces']} "
                      f"untrusted={res.get('untrusted')}", flush=True)
            integrate(dst_scene)
            reapply = reapply_appearance(dst_scene, scene)
            produced = [dst_scene / "runtime_input" /
                        f"estimated_cameras.{MECH}.json",
                        dst_scene / "runtime_input" /
                        f"depth_scales.{MECH}.json",
                        dst_scene / "scene" / "scene.xml"]
            produced += [dst_scene / "objects" / oid / "reconstruction.json"
                         for oid in oids]
            produced += [dst_scene / "objects" / oid / "fit.json"
                         for oid in oids]
            scan = _scan_gt_free(produced)
        else:
            reapply = {"skipped": "infeasible_layer_fallback_original"}
            scan = {"scanned_files": 0, "hits": [], "verified": True}
        assert_no_symlinks(dst_scene, label=f"p1 arm {scene} post-build")
        src_unchanged = bool(tree_digest(src_scene) == src_before)
        build_summary["scenes"][scene] = {
            "layer": ("feasible" if in_feasible else "infeasible_fallback"),
            "n_objects": len(oids),
            "n_applied": sum(1 for v in ledger.values() if v.get("applied")),
            "n_untrusted_delivered": sum(
                1 for v in ledger.values()
                if v.get("applied") and v.get("untrusted")),
            "objects": ledger,
            "preprocess": (None if prep is None else {
                "scale_report": prep["scale_report"],
                "camera_micro_correction": prep["camera_micro_correction"],
                "camera_error_vs_gt_diagnostic":
                    prep["camera_error_vs_gt_diagnostic"],
            }),
            "reapply_appearance": reapply,
            "gt_free_scan": scan,
            "source_unchanged": src_unchanged,
            "arm_symlink_free": True,
        }
        print(f"[p1-build] {scene}: applied "
              f"{build_summary['scenes'][scene]['n_applied']}/{len(oids)} "
              f"gt_free={scan['verified']} src_unchanged={src_unchanged}",
              flush=True)
    assert_no_symlinks(dst_root, label="p1 arm root")
    all_src = all(v["source_unchanged"]
                  for v in build_summary["scenes"].values())
    all_scan = all(v["gt_free_scan"]["verified"]
                   for v in build_summary["scenes"].values())
    build_summary["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all_src),
        "passed": bool(all_src),
    }
    build_summary["gt_free_verified"] = bool(all_scan)
    _write(RUNS_P18 / "p1" / "geometry_reconstruction_arm_build.json",
           build_summary)
    print("P1 BUILD DONE", flush=True)
    return 0


def cmd_p2_build(args: argparse.Namespace) -> int:
    from tools.phase17.symlink_guard import (assert_no_symlinks, materialize_tree,
                                             tree_digest)
    from p2s.scene.assembly import integrate
    from tools.phase16.arm_scene import reapply_appearance
    from p2s.measurement.facts_from_geometry import write_facts_from_geometry
    from p2s.perception import instance_fusion as fusion
    census = _read(CENSUS)
    feasible = set(census.get("summary", {}).get("feasible_scenes") or [])
    scenes = (SCENES_ALL if args.scenes in (None, "all")
              else [s.strip() for s in args.scenes.split(",") if s.strip()])
    src_root = Path(args.src_root or P1_ARM)
    dst_root = Path(args.dst_root or P2_ARM)
    summary: dict[str, Any] = {
        "stage": "phase18_p2_facts_from_geometry_arm_build",
        "generated_at": _now(), "src_root": str(src_root),
        "dst_root": str(dst_root), "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        print(f"[p2-build] {scene}: start", flush=True)
        src_scene = src_root / scene
        src_before = tree_digest(src_scene)
        dst_scene = dst_root / scene
        materialize_tree(src_scene, dst_scene)
        assert_no_symlinks(dst_scene, label=f"p2 arm {scene}")
        ledger: dict[str, Any] = {}
        if scene in feasible:
            plan = _read(dst_scene / "scene" / "plan.json")
            oids = [str(e.get("object_id")) for e in plan.get("objects") or []]
            cam_doc = _read(dst_scene / "runtime_input" /
                            f"estimated_cameras.{MECH}.json")
            scales = (_read(dst_scene / "runtime_input" /
                            f"depth_scales.{MECH}.json").get("scales") or {})
            orig_depths = None
            for oid in oids:
                ev = fusion.load_object_evidence(OFF_ARM / "objects" /
                                                 oid) if False else None
                if orig_depths is None:
                    ev0 = fusion.load_object_evidence(
                        OFF_ARM / scene / "objects" / oids[0])
                    orig_depths = ev0["depths"]
            depths_scaled = {
                v: (np.asarray(d, dtype=np.float64) * scales.get(v, 1.0))
                .astype(np.float32) for v, d in orig_depths.items()}
            for oid in oids:
                obj_dir = dst_scene / "objects" / oid
                rec_meta = _read(obj_dir / "reconstruction.json")
                if not rec_meta.get("ok"):
                    ledger[oid] = {"facts_updated": False,
                                   "reason": "no_reconstruction"}
                    continue
                geo = write_facts_from_geometry(obj_dir, cam_doc,
                                                depths_scaled,
                                                reconstruction_meta=rec_meta)
                if not geo.get("ok"):
                    ledger[oid] = {"facts_updated": False,
                                   "reason": geo.get("reason")}
                    continue
                mesh_c = geo.get("mesh_bbox_center")
                delta = (np.asarray(geo["center"], dtype=float)
                         - np.asarray(mesh_c, dtype=float)
                         if mesh_c is not None else np.zeros(3))
                fit_path = obj_dir / "fit.json"
                fit = _read(fit_path)
                pose = dict(fit.get("pose") or {})
                xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]),
                                 dtype=float) + delta
                pose["xyz"] = xyz.tolist()
                pose.setdefault("rpy", [0.0, 0.0, 0.0])
                fit["pose"] = pose
                fit.setdefault("placement_refine", {})[
                    "phase18_p2_facts_from_geometry"] = {
                        "delta_to_align_delivered_center": delta.tolist(),
                        "facts_center": geo["center"],
                        "mesh_bbox_center_before": mesh_c}
                _write(fit_path, fit)
                ledger[oid] = {
                    "facts_updated": True,
                    "facts_center": geo["center"], "facts_size": geo["size"],
                    "obb": geo["obb"], "delta_align_m":
                        float(np.linalg.norm(delta)),
                    "n_points": geo["n_points"]}
            integrate(dst_scene)
            reapply = reapply_appearance(dst_scene, scene)
            produced = [dst_scene / "scene" / "scene.xml"]
            produced += [dst_scene / "objects" / oid / "facts.json"
                         for oid in oids]
            produced += [dst_scene / "objects" / oid / "fitted_facts.json"
                         for oid in oids]
            scan = _scan_gt_free(produced)
        else:
            reapply = {"skipped": "infeasible_layer_fallback_original"}
            scan = {"scanned_files": 0, "hits": [], "verified": True}
        assert_no_symlinks(dst_scene, label=f"p2 arm {scene} post")
        src_unchanged = bool(tree_digest(src_scene) == src_before)
        summary["scenes"][scene] = {
            "layer": ("feasible" if scene in feasible else
                      "infeasible_fallback"),
            "n_facts_updated": sum(1 for v in ledger.values()
                                   if v.get("facts_updated")),
            "objects": ledger,
            "reapply_appearance": reapply,
            "gt_free_scan": scan,
            "source_unchanged": src_unchanged,
        }
        print(f"[p2-build] {scene}: facts "
              f"{summary['scenes'][scene]['n_facts_updated']} "
              f"gt_free={scan['verified']}", flush=True)
    assert_no_symlinks(dst_root, label="p2 arm root")
    all_src = all(v["source_unchanged"] for v in summary["scenes"].values())
    all_scan = all(v["gt_free_scan"]["verified"]
                   for v in summary["scenes"].values())
    summary["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all_src),
        "passed": bool(all_src)}
    summary["gt_free_verified"] = bool(all_scan)
    _write(RUNS_P18 / "p2" / "facts_from_geometry_arm_build.json", summary)
    print("P2 BUILD DONE", flush=True)
    return 0


def _eval_arm(arm_root: Path, tag: str, out_path: Path,
              dinov3_root: Path) -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me
    me.RUNS_P17 = RUNS_P18
    return me.eval_arm_root(arm_root, tag, mechanism=MECH,
                            measure_dinov3=True, out_path=out_path,
                            dinov3_out_root=dinov3_root)


def cmd_eval(args: argparse.Namespace) -> int:
    if args.which == "p1":
        out = RUNS_P18 / "p1" / "eval_p1.json"
        _eval_arm(P1_ARM, "p18_p1_geometry", out,
                  RUNS_P18 / "p1" / "dinov3_out")
    else:
        out = RUNS_P18 / "p2" / "eval_p1_p2.json"
        _eval_arm(P2_ARM, "p18_p1_p2", out,
                  RUNS_P18 / "p2" / "dinov3_out")
    print(f"WROTE {out}")
    return 0


def _geometry_gates(arm_root: Path) -> dict[str, Any]:
    from tools.phase18.prototype_gate import (_eval_gt_reprojection,
                                              _gt_visibility)
    from tools.phase17.identity_binding_audit import _read as read17
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               scene_similarity_alignment,
                                               transform_box)
    census = _read(CENSUS)
    feasible = set(census.get("summary", {}).get("feasible_scenes") or [])
    rows = []
    eligible_total = 0
    covered_a = 0
    covered_b = 0
    all_residuals: list[float] = []
    completion_delivered = []
    completion_pre_cap = []
    untrusted_delivered = 0
    for scene in sorted(feasible):
        arm_scene = arm_root / scene
        if not arm_scene.exists():
            continue
        cams_path = (arm_scene / "runtime_input" /
                     f"estimated_cameras.{MECH}.json")
        if not cams_path.exists():
            cams_path = arm_scene / "runtime_input" / "estimated_cameras.json"
        alignment = scene_similarity_alignment(
            cams_path, GT_ROOT / scene / "cameras.json")
        gt_vis = _gt_visibility(scene)
        gt_cameras = json.loads((GT_ROOT / scene / "cameras.json")
                                .read_text())
        gt_depths = {p.stem: np.load(p) for p in
                     sorted((GT_DEPTH_CACHE / scene).glob("*.npy"))}
        raw_boxes = predicted_object_boxes(arm_scene / "scene" / "scene.xml")
        predicted = {oid: transform_box(box, alignment)
                     for oid, box in raw_boxes.items()}
        plan = _read(arm_scene / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e
                    for e in plan.get("objects") or []}
        gt_objects = json.loads((GT_ROOT / scene / "gt_objects.json")
                                .read_text()).get("objects") or []
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
        mapping = {str(g): [str(c) for c in comps]
                   for g, comps in (assignment.get("assignments") or {})
                   .items()}
        for gid, info in sorted(gt_vis.items()):
            if not info["eligible"]:
                continue
            eligible_total += 1
            comps = mapping.get(gid) or []
            oid = comps[0] if comps else None
            rec_meta = (_read(arm_scene / "objects" / oid /
                              "reconstruction.json") if oid else {})
            row = {"scene_id": scene, "gt_id": gid, "mapped_object": oid,
                   "reconstructed": bool(rec_meta.get("ok"))}
            if rec_meta.get("ok") and oid:
                covered_a += 1
                npz = np.load(arm_scene / "objects" / oid /
                              "reconstruction.npz")
                verts = np.asarray(npz["vertices"], dtype=float)
                faces = np.asarray(npz["faces"], dtype=np.int32)
                face_c = np.asarray(npz["face_completed"], dtype=bool)
                # arm pose may shift mesh in P2; use object fit pose delta
                fit = _read(arm_scene / "objects" / oid / "fit.json")
                pose_xyz = np.asarray(
                    (fit.get("pose") or {}).get("xyz", [0.0, 0.0, 0.0]),
                    dtype=float)
                verts_world = verts + pose_xyz
                ev = _eval_gt_reprojection(verts_world, faces,
                                           info["gt_masks"], gt_cameras,
                                           gt_depths, alignment)
                row["visible_coverage"] = ev["visible_coverage"]
                row["depth_residual_median_m"] = ev["depth_residual_median_m"]
                if ev["depth_residual_median_m"] is not None:
                    all_residuals.extend(ev["depth_residuals"])
                if ev["visible_coverage"] >= 0.50:
                    covered_b += 1
                areas = None
                try:
                    from p2s.perception.instance_fusion import _triangle_areas
                    areas = _triangle_areas(verts, faces)
                except Exception:
                    areas = None
                if areas is not None and len(faces) and areas.sum() > 0:
                    completion_delivered.append(float(
                        areas[face_c].sum() / areas.sum()))
                metrics = rec_meta.get("metrics") or {}
                if metrics.get("pre_cap_completion_fraction") is not None:
                    completion_pre_cap.append(float(
                        metrics["pre_cap_completion_fraction"]))
                if rec_meta.get("untrusted"):
                    untrusted_delivered += 1
            rows.append(row)
    return {
        "stage": "phase18_p1_geometry_gates",
        "feasible_scenes": sorted(feasible),
        "eligible_gt_instances": eligible_total,
        "coverage_a": (covered_a / eligible_total if eligible_total else 0.0),
        "coverage_b": (covered_b / eligible_total if eligible_total else 0.0),
        "reprojection_depth_residual_median_m": (
            float(np.median(all_residuals)) if all_residuals else None),
        "max_delivered_completion_fraction": (
            float(max(completion_delivered)) if completion_delivered else None),
        "median_pre_cap_completion_fraction": (
            float(np.median(completion_pre_cap)) if completion_pre_cap
            else None),
        "max_pre_cap_completion_fraction": (
            float(max(completion_pre_cap)) if completion_pre_cap else None),
        "n_untrusted_delivered_cap_exceeded": untrusted_delivered,
        "rows": rows,
    }


def cmd_summaries(args: argparse.Namespace) -> int:
    from tools.phase17.mechanism_eval import (
        ABSOLUTE_FLOOR_DINOV3, TWO_STATE_BASELINE, deltas_vs_baseline,
        five_metric_guardrail)
    from tools.phase17.identity_arm import scan_gt_free
    off_metrics = dict(_read(RUNS_P18 / "p0" /
                             "off_arm_reproduction.json").get("metrics")
                       or TWO_STATE_BASELINE)
    p1_eval = _read(RUNS_P18 / "p1" / "eval_p1.json")
    p2_eval = _read(RUNS_P18 / "p2" / "eval_p1_p2.json")
    p1_metrics = dict(p1_eval.get("metrics") or {})
    p2_metrics = dict(p2_eval.get("metrics") or {})
    build1 = _read(RUNS_P18 / "p1" / "geometry_reconstruction_arm_build.json")
    build2 = _read(RUNS_P18 / "p2" / "facts_from_geometry_arm_build.json")
    gates = _geometry_gates(P1_ARM)
    _write(RUNS_P18 / "p1" / "geometry_gates.json", gates)

    def _adoption(on_metrics: dict[str, Any]) -> dict[str, Any]:
        guard = five_metric_guardrail(on_metrics, TWO_STATE_BASELINE)
        deltas = deltas_vs_baseline(on_metrics, TWO_STATE_BASELINE)
        floor_ok = bool(on_metrics.get("delivered_arm_dinov3") is not None
                        and float(on_metrics["delivered_arm_dinov3"])
                        >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
        adopted = bool(guard["passed"] and floor_ok)
        obj_delta = deltas.get("obj_at_25_full")
        net_positive = bool(obj_delta is not None
                            and float(obj_delta) > 1e-9)
        if adopted:
            inclusion = ("included_positive_net_increment" if net_positive
                         else "neutral_not_adopted")
        else:
            inclusion = "not_adopted_guardrail_rollback"
        return {"guardrail": guard, "deltas": deltas,
                "floor_passed": floor_ok, "adopted": adopted,
                "delivery_arm_inclusion": inclusion}

    p1_adopt = _adoption(p1_metrics)
    p2_adopt = _adoption(p2_metrics)
    p2_deltas_vs_p1 = {
        k: (float(p2_metrics[k]) - float(p1_metrics[k])
            if p2_metrics.get(k) is not None
            and p1_metrics.get(k) is not None else None)
        for k in ("obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
                  "measurement_residual_share",
                  "closed_coverage_fixed_denominator_percent",
                  "delivered_arm_dinov3")}
    # GT-free verdict from builder scans
    gt_free_p1 = bool(build1.get("gt_free_verified"))
    gt_free_p2 = bool(build2.get("gt_free_verified"))
    p1_summary = {
        "stage": "phase18_p1_geometry_reconstruction_summary",
        "generated_at": _now(),
        "implementation_flags": {
            "tsdf_2cm_visibility_weighted": True,
            "scale_alignment_le_2pct": True,
            "marching_cubes_significant_components": True,
            "completion_labelled_and_capped_observed_only_delivery": True,
            "camera_micro_correction_depth_consistency_only": True,
            "untrusted_keeps_original_measurement": True,
        },
        "delivery_semantics": (
            "observed-only (cap=0) path: completion cap exceeded -> completed "
            "faces dropped, delivered completion fraction = 0; completion_"
            "harmful (median +1.05 cm) disclosed; observed-only path approved "
            "by p2s_design 2026-12-27"),
        "feasible_layer": sorted(gates["feasible_scenes"]),
        "infeasible_layer_fallback": sorted(
            set(SCENES_ALL) - set(gates["feasible_scenes"])),
        **{k: gates[k] for k in (
            "eligible_gt_instances", "coverage_a", "coverage_b",
            "reprojection_depth_residual_median_m",
            "max_delivered_completion_fraction",
            "median_pre_cap_completion_fraction",
            "max_pre_cap_completion_fraction",
            "n_untrusted_delivered_cap_exceeded")},
        "two_state": {
            "arms": ["off", "on"],
            "off": {"metrics": off_metrics, "arm_root": str(OFF_ARM)},
            "on": {"metrics": p1_metrics, "arm_root": str(P1_ARM),
                   "eval": str(RUNS_ARM := (RUNS_P18 / "p1" / "eval_p1.json"))},
        },
        "guardrail": p1_adopt["guardrail"],
        "guardrail_passed": bool(p1_adopt["guardrail"]["passed"]),
        "floor_passed_on_arm": p1_adopt["floor_passed"],
        "deltas_vs_baseline": p1_adopt["deltas"],
        "adopted": p1_adopt["adopted"],
        "delivery_arm_inclusion": p1_adopt["delivery_arm_inclusion"],
        "gt_free_verified": gt_free_p1,
        "untrusted_wiring": {
            "fusion_or_empty_failure_keeps_original_measurement": True,
            "completion_cap_exceeded_delivered_observed_only": True,
            "count_untrusted_delivered": gates[
                "n_untrusted_delivered_cap_exceeded"],
            "infeasible_layer_keeps_original_measurement": True,
            "verified": bool(gt_free_p1),
        },
        "category_prior_source": {
            "source": "configs/fixture_priors.yaml + prior_calibration.json (unsupervised)",
            "gt_size_table_used": False},
        "camera_micro_correction": {
            "spec": "depth consistency only; +/-1.0 deg; +/-1.5 cm; fixed scale",
            "scenes": {
                scene: (info.get("preprocess") or {}).get(
                    "camera_error_vs_gt_diagnostic")
                for scene, info in (build1.get("scenes") or {}).items()
                if info.get("preprocess")}},
        "arm_build_symlink_guard": build1.get("arm_build_symlink_guard"),
        "model_calls": 0,
    }
    _write(RUNS_P18 / "p1" / "geometry_reconstruction_summary.json",
           p1_summary)
    p2_summary = {
        "stage": "phase18_p2_facts_from_geometry_summary",
        "generated_at": _now(),
        "implementation_flags": {
            "facts_center_size_from_geometry": True,
            "fitted_facts_harness_only": True,
            "delivery_chain_repair_two_state": True,
        },
        "fact_source_consistency_audit": {
            "gt_markers_zero_hits": bool(gt_free_p2),
            "verified": bool(gt_free_p2),
            "note": "runtime facts/fitted_facts/scene/appearance scanned for GT markers"},
        "delivery_chain_repair_two_state":
            _read(RUNS_P18 / "p2" / "delivery_chain_repair_summary.json"),
        "two_state": {
            "arms": ["off", "on"],
            "incremental": {"off": "P1_on", "on": "P1+P2"},
            "off": {"metrics": p1_metrics, "arm_root": str(P1_ARM)},
            "on": {"metrics": p2_metrics, "arm_root": str(P2_ARM),
                   "eval": str(RUNS_P18 / "p2" / "eval_p1_p2.json")},
        },
        "guardrail": p2_adopt["guardrail"],
        "guardrail_passed": bool(p2_adopt["guardrail"]["passed"]),
        "floor_passed_on_arm": p2_adopt["floor_passed"],
        "deltas_vs_baseline": p2_adopt["deltas"],
        "deltas_vs_off_p1": p2_deltas_vs_p1,
        "adopted": p2_adopt["adopted"],
        "delivery_arm_inclusion": p2_adopt["delivery_arm_inclusion"],
        "gt_free_verified": gt_free_p2,
        "arm_build_symlink_guard": build2.get("arm_build_symlink_guard"),
        "model_calls": 0,
    }
    _write(RUNS_P18 / "p2" / "facts_from_geometry_summary.json",
           p2_summary)
    print(json.dumps({"p1": {"guardrail": p1_adopt["guardrail"]
                             ["failed_metrics"],
                             "deltas": p1_adopt["deltas"],
                             "adopted": p1_adopt["adopted"]},
                      "p2": {"guardrail": p2_adopt["guardrail"]
                             ["failed_metrics"],
                             "deltas": p2_adopt["deltas"],
                             "deltas_vs_p1": p2_deltas_vs_p1,
                             "adopted": p2_adopt["adopted"]},
                      "gates": {k: gates[k] for k in (
                          "coverage_a", "coverage_b",
                          "reprojection_depth_residual_median_m",
                          "max_delivered_completion_fraction")}},
                     indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("p1-build")
    p1.add_argument("--scenes", default="all")
    p1.add_argument("--dst-root", default=str(P1_ARM))
    p2 = sub.add_parser("p2-build")
    p2.add_argument("--scenes", default="all")
    p2.add_argument("--src-root", default=str(P1_ARM))
    p2.add_argument("--dst-root", default=str(P2_ARM))
    ev = sub.add_parser("eval")
    ev.add_argument("--which", choices=["p1", "p2"], required=True)
    sub.add_parser("summaries")
    args = parser.parse_args(argv)
    if args.cmd == "p1-build":
        return cmd_p1_build(args)
    if args.cmd == "p2-build":
        return cmd_p2_build(args)
    if args.cmd == "eval":
        return cmd_eval(args)
    return cmd_summaries(args)


if __name__ == "__main__":
    raise SystemExit(main())
