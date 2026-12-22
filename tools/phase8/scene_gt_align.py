#!/usr/bin/env python3
"""Phase 8 P2: extract evaluation-only GT objects for placement metrics (F3⑤).

The GT object set follows the project's deterministic 10-entity scene
protocol (8 fixture units selected by articulated joints >= 2 then volume +
the 2 injected free-standing probe objects).  It is fixed independently of the
model planning call and lives only under ``scenes_p8/_gt/<scene>/``; runtime
entries never read it.

Output ``gt_objects.json`` (schema consumed by ``p2s.metrics.placement``):

    {"scene_id", "source": "deterministic_10_entity_gt", "gt_only": true,
     "objects": [{"id", "category", "center", "bbox_min", "bbox_max",
                  "diagonal", "free"}]}

    python3 tools/phase8/scene_gt_align.py \
        --gt-dir /mnt/E/pixel2sim/scenes_p8/_gt/robocasa_layout02_style01
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


def _load_plan_builder():
    path = ROOT / "tools" / "phase3_build_scene_plans.py"
    spec = importlib.util.spec_from_file_location("phase3_build_scene_plans", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _fixture_ids(gt_dir: Path, scene_id: str,
                 census_entry: dict[str, Any] | None,
                 truth: dict[str, Any] | None) -> tuple[list[dict[str, Any]], str]:
    # 1. Explicit GT entity plan (saved during scene preparation).
    entity_plan_path = gt_dir / "gt_entity_plan.json"
    if entity_plan_path.exists():
        plan = json.loads(entity_plan_path.read_text(encoding="utf-8"))
        return plan.get("objects") or [], "gt_entity_plan.json"
    # 2. Legacy old-protocol plan (deterministic Phase 3 protocol; evaluation copy).
    for candidate in (gt_dir / "legacy_old_protocol" / "plan.json",
                      gt_dir / "plan.json"):
        if candidate.exists():
            plan = json.loads(candidate.read_text(encoding="utf-8"))
            if plan.get("source") == "p2s_design_10_entity_protocol":
                return plan.get("objects") or [], str(candidate)
    # 3. Rebuild from census + truth with the same deterministic rule.
    if census_entry is not None and truth is not None:
        builder = _load_plan_builder()
        plan = builder.build_plan(scene_id, census_entry, truth)
        return plan.get("objects") or [], "rebuilt_from_census_truth"
    raise FileNotFoundError(
        f"{scene_id}: no gt_entity_plan / legacy plan / census+truth available")


def _free_box(entry: dict[str, Any]) -> tuple[list[float], list[float]]:
    import numpy as np

    pos = np.asarray(entry["pos"], dtype=float)
    size = [float(v) for v in entry.get("size") or []]
    kind = str(entry.get("type") or "box").lower()
    if kind == "box":
        half = np.asarray(size[:3] if len(size) >= 3 else [size[0]] * 3, dtype=float)
    elif kind == "cylinder":
        radius = float(size[0]) if size else 0.03
        half_height = float(size[1]) if len(size) > 1 else 0.05
        half = np.asarray([radius, radius, half_height], dtype=float)
    else:
        half = np.asarray(size if len(size) == 3 else [0.05] * 3, dtype=float)
    return (pos - half).tolist(), (pos + half).tolist()


def build_gt_objects(gt_dir: Path, scene_id: str, *,
                     census_entry: dict[str, Any] | None = None,
                     truth: dict[str, Any] | None = None) -> dict[str, Any]:
    import numpy as np

    fixture_boxes_path = gt_dir / "fixture_boxes.json"
    fixture_boxes = (json.loads(fixture_boxes_path.read_text(encoding="utf-8"))
                     if fixture_boxes_path.exists() else {})
    groups = fixture_boxes.get("groups") or {}
    instances = fixture_boxes.get("instances") or []
    free_path = gt_dir / "free_objects.json"
    free_data = (json.loads(free_path.read_text(encoding="utf-8"))
                 if free_path.exists() else {})
    free_by_name = {str(item["name"]): item
                    for item in free_data.get("free_objects") or []}
    if truth is None and (gt_dir / "scene_truth.json").exists():
        truth = json.loads((gt_dir / "scene_truth.json").read_text(encoding="utf-8"))

    entity_plan, source = _fixture_ids(gt_dir, scene_id, census_entry, truth)
    objects: list[dict[str, Any]] = []
    missing: list[str] = []
    for entry in entity_plan:
        object_id = str(entry.get("object_id"))
        if entry.get("free") or object_id.startswith("p3_free"):
            free_entry = free_by_name.get(object_id)
            if free_entry is None:
                missing.append(object_id)
                continue
            lo, hi = _free_box(free_entry)
            center = ((np.asarray(lo) + np.asarray(hi)) / 2.0).tolist()
            objects.append({
                "id": object_id,
                "category": entry.get("category"),
                "free": True,
                "center": center,
                "bbox_min": lo,
                "bbox_max": hi,
                "diagonal": float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))),
            })
            continue
        group = groups.get(object_id)
        if group is None:
            matching = [inst for inst in instances
                        if str(inst.get("group")) == object_id]
            if not matching:
                missing.append(object_id)
                continue
            lo = np.min([inst["min"] for inst in matching], axis=0)
            hi = np.max([inst["max"] for inst in matching], axis=0)
            lo, hi = lo.tolist(), hi.tolist()
        else:
            lo = [float(v) for v in group["min"]]
            hi = [float(v) for v in group["max"]]
        center = ((np.asarray(lo) + np.asarray(hi)) / 2.0).tolist()
        objects.append({
            "id": object_id,
            "category": entry.get("category"),
            "free": False,
            "center": center,
            "bbox_min": lo,
            "bbox_max": hi,
            "diagonal": float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))),
        })
    return {
        "scene_id": scene_id,
        "source": "deterministic_10_entity_gt",
        "entity_source": source,
        "gt_only": True,
        "note": "evaluation-only ground truth; never read by runtime entries",
        "objects": objects,
        "missing": missing,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gt-dir", required=True)
    parser.add_argument("--scene-id", default=None)
    parser.add_argument("--census-file", default="/mnt/E/pixel2sim/runs_p3/scene_census.json")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    gt_dir = Path(args.gt_dir)
    scene_id = args.scene_id or gt_dir.name
    census_entry = None
    truth = None
    census_path = Path(args.census_file)
    if census_path.exists():
        data = json.loads(census_path.read_text(encoding="utf-8")) or {}
        for entry in data.get("scenes") or []:
            if entry.get("scene_id") == scene_id:
                census_entry = entry
                break
    if (gt_dir / "scene_truth.json").exists():
        truth = json.loads((gt_dir / "scene_truth.json").read_text(encoding="utf-8"))
    result = build_gt_objects(gt_dir, scene_id, census_entry=census_entry,
                              truth=truth)
    if (result.get("entity_source") == "rebuilt_from_census_truth"
            and census_entry is not None and truth is not None):
        plan_path = gt_dir / "gt_entity_plan.json"
        if not plan_path.exists():
            builder = _load_plan_builder()
            plan = builder.build_plan(scene_id, census_entry, truth)
            plan["gt_only"] = True
            plan["note"] = "evaluation-only deterministic GT entity plan"
            plan_path.write_text(
                json.dumps(plan, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
    out = Path(args.out) if args.out else gt_dir / "gt_objects.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({
        "scene_id": scene_id,
        "objects": len(result["objects"]),
        "missing": result["missing"],
        "entity_source": result["entity_source"],
        "out": str(out),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
