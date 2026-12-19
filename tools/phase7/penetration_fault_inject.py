#!/usr/bin/env python3
"""Phase 7 P3: fault injection validation for scene penetration governance.

Creates deterministic synthetic run directories (box objects integrated into a
scene) and evaluates ``p2s.scene.penetration_repair``:

* **>=15 fault cases** across overlap/duplicate, penetration and scale
  distortion, including small objects (6 cm class);
* **>=15 normal negative samples** (non-penetrating layouts) - the repair must
  make zero changes (false-repair count must be 0).

Rates: detection >=95%, recovered no-penetration >=90%, false repairs = 0.

    tools/run.sh python tools/phase7/penetration_fault_inject.py \
        --out /mnt/E/pixel2sim/runs_p7/p3/fault_injection
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path("/mnt/E/pixel2sim")


def _write_box_object(object_dir: Path, object_id: str, center_bottom: list[float],
                      size: list[float]) -> None:
    from p2s.measurement.facts import make_facts, write_facts

    lo = [center_bottom[0] - size[0] / 2.0,
          center_bottom[1] - size[1] / 2.0, center_bottom[2]]
    hi = [center_bottom[0] + size[0] / 2.0,
          center_bottom[1] + size[1] / 2.0,
          center_bottom[2] + size[2]]
    object_dir.mkdir(parents=True, exist_ok=True)
    root = ET.Element("mujoco", {"model": object_id})
    ET.SubElement(root, "compiler", {"angle": "radian", "autolimits": "true"})
    worldbody = ET.SubElement(root, "worldbody")
    body = ET.SubElement(worldbody, "body", {"name": object_id,
                                             "pos": "0 0 0"})
    ET.SubElement(body, "geom", {
        "name": f"{object_id}_geom", "type": "box",
        "size": " ".join(f"{v / 2.0:.9g}" for v in size),
        "pos": f"0 0 {size[2] / 2.0:.9g}",
        "friction": "0.5 0.005 0.0001",
    })
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(object_dir / "object.xml", encoding="utf-8",
                               xml_declaration=False)
    (object_dir / "fit.json").write_text(json.dumps({
        "pose": {"xyz": list(center_bottom), "rpy": [0.0, 0.0, 0.0]},
        "source": "fault_injection_fixture",
    }, indent=2) + "\n", encoding="utf-8")
    facts = make_facts(
        object_id,
        bbox={"min": lo, "max": hi, "size": list(size),
              "center": [(lo[i] + hi[i]) / 2.0 for i in range(3)]},
        source={"kind": "inferred", "method": "fault_injection_fixture"},
        notes=["synthetic injection object"],
        confidence={"kind": "high", "untrusted": False,
                    "method": "fault_injection_fixture"})
    write_facts(object_dir / "facts.json", facts)


def _build_run(run_dir: Path, objects: list[dict[str, Any]]) -> None:
    from p2s.scene.assembly import export_scene

    if run_dir.exists():
        shutil.rmtree(run_dir)
    (run_dir / "scene").mkdir(parents=True, exist_ok=True)
    plan_objects = []
    for item in objects:
        _write_box_object(run_dir / "objects" / item["id"],
                          item["id"], item["center"], item["size"])
        plan_objects.append({"object_id": item["id"], "category": "box",
                             "free": True})
    (run_dir / "scene" / "plan.json").write_text(json.dumps({
        "scene_id": run_dir.name, "objects": plan_objects,
    }, indent=2) + "\n", encoding="utf-8")
    (run_dir / "scene" / "free_objects.json").write_text(json.dumps({
        "free_objects": [item["id"] for item in objects],
    }, indent=2) + "\n", encoding="utf-8")
    export_scene(run_dir)


def _baseline_objects(offset: float = 0.0) -> list[dict[str, Any]]:
    objects = []
    index = 0
    for row in range(2):
        for col in range(4):
            size = [0.08, 0.07, 0.06] if index % 2 == 0 else [0.06, 0.06, 0.06]
            objects.append({
                "id": f"box_{index}",
                "center": [offset + 0.30 * col, 0.30 * row, 0.0],
                "size": size,
            })
            index += 1
    return objects


def _apply_fault(kind: str, index: int) -> tuple[list[dict[str, Any]],
                                                 dict[str, Any]]:
    objects = _baseline_objects()
    meta: dict[str, Any] = {"kind": kind}
    if kind == "overlap":
        # Duplicate an existing small object at the same centre.
        source = dict(objects[index % len(objects)])
        duplicate = {"id": f"dup_{index}", "center": list(source["center"]),
                     "size": list(source["size"])}
        objects.append(duplicate)
        meta.update({"duplicate_of": source["id"],
                     "fault_object": duplicate["id"]})
    elif kind == "penetration":
        # Shift a small object toward its right neighbour so the AABBs overlap.
        idx = index % 3
        small = objects[idx]
        neighbour = objects[idx + 1]
        overlap = 0.008 + 0.003 * (index % 3)
        target_x = (small["center"][0] + neighbour["center"][0]) / 2.0
        # Move the small object to the right by its half width plus overlap.
        shift = (neighbour["center"][0] - small["center"][0]
                 - (small["size"][0] + neighbour["size"][0]) / 2.0
                 + overlap)
        small["center"] = [small["center"][0] + shift,
                           small["center"][1], small["center"][2]]
        meta.update({"fault_object": small["id"], "overlap_m": overlap})
    elif kind == "scale":
        # Inflate one box along x so it overlaps its neighbour.
        idx = index % 3
        small = objects[idx]
        neighbour = objects[idx + 1]
        gap = (neighbour["center"][0] - small["center"][0]
               - (small["size"][0] + neighbour["size"][0]) / 2.0)
        extra = 0.010 + 0.004 * (index % 3)
        small["size"] = [small["size"][0] + (gap + extra) * 1.0,
                         small["size"][1], small["size"][2]]
        # Keep the box centred so the inflated extent overlaps the neighbour.
        small["center"] = [small["center"][0] + (gap + extra) / 2.0,
                           small["center"][1], small["center"][2]]
        meta.update({"fault_object": small["id"],
                     "inflation_m": extra})
    return objects, meta


def _negative_objects(seed: int) -> list[dict[str, Any]]:
    rng = np.random.default_rng(seed)
    objects = []
    for index in range(6):
        row, col = divmod(index, 3)
        size = [float(0.06 + 0.02 * rng.random()),
                float(0.06 + 0.02 * rng.random()), 0.06]
        jitter = 0.02 * (rng.random(2) - 0.5)
        objects.append({
            "id": f"neg_{seed}_{index}",
            "center": [0.35 * col + jitter[0], 0.35 * row + jitter[1], 0.0],
            "size": size,
        })
    return objects


def _evaluate_case(case_dir: Path, objects: list[dict[str, Any]],
                   *, negative: bool, meta: dict[str, Any]) -> dict[str, Any]:
    from p2s.scene.penetration_repair import load_config, repair_scene
    from p2s.scene.scan import scene_scan

    _build_run(case_dir, objects)
    before = scene_scan(case_dir / "scene" / "scene.xml")
    result = repair_scene(case_dir, load_config(), apply=True)
    after = scene_scan(case_dir / "scene" / "scene.xml")
    actions = result["duplicates"]["actions"] + \
        result["repair"]["adjustments"]
    issues = result["duplicates"]["issues"] + result["repair"]["issues"]
    changed = bool(actions) or bool(result["repair"]["untrusted_objects"])
    final_pairs = int(after.get("penetrating_pairs") or 0)
    row = {
        **meta,
        "case": case_dir.name,
        "negative": negative,
        "before_ppen_percent": before.get("ppen_percent"),
        "before_penetrating_pairs": before.get("penetrating_pairs"),
        "after_ppen_percent": after.get("ppen_percent"),
        "after_penetrating_pairs": final_pairs,
        "after_max_penetration_m": after.get("max_penetration_m"),
        "actions": len(actions),
        "issues": len(issues),
        "detected": bool(actions),
    }
    if negative:
        row["false_repair"] = bool(changed)
    else:
        row["fixed"] = bool(final_pairs == 0)
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p3"
                                    / "fault_injection"))
    parser.add_argument("--faults-per-kind", type=int, default=6)
    parser.add_argument("--negatives", type=int, default=15)
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, write_json

    out_root = assert_writable(Path(args.out))
    out_root.mkdir(parents=True, exist_ok=True)
    rows = []
    for kind in ("overlap", "penetration", "scale"):
        for index in range(max(1, args.faults_per_kind)):
            objects, meta = _apply_fault(kind, index)
            case_dir = out_root / "cases" / f"{kind}_{index:02d}"
            rows.append(_evaluate_case(case_dir, objects, negative=False,
                                       meta=meta))
    for index in range(max(1, args.negatives)):
        objects = _negative_objects(1000 + index)
        case_dir = out_root / "negatives" / f"negative_{index:02d}"
        rows.append(_evaluate_case(case_dir, objects, negative=True,
                                   meta={"kind": "negative"}))
    faults = [row for row in rows if not row["negative"]]
    negatives = [row for row in rows if row["negative"]]
    detection_rate = (sum(1 for row in faults if row["detected"])
                      / max(len(faults), 1))
    fix_rate = (sum(1 for row in faults if row.get("fixed"))
                / max(len(faults), 1))
    false_repairs = sum(1 for row in negatives if row.get("false_repair"))
    summary = {
        "schema_version": 1,
        "n_fault_cases": len(faults),
        "n_negative_samples": len(negatives),
        "detection_rate": detection_rate,
        "fix_no_penetration_rate": fix_rate,
        "negative_false_repairs": false_repairs,
        "thresholds": {"detection": 0.95, "fix": 0.90,
                       "negative_false_repairs": 0},
        "ok": bool(len(faults) >= 15 and len(negatives) >= 15
                   and detection_rate >= 0.95 and fix_rate >= 0.90
                   and false_repairs == 0),
        "cases": rows,
    }
    write_json(out_root / "summary.json", summary)
    print(json.dumps({key: summary[key] for key in (
        "n_fault_cases", "n_negative_samples", "detection_rate",
        "fix_no_penetration_rate", "negative_false_repairs", "ok")},
        ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
