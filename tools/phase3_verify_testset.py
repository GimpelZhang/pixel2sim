#!/usr/bin/env python3
"""Verify the Phase 3 object test set has no truth leakage (P3).

Checks every object named in ``selection.jsonl``: the input package holds only
RGB views, cameras and the public object prompt; the truth lives under ``_gt/``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_ROOT = Path("/mnt/E/pixel2sim/testset_p3")
FORBIDDEN_NAMES = ("articulation.json", "meta.json", "gt", "result.json")


def _check_object(root: Path, record: dict) -> list[str]:
    errors: list[str] = []
    object_id = record["object_id"]
    obj_dir = root / object_id
    if not obj_dir.is_dir():
        return [f"{object_id}: input directory missing"]
    if not (obj_dir / "cameras.json").exists():
        errors.append(f"{object_id}: cameras.json missing")
    if not (obj_dir / "object.json").exists():
        errors.append(f"{object_id}: object.json missing")
    views = sorted((obj_dir / "rgb").glob("*.png")) if (obj_dir / "rgb").is_dir() else []
    if len(views) < 4:
        errors.append(f"{object_id}: expected 4 RGB views, found {len(views)}")
    for name in FORBIDDEN_NAMES:
        if (obj_dir / name).exists():
            errors.append(f"{object_id}: truth leaked into input ({name})")
    for path in obj_dir.rglob("*"):
        if path.name in FORBIDDEN_NAMES:
            errors.append(f"{object_id}: leaked truth file {path.relative_to(obj_dir)}")
    gt_dir = root / "_gt" / object_id
    if not (gt_dir / "articulation.json").exists():
        errors.append(f"{object_id}: _gt articulation.json missing")
    if not (gt_dir / "gt").is_dir():
        errors.append(f"{object_id}: _gt/gt missing")
    cameras_path = obj_dir / "cameras.json"
    if cameras_path.exists():
        cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
        if len(cameras.get("views") or []) < 4:
            errors.append(f"{object_id}: cameras.json has fewer than 4 views")
        for view in cameras.get("views") or []:
            if "K" not in view or "T_world_to_cam" not in view:
                errors.append(f"{object_id}: camera view lacks K/T_world_to_cam")
                break
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    args = parser.parse_args(argv)
    root = Path(args.root)
    selection = root / "selection.jsonl"
    if not selection.exists():
        print(f"selection.jsonl missing: {selection}", file=sys.stderr)
        return 2
    records = [json.loads(line) for line in selection.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    errors: list[str] = []
    if len(records) != 20:
        errors.append(f"selection has {len(records)} objects, expected 20")
    for record in records:
        errors.extend(_check_object(root, record))
    if errors:
        for error in errors:
            print(f"FAIL {error}", file=sys.stderr)
        print(f"testset verify: {len(errors)} problems in {len(records)} objects")
        return 1
    print(f"testset verify: {len(records)} objects OK (no truth leakage)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
