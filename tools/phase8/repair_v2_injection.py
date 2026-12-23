#!/usr/bin/env python3
"""Phase 8 P5: fault-injection validation for repair v2 (manifold3d-driven).

Constructs synthetic two-body mesh run directories (manifold3d solids) with:

  * ``--faults`` (default 18) overlapping pairs whose intersection thickness
    exceeds 0.005 (the paper E.6 penetration criterion): repair v2 must detect
    them and recover to zero penetrating pairs;
  * ``--negatives`` (default 18) well-separated pairs: repair v2 must make zero
    moves (false-repair count 0).

Rates reported: detection, recovered, false_repair.

    tools/run.sh python tools/phase8/repair_v2_injection.py \
        --out /mnt/E/pixel2sim/runs_p8/p5/injection/summary.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
import sys
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.repair_v2 import repair_run  # noqa: E402


def _box_obj(path: Path, extents: tuple[float, float, float]):
    import trimesh

    path.parent.mkdir(parents=True, exist_ok=True)
    trimesh.creation.box(extents=extents).export(path)


def _make_run(root: Path, objects: list[dict[str, Any]]) -> None:
    (root / "scene").mkdir(parents=True, exist_ok=True)
    for index, item in enumerate(objects):
        oid = item["id"]
        directory = root / "objects" / oid
        (directory / "meshes").mkdir(parents=True, exist_ok=True)
        size = item["size"]
        _box_obj(directory / "meshes" / "box.obj",
                 (size[0], size[1], size[2]))
        xml = f'''<mujoco model="{oid}">
  <compiler angle="radian" meshdir="meshes"/>
  <asset><mesh name="v_mesh" file="box.obj"/></asset>
  <worldbody>
    <body name="{oid}__body" pos="0 0 0">
      <freejoint name="{oid}_free"/>
      <inertial pos="0 0 0" mass="1" diaginertia="0.1 0.1 0.1"/>
      <geom name="{oid}_v" type="mesh" mesh="v_mesh" group="2" contype="0" conaffinity="0" mass="0"/>
      <geom name="{oid}_col" type="box" size="{size[0] / 2} {size[1] / 2} {size[2] / 2}" contype="1" conaffinity="1"/>
    </body>
  </worldbody>
</mujoco>
'''
        (directory / "object.xml").write_text(xml, encoding="utf-8")
        center = item["center"]
        (directory / "fit.json").write_text(json.dumps({
            "pose": {"xyz": center, "rpy": [0.0, 0.0, 0.0]},
            "source": "p5_fault_injection"}), encoding="utf-8")
        lo = [center[i] - size[i] / 2 for i in range(3)]
        hi = [center[i] + size[i] / 2 for i in range(3)]
        (directory / "facts.json").write_text(json.dumps({
            "object_id": oid,
            "bbox": {"min": lo, "max": hi, "size": size, "center": center},
        }), encoding="utf-8")
    plan = {"scene_id": root.name, "objects": [
        {"object_id": item["id"], "category": "box", "free": True}
        for item in objects]}
    (root / "scene" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (root / "scene" / "free_objects.json").write_text(
        json.dumps({"free_objects": [item["id"] for item in objects]}),
        encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--faults", type=int, default=18)
    parser.add_argument("--negatives", type=int, default=18)
    parser.add_argument("--max-iterations", type=int, default=12)
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p8/p5/injection/summary.json")
    args = parser.parse_args(argv)
    rows: list[dict[str, Any]] = []
    root = Path(args.out).parent / "cases"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    for index in range(int(args.faults)):
        size_a = [0.20, 0.20, 1.0]
        size_b = [0.20, 0.20, 1.0]
        overlap = 0.02 + 0.01 * (index % 8)          # 0.02..0.09 m
        x_a = 1.5 + 0.05 * index
        x_b = x_a + 0.20 - overlap                  # overlap along x
        case = root / f"fault_{index:02d}"
        if case.exists():
            shutil.rmtree(case)
        _make_run(case / "src", [
            {"id": "a", "center": [x_a, 0.5, 0.5], "size": size_a},
            {"id": "b", "center": [x_b, 0.5, 0.5], "size": size_b}])
        ledger = repair_run(case / "src", case / "out",
                            max_iterations=args.max_iterations)
        before = ledger["before"]["ppen_percent"]
        after = ledger["after"]["ppen_percent"]
        row = {"case": case.name, "fault": True, "overlap_m": overlap,
               "before_ppen": before, "after_ppen": after,
               "moves": len(ledger["moves"]),
               "detected": bool(before > 0.0),
               "recovered": bool(after == 0.0)}
        rows.append(row)
    for index in range(int(args.negatives)):
        x_a = 1.5 + 0.05 * index
        x_b = x_a + 0.60                         # separated
        case = root / f"negative_{index:02d}"
        if case.exists():
            shutil.rmtree(case)
        _make_run(case / "src", [
            {"id": "a", "center": [x_a, 0.5, 0.5], "size": [0.20, 0.20, 1.0]},
            {"id": "b", "center": [x_b, 0.5, 0.5], "size": [0.20, 0.20, 1.0]}])
        ledger = repair_run(case / "src", case / "out",
                            max_iterations=args.max_iterations)
        rows.append({
            "case": case.name, "fault": False,
            "before_ppen": ledger["before"]["ppen_percent"],
            "after_ppen": ledger["after"]["ppen_percent"],
            "moves": len(ledger["moves"]),
            "false_repair": bool(ledger["moves"] or
                                 ledger["before"]["ppen_percent"] != 0.0),
        })
    faults = [r for r in rows if r["fault"]]
    negatives = [r for r in rows if not r["fault"]]
    summary = {
        "tool": "tools/phase8/repair_v2_injection.py",
        "faults": len(faults),
        "negatives": len(negatives),
        "detection_rate": (sum(1 for r in faults if r["detected"]) / len(faults)
                           if faults else None),
        "recovery_rate": (sum(1 for r in faults if r["recovered"]) / len(faults)
                          if faults else None),
        "false_repairs": sum(1 for r in negatives if r["false_repair"]),
        "cases": rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "faults", "negatives", "detection_rate", "recovery_rate",
        "false_repairs")}, indent=2))
    return 0 if (summary["detection_rate"] == 1.0
                 and summary["recovery_rate"] == 1.0
                 and summary["false_repairs"] == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
