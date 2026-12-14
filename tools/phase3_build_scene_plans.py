#!/usr/bin/env python3
"""Phase 3 P8: build the deterministic 10-entity plan for each scene.

Protocol (p2s_design, 2026-12-12): 8 fixture entities (prefer >=2 articulated
joints, then bounding-box volume) + the 2 free objects spawned by the renderer.
Writes ``scenes_p3/<scene_id>/plan.json`` for the coordinator.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROBOT_PREFIXES = ("mobilebase", "gripper", "manipulator", "mount", "_eef", "_target")

# SAM 3 needs a semantic noun, not an internal fixture id like "stack_3".
PROMPTS = (
    ("fridge", "a refrigerator"),
    ("refrigerator", "a refrigerator"),
    ("dishwasher", "a dishwasher"),
    ("microwave", "a microwave"),
    ("oven", "an oven"),
    ("stovetop", "a stovetop"),
    ("stove", "a stovetop"),
    ("hood", "a range hood"),
    ("toaster_oven", "a toaster oven"),
    ("toaster", "a toaster"),
    ("coffee_machine", "a coffee machine"),
    ("sink", "a kitchen sink"),
    ("cab", "a kitchen cabinet"),
    ("stack", "a kitchen cabinet"),
    ("island", "a kitchen island"),
    ("top", "a kitchen counter"),
    ("bottom", "a kitchen counter"),
    ("side_bottom", "a kitchen counter"),
)


def _prompt(group: str) -> str:
    key = group.lower()
    for prefix, prompt in PROMPTS:
        if prefix in key:
            return prompt
    return "a " + group.replace("_", " ")


def _group(key: str) -> str:
    for marker in ("_main_group", "_island_group", "_group"):
        if marker in key:
            key = key.split(marker)[0]
    return re.sub(r"_(left|right)$", "", key)


def _volume(truth: dict, group: str) -> float:
    import numpy as np

    points = [b["pos"] for b in truth.get("bodies", [])
              if _group(b["name"]) == group]
    if not points:
        return 0.0
    pts = np.asarray(points, dtype=float)
    extent = pts.max(axis=0) - pts.min(axis=0)
    return float(extent[0] * extent[1] * extent[2])


def build_plan(scene_id: str, census: dict, truth: dict) -> dict:
    details = census.get("entity_details") or {}
    groups: dict[str, dict] = {}
    for key, joints in details.items():
        group = _group(key)
        if any(group.startswith(prefix) or prefix in group for prefix in ROBOT_PREFIXES):
            continue
        entry = groups.setdefault(group, {"group": group, "joints": 0})
        entry["joints"] += len(joints)
    ranked = sorted(groups.values(),
                    key=lambda e: (0 if e["joints"] >= 2 else 1,
                                   -_volume(truth, e["group"]),
                                   e["group"]))
    fixtures = ranked[:8]
    objects = [{
        "object_id": e["group"],
        "category": _prompt(e["group"]).removeprefix("a ").removeprefix("an "),
        "segmentation_prompt": _prompt(e["group"]),
        "region": None,
        "dependencies": [],
        "measure_mode": "perceived",
        "expected_joints": e["joints"],
    } for e in fixtures]
    for object_id, category, prompt in (
            ("p3_free_box", "small box", "a small box"),
            ("p3_free_cylinder", "small cylinder", "a small cylinder")):
        objects.append({"object_id": object_id, "category": category,
                        "segmentation_prompt": prompt, "region": None,
                        "dependencies": [], "measure_mode": "perceived",
                        "free": True, "expected_joints": 0})
    return {"scene_id": scene_id, "source": "p2s_design_10_entity_protocol",
            "objects": objects}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--census", default="/mnt/E/pixel2sim/runs_p3/scene_census.json")
    parser.add_argument("--scenes", default="/mnt/E/pixel2sim/scenes_p3")
    args = parser.parse_args(argv)
    census = {s["scene_id"]: s for s in
              json.loads(Path(args.census).read_text(encoding="utf-8"))["scenes"]}
    root = Path(args.scenes)
    for scene_dir in sorted(p for p in root.iterdir()
                            if p.is_dir() and not p.name.startswith("_")):
        scene_id = scene_dir.name
        if scene_id not in census:
            print(f"[plans] no census for {scene_id}", flush=True)
            continue
        truth_path = root / "_gt" / scene_id / "scene_truth.json"
        truth = json.loads(truth_path.read_text(encoding="utf-8")) \
            if truth_path.exists() else {}
        plan = build_plan(scene_id, census[scene_id], truth)
        (scene_dir / "plan.json").write_text(
            json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[plans] {scene_id}: {len(plan['objects'])} objects "
              f"({', '.join(o['object_id'] for o in plan['objects'])})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
