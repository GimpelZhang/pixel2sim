#!/usr/bin/env python3
"""Phase 10 P2: F2 room-structure evaluation (clean DINOv3, fixed coverage).

Computes for each scene in ``runs_p10/p2``:

* Scene DINOv3 (clean appearance-only renders; estimated runtime cameras);
* fixed-denominator coverage (anti-inflation):
    numerator   = sum_e min(passing delivered closed area matched to element e,
                            GT element area demand)
    denominator = sum_e GT element area demand
  over e in {GT objects, GT structure (floor, walls, counters)}.  The object
  term uses the semantic_v2 E.3.3 assignment and closed delivered mesh areas;
  the structure term caps delivered parametric structure surface area by the
  GT structure demand (floor top + wall inner faces from the GT scene.xml,
  counter footprint union from GT fixture boxes).  Delivered-area-weighted
  coverage is reported as a reference only and never gates.
* structure geometry presence (floor + walls + counters per scene);
* structure area ratio (delivered structure surface / delivered object
  surface);
* clean-render audit (geometry + texture double check).

    tools/run.sh python tools/phase10/room_structure_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def gt_structure_demand(gt_dir: Path) -> dict[str, Any]:
    """GT structure area demand (floor top, wall inner faces, counter top)."""
    import mujoco

    scene_xml = gt_dir / "scene.xml"
    floor_area = 0.0
    wall_area = 0.0
    if scene_xml.exists():
        model = mujoco.MjModel.from_xml_path(str(scene_xml))
        for gid in range(int(model.ngeom)):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid) or ""
            if "backing" in name or name.endswith("_vis"):
                continue
            if name.startswith("floor_room"):
                size = np.asarray(model.geom_size[gid], dtype=float)
                dims = np.sort(2.0 * size)
                floor_area += float(dims[1] * dims[2])
            elif name.startswith("wall_") and "_room_g" in name:
                size = np.asarray(model.geom_size[gid], dtype=float)
                dims = np.sort(2.0 * size)
                wall_area += float(dims[1] * dims[2])
    # counter top footprint union from GT fixture boxes
    fixture = _read(gt_dir / "fixture_boxes.json")
    counter_area = 0.0
    groups = fixture.get("groups") or {}
    boxes = []
    for name, group in groups.items():
        bodies = " ".join(str(b) for b in (group.get("bodies") or []))
        if "counter" in name.lower() or "_counter" in bodies.lower():
            lo = group.get("min")
            hi = group.get("max")
            if lo and hi:
                boxes.append((float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])))
    if boxes:
        cell = 0.02
        xs = [b[0] for b in boxes] + [b[2] for b in boxes]
        ys = [b[1] for b in boxes] + [b[3] for b in boxes]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        nx = int(np.ceil((x1 - x0) / cell)) + 1
        ny = int(np.ceil((y1 - y0) / cell)) + 1
        grid = np.zeros((nx, ny), dtype=bool)
        for bx0, by0, bx1, by1 in boxes:
            i0 = max(0, int((bx0 - x0) / cell))
            i1 = min(nx, int(np.ceil((bx1 - x0) / cell)))
            j0 = max(0, int((by0 - y0) / cell))
            j1 = min(ny, int(np.ceil((by1 - y0) / cell)))
            grid[i0:i1, j0:j1] = True
        counter_area = float(grid.sum() * cell * cell)
    return {"floor_area": floor_area, "wall_area": wall_area,
            "counter_area": counter_area,
            "total_area": floor_area + wall_area + counter_area}


def evaluate(out_root: Path, p2_root: Path, gt_root: Path, scene_root: Path,
             *, compute_dinov3: bool = True) -> dict[str, Any]:
    from p2s.metrics.closure import scene_closure_from_run
    from p2s.metrics.placement import evaluate_placement
    from tools.phase8.gap_closure_eval import (
        assign_predictions_to_gt, predicted_object_boxes, scene_similarity_alignment,
        transform_box)
    from tools.phase9.clean_render_audit import audit_run

    rows = []
    for scene in SCENES:
        run_dir = out_root / scene
        p2_dir = p2_root / scene
        gt_dir = gt_root / scene
        manifest = _read(run_dir / "scene" / "structure_manifest.json")
        entities = manifest.get("entities") or []
        present = manifest.get("present") or {}
        # object placement/assignment + delivered mesh areas
        est_cameras = p2_dir / "runtime_input" / "cameras.json"
        alignment = scene_similarity_alignment(est_cameras, gt_dir / "cameras.json")
        raw = predicted_object_boxes(run_dir / "scene" / "scene.xml")
        predicted = {oid: transform_box(box, alignment) for oid, box in raw.items()}
        gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
        placement = evaluate_placement(gt_objects, assignment["merged"])
        closure = scene_closure_from_run(run_dir)
        mesh_area: dict[str, float] = {}
        for mesh in closure.get("meshes") or []:
            if not mesh.get("closed"):
                continue
            parts = Path(str(mesh.get("path") or "")).parts
            oid = parts[parts.index("objects") + 1] if "objects" in parts else ""
            mesh_area[oid] = mesh_area.get(oid, 0.0) + float(mesh.get("area") or 0.0)
        demand = gt_structure_demand(gt_dir)
        obj_numerator = 0.0
        obj_demand = 0.0
        for row in gt_objects:
            gid = str(row["id"])
            lo, hi = np.asarray(row["bbox_min"], float), np.asarray(row["bbox_max"], float)
            size = np.maximum(hi - lo, 0.0)
            gt_area = float(2.0 * (size[0] * size[1] + size[0] * size[2]
                                   + size[1] * size[2]))
            obj_demand += gt_area
            comps = [str(c) for c in (assignment["assignments"].get(gid) or [])]
            delivered = float(sum(mesh_area.get(c, 0.0) for c in comps))
            obj_numerator += min(delivered, gt_area) if comps else 0.0
        delivered_structure = float(sum(float(e.get("surface_area") or 0.0)
                                        for e in entities))
        struct_numerator = min(delivered_structure, demand["total_area"])
        denom = obj_demand + demand["total_area"]
        fixed_coverage = 100.0 * (obj_numerator + struct_numerator) / denom if denom > 0 else None
        object_coverage = 100.0 * obj_numerator / obj_demand if obj_demand > 0 else None
        delivered_objects_area = float(sum(mesh_area.values()))
        structure_ratio = (delivered_structure / delivered_objects_area
                           if delivered_objects_area > 0 else None)
        audit = audit_run(run_dir)
        dino_value = None
        if compute_dinov3:
            from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3

            try:
                dino = evaluate_scene_dinov3(
                    scene_root / scene, run_dir, cameras_path=est_cameras,
                    out_dir=run_dir / "evaluation" / "rgb16")
                dino_value = dino.get("scene_dinov3")
            except Exception as exc:
                dino_value = None
                audit.setdefault("reasons", []).append(f"dinov3: {exc}")
        structure_scene_pass = bool(
            present.get("floor") and int(present.get("walls") or 0) >= 1
            and int(present.get("counters") or 0) >= 1)
        rows.append({
            "scene_id": scene,
            "structure_present": present,
            "structure_scene_pass": structure_scene_pass,
            "n_entities": len(entities),
            "structure_area": delivered_structure,
            "structure_area_ratio": structure_ratio,
            "gt_structure_demand": demand,
            "object_demand_area": obj_demand,
            "object_coverage_fixed_percent": object_coverage,
            "closed_coverage_fixed_denominator_percent": fixed_coverage,
            "closed_coverage_delivered_weighted_percent": (
                (closure.get("coverage_penalty") or {}).get("closed_percent")),
            "scene_dinov3": dino_value,
            "placement": {"obj_at_25": placement.get("obj_at_25"),
                          "pair_at_10cm": placement.get("pair_at_10cm"),
                          "ocd_cm": placement.get("ocd_cm")},
            "clean_render_audit": audit,
        })
        print(f"[p2-eval] {scene}: struct={present} dino={dino_value} "
              f"fixed_cov={fixed_coverage:.2f}" if fixed_coverage is not None
              else f"[p2-eval] {scene}: struct={present} dino={dino_value}",
              flush=True)

    def mean(key):
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        return float(statistics.mean(vals)) if vals else None

    dino_vals = [r["scene_dinov3"] for r in rows if r.get("scene_dinov3") is not None]
    audit_all = all(r["clean_render_audit"].get("geometry_clean") is True
                    and r["clean_render_audit"].get("texture_clean") is True
                    for r in rows)
    return {
        "stage": "phase10_p2_room_structure_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(out_root),
        "scene_dinov3": float(statistics.mean(dino_vals)) if dino_vals else None,
        "scene_dinov3_valid_scenes": len(dino_vals),
        "closed_coverage_fixed_denominator_percent": mean(
            "closed_coverage_fixed_denominator_percent"),
        "closed_coverage_delivered_weighted_percent": mean(
            "closed_coverage_delivered_weighted_percent"),
        "object_coverage_fixed_percent": mean("object_coverage_fixed_percent"),
        "structure_geometry_scenes": int(sum(1 for r in rows if r["structure_scene_pass"])),
        "structure_area_ratio": mean("structure_area_ratio"),
        "clean_render_audit": {
            "geometry_clean": all(r["clean_render_audit"].get("geometry_clean") is True
                                  for r in rows),
            "texture_clean": all(r["clean_render_audit"].get("texture_clean") is True
                                 for r in rows),
            "passed": bool(audit_all),
        },
        "scenes": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p10/p2")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--no-dinov3", action="store_true")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p10/p2/room_structure_summary.json")
    args = parser.parse_args(argv)
    summary = evaluate(Path(args.run_root), Path(args.p2_root),
                       Path(args.gt_root), Path(args.scene_root),
                       compute_dinov3=not args.no_dinov3)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "scene_dinov3", "closed_coverage_fixed_denominator_percent",
        "object_coverage_fixed_percent", "structure_geometry_scenes",
        "structure_area_ratio", "clean_render_audit")}, indent=1, default=float))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
