"""Phase 10 P1: deterministic placement refinement on frozen run artifacts.

All refinements are GT-free (runtime RGB / mask / depth / estimated cameras /
plans only) and deterministic (zero model calls).  Each switch is independent
for on/off attribution against the frozen Phase 9 P3 run artifacts:

* ``free_refit`` (default ON) — re-measure the two injected free probes from
  multi-view colour components (``p2s.measurement.box_refit.refit_free_probe``)
  and move each free object's delivered pose so its geometry centre follows
  the refitted measurement box; updates ``facts.json`` provenance.
* ``fixture_refit`` (default OFF) — robust multi-view evidence box refit for
  fixture objects (``refit_box_from_evidence``) + pose shift; available for
  attribution (measured-ideal experiments showed mixed/negative effect).
* ``plane_anchor`` (default OFF) — runtime plane anchoring: shift all objects
  vertically so the runtime floor plane lands on GT floor z under the frozen
  evaluation alignment's floor residual; kept for mapping attribution (P0
  counterfactual was slightly negative: Obj -0.011, OCD +1.07 cm).

``copy_run_hardlink`` clones a run directory with hard links; all rewrites go
through temp-file + ``os.replace`` so frozen source runs are never modified.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import numpy as np


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".p1tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def copy_run_hardlink(src: str | Path, dst: str | Path) -> None:
    """Clone a run directory into an independent materialized copy.

    Phase 17 incident fix (2026-12-27): the old implementation symlinked
    ``meshes`` / ``evidence`` / ``observations`` into the source tree.  Arm
    builders that wrote those files (e.g. the Phase 16 P2 fitted-facts
    materialization) wrote *through* the symlinks and mutated the frozen
    source arm and its ancestors.  All files and directories are now copied
    as real files (new inodes, symlinks dereferenced) so every rewrite stays
    inside ``dst``; the function name is kept for caller compatibility.
    """
    src, dst = Path(src), Path(dst)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    skip_top = {"derived", "evaluation", "traces"}
    for item in src.iterdir():
        if item.name in skip_top:
            continue
        target = dst / item.name
        _copy_tree_materialized(item, target, set())


def _copy_tree_materialized(src: Path, dst: Path, seen: set[Path]) -> None:
    """Recursively copy dereferencing symlinks into real files/dirs."""
    if src.is_symlink():
        resolved = src.resolve()
        if resolved in seen:
            raise RuntimeError(f"symlink cycle detected at {src}")
        seen = set(seen) | {resolved}
        src = resolved
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for item in sorted(src.iterdir()):
            _copy_tree_materialized(item, dst / item.name, seen)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _shift_facts_and_pose(object_dir: Path, *, new_bbox: dict[str, Any] | None,
                          delta: np.ndarray, method: str,
                          extra: dict[str, Any] | None = None) -> dict[str, Any]:
    facts_path = object_dir / "facts.json"
    facts = _read_json(facts_path)
    old_bbox = facts.get("bbox") or {}
    if new_bbox is not None:
        facts["bbox"] = new_bbox
    elif old_bbox:
        lo = np.asarray(old_bbox["min"], dtype=float) + delta
        hi = np.asarray(old_bbox["max"], dtype=float) + delta
        facts["bbox"] = {"min": lo.tolist(), "max": hi.tolist(),
                         "center": ((lo + hi) / 2.0).tolist(),
                         "size": (hi - lo).tolist()}
    conf = dict(facts.get("confidence") or {})
    conf.update({"phase10_refine": method,
                 "phase10_refit": True})
    if extra:
        conf.update(extra)
    facts["confidence"] = conf
    facts.setdefault("placement_refine", {})[method] = {
        "delta": delta.tolist(),
        **(extra or {}),
    }
    _write_json(facts_path, facts)

    fit_path = object_dir / "fit.json"
    fit = _read_json(fit_path)
    pose = dict(fit.get("pose") or {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]})
    xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]), dtype=float) + delta
    pose["xyz"] = xyz.tolist()
    fit["pose"] = pose
    fit.setdefault("placement_refine", {})[method] = {"delta": delta.tolist()}
    _write_json(fit_path, fit)
    return {"delta": delta.tolist(), "old_center": old_bbox.get("center"),
            "new_bbox": facts["bbox"]}


def _shift_pose_only(object_dir: Path, delta: np.ndarray, method: str) -> None:
    fit_path = object_dir / "fit.json"
    fit = _read_json(fit_path)
    pose = dict(fit.get("pose") or {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]})
    xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]), dtype=float) + delta
    pose["xyz"] = xyz.tolist()
    fit["pose"] = pose
    fit.setdefault("placement_refine", {})[method] = {"delta": delta.tolist()}
    _write_json(fit_path, fit)


def _visual_object_boxes(scene_xml: Path) -> dict[str, dict[str, Any]]:
    """Runtime-world AABB per object from the delivered scene.xml visuals."""
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    boxes: dict[str, list[np.ndarray]] = {}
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
        center, half = aabb[:3], aabb[3:]
        corners = np.asarray([[center[0] + sx * half[0],
                               center[1] + sy * half[1],
                               center[2] + sz * half[2]]
                              for sx in (-1, 1) for sy in (-1, 1)
                              for sz in (-1, 1)])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id], dtype=float)
        boxes.setdefault(object_id, []).append(np.stack([world.min(axis=0),
                                                         world.max(axis=0)]))
    out = {}
    for object_id, chunks in boxes.items():
        lo = np.min([c[0] for c in chunks], axis=0)
        hi = np.max([c[1] for c in chunks], axis=0)
        out[object_id] = {"min": lo.tolist(), "max": hi.tolist(),
                          "center": ((lo + hi) / 2.0).tolist(),
                          "size": (hi - lo).tolist()}
    return out


def refine_free_probes(run_dir: str | Path, p2_dir: str | Path, *,
                       apply: bool = True) -> dict[str, Any]:
    """Re-measure and re-place the two injected free probes (GT-free)."""
    from p2s.measurement.box_refit import free_pair_consistent, refit_free_probe

    run_dir, p2_dir = Path(run_dir), Path(p2_dir)
    plan = _read_json(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    cameras_path = p2_dir / "runtime_input" / "cameras.json"
    cameras = _read_json(cameras_path)
    rgb_dir = p2_dir / "runtime_input" / "rgb"
    depth_dir = p2_dir / "runtime_input" / "depth"
    probes = [oid for oid in plan_map
              if oid.startswith("p3_free")
              or str(plan_map[oid].get("category") or "").lower()
              in ("box", "cylinder", "small box", "small cylinder")]
    refits: dict[str, Any] = {}
    for oid in probes:
        entry = plan_map.get(oid) or {}
        refits[oid] = refit_free_probe(cameras, rgb_dir, depth_dir,
                                       entry.get("category"), oid)
    box_cluster = (refits.get("p3_free_box") or {}).get("cluster")
    cyl_cluster = (refits.get("p3_free_cylinder") or {}).get("cluster")
    pair_ok = free_pair_consistent(box_cluster, cyl_cluster)
    decisions: dict[str, Any] = {}
    for oid, refit in refits.items():
        object_dir = run_dir / "objects" / oid
        facts = _read_json(object_dir / "facts.json")
        old_bbox = facts.get("bbox") or {}
        old_plausible = bool(old_bbox.get("size")) and max(
            [float(v) for v in old_bbox["size"]]) <= 0.30
        cluster = (refit or {}).get("cluster")
        chosen = False
        reason = "no_color_cluster"
        if refit and cluster:
            if not pair_ok:
                reason = "pair_separation_inconsistent"
            elif int(cluster.get("n_views", 0)) >= 3:
                chosen, reason = True, "multi_view_consensus>=3"
            elif int(cluster.get("n_views", 0)) >= 2 and not old_plausible:
                chosen, reason = True, "old_box_implausible_and_2view_consensus"
            else:
                reason = "kept_old_2view_or_plausible"
        entry = plan_map.get(oid) or {}
        del entry
        delta = np.zeros(3)
        new_bbox = None
        old_center = None
        if chosen:
            center = np.asarray(cluster["center"], dtype=float)
            size = np.asarray(cluster["size"], dtype=float)
            new_bbox = {"min": (center - size / 2.0).tolist(),
                        "max": (center + size / 2.0).tolist(),
                        "center": center.tolist(),
                        "size": size.tolist()}
            old_center = np.asarray(old_bbox.get("center") or center, dtype=float)
            # pose shift follows the measured-centre change; geometry centre
            # follows the same delta (delivered box size is preserved by the
            # authored program, only placement moves).
            delta = center - old_center
        decisions[oid] = {
            "chosen": chosen, "reason": reason,
            "n_views": int(cluster.get("n_views", 0)) if cluster else 0,
            "views": cluster.get("views") if cluster else [],
            "pair_consistent": bool(pair_ok),
            "refit_size": cluster.get("size") if cluster else None,
            "delta": delta.tolist(),
        }
        target_center = None
        if apply and chosen:
            decisions[oid]["applied"] = _shift_facts_and_pose(
                object_dir, new_bbox=new_bbox, delta=delta,
                method="free_probe_color_component_refit",
                extra={"views_used": cluster.get("views"),
                       "n_views": cluster.get("n_views")})
            target_center = np.asarray(new_bbox["center"], dtype=float)
            _ = old_center
    report = {
        "stage": "phase10_p1_free_probe_refit",
        "run_dir": str(run_dir),
        "p2_dir": str(p2_dir),
        "applied": bool(apply),
        "pair_consistent": bool(pair_ok),
        "probes": decisions,
        "model_calls": 0,
    }
    if apply:
        # re-assemble scene.xml from the updated poses without rebuilding, then
        # close the loop: measured box center is the placement target for the
        # delivered geometry AABB (translation shifts the AABB exactly).
        from p2s.scene.assembly import integrate

        integrate(run_dir)
        scene_xml = run_dir / "scene" / "scene.xml"
        boxes = _visual_object_boxes(scene_xml)
        corrected = False
        for oid, decision in decisions.items():
            if not decision.get("chosen"):
                continue
            cluster = (refits.get(oid) or {}).get("cluster") or {}
            target = np.asarray(cluster.get("center"), dtype=float)
            if oid not in boxes or target.size != 3:
                continue
            current = np.asarray(boxes[oid]["center"], dtype=float)
            residual = target - current
            decision["assembly_center_residual_before"] = residual.tolist()
            if float(np.linalg.norm(residual)) > 1e-4:
                _shift_pose_only(run_dir / "objects" / oid, residual,
                                 "free_probe_assembly_center_closure")
                corrected = True
        if corrected:
            integrate(run_dir)
    _write_json(run_dir / "scene" / "placement_refine_report.json", report)
    return report


def refine_fixtures(run_dir: str | Path, *, apply: bool = False,
                    adopt_priors: bool = True) -> dict[str, Any]:
    """Optional fixture box refit (kept OFF by default; attribution only)."""
    from p2s.measurement.box_refit import refit_box_from_evidence

    run_dir = Path(run_dir)
    plan = _read_json(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    decisions: dict[str, Any] = {}
    for oid in plan_map:
        if oid.startswith("p3_free"):
            continue
        object_dir = run_dir / "objects" / oid
        refit = refit_box_from_evidence(object_dir, apply_prior=adopt_priors)
        if not refit:
            decisions[oid] = {"chosen": False, "reason": "no_evidence"}
            continue
        facts = _read_json(object_dir / "facts.json")
        old_center = np.asarray((facts.get("bbox") or {}).get("center") or
                                refit["bbox"]["center"], dtype=float)
        new_center = np.asarray(refit["bbox"]["center"], dtype=float)
        delta = new_center - old_center
        decisions[oid] = {
            "chosen": bool(apply), "n_views": refit["n_views"],
            "clusters": refit["n_clusters"],
            "prior": refit.get("prior"), "delta": delta.tolist(),
        }
        if apply:
            decisions[oid]["applied"] = _shift_facts_and_pose(
                object_dir, new_bbox=refit["bbox"], delta=delta,
                method="fixture_evidence_box_refit",
                extra={"views_used": refit["views_used"],
                       "n_views": refit["n_views"]})
    report = {"stage": "phase10_p1_fixture_refit", "run_dir": str(run_dir),
              "applied": bool(apply), "objects": decisions, "model_calls": 0}
    if apply:
        from p2s.scene.assembly import integrate

        integrate(run_dir)
    _write_json(run_dir / "scene" / "fixture_refit_report.json", report)
    return report


def floor_plane_z_residual(p2_dir: str | Path,
                           alignment: dict[str, Any]) -> dict[str, Any]:
    """Runtime floor plane z in the GT frame under ``alignment`` (eval side)."""
    from p2s.metrics.alignment import fit_runtime_floor_plane

    p2_dir = Path(p2_dir)
    cameras_path = p2_dir / "runtime_input" / "cameras.json"
    cameras = _read_json(cameras_path)
    depth_dir = p2_dir / "runtime_input" / "depth"
    depths = {}
    if depth_dir.is_dir():
        for path in sorted(depth_dir.glob("*.npy")):
            depths[path.stem] = np.load(path)
    floor = fit_runtime_floor_plane(cameras, depths)
    if floor is None:
        return {"found": False}
    n = np.asarray(floor["normal"], dtype=float)
    p0 = -float(floor["offset"]) * n
    R = np.asarray(alignment["rotation"], dtype=float)
    s = float(alignment["scale"])
    t = np.asarray(alignment["translation"], dtype=float)
    mapped = s * (R @ p0) + t
    return {"found": True, "floor_plane": floor,
            "mapped_floor_z": float(mapped[2]),
            "runtime_shift_for_zero_z": -float(mapped[2])}


def refine_plane_anchor(run_dir: str | Path, p2_dir: str | Path,
                        alignment: dict[str, Any], *, apply: bool = False
                        ) -> dict[str, Any]:
    """Optional runtime floor-plane anchor (kept OFF by default)."""
    run_dir = Path(run_dir)
    residual = floor_plane_z_residual(p2_dir, alignment)
    report: dict[str, Any] = {"stage": "phase10_p1_plane_anchor",
                              "run_dir": str(run_dir), "applied": bool(apply),
                              "model_calls": 0, **residual}
    if apply and residual.get("found") and abs(residual["mapped_floor_z"]) > 1e-4:
        # Convert GT-frame z shift back to the runtime frame.
        R = np.asarray(alignment["rotation"], dtype=float)
        s = float(alignment["scale"])
        dz_gt = -float(residual["mapped_floor_z"])
        delta_runtime = (R.T @ np.array([0.0, 0.0, dz_gt])) / s
        plan = _read_json(run_dir / "scene" / "plan.json")
        for entry in plan.get("objects") or []:
            oid = str(entry.get("object_id"))
            object_dir = run_dir / "objects" / oid
            if not (object_dir / "facts.json").exists():
                continue
            _shift_facts_and_pose(
                object_dir, new_bbox=None, delta=delta_runtime,
                method="runtime_floor_plane_anchor",
                extra={"dz_gt": dz_gt})
        from p2s.scene.assembly import integrate

        integrate(run_dir)
        report["delta_runtime"] = delta_runtime.tolist()
    _write_json(run_dir / "scene" / "plane_anchor_report.json", report)
    return report


def run_scene(scene: str, *, src_root: str | Path, p2_root: str | Path,
              out_root: str | Path, enable_free_refit: bool = True,
              enable_fixture_refit: bool = False,
              enable_plane_anchor: bool = False,
              gt_root: str | Path = "/mnt/E/pixel2sim/scenes_p8/_gt"
              ) -> dict[str, Any]:
    src_root, p2_root, out_root = Path(src_root), Path(p2_root), Path(out_root)
    scene_run = out_root / scene
    copy_run_hardlink(src_root / scene, scene_run)
    p2_dir = p2_root / scene
    report: dict[str, Any] = {"scene_id": scene, "run_dir": str(scene_run),
                              "flags": {
                                  "free_refit": enable_free_refit,
                                  "fixture_refit": enable_fixture_refit,
                                  "plane_anchor": enable_plane_anchor,
                              }}
    if enable_free_refit:
        report["free_probe_refit"] = refine_free_probes(
            scene_run, p2_dir, apply=True)
    if enable_fixture_refit:
        report["fixture_refit"] = refine_fixtures(scene_run, apply=True)
    if enable_plane_anchor:
        from tools.phase8.gap_closure_eval import scene_similarity_alignment

        alignment = scene_similarity_alignment(
            p2_dir / "runtime_input" / "cameras.json",
            Path(gt_root) / scene / "cameras.json")
        report["plane_anchor"] = refine_plane_anchor(
            scene_run, p2_dir, alignment, apply=True)
    _write_json(scene_run / "scene" / "refine_summary.json", report)
    return report
