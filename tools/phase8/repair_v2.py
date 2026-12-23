#!/usr/bin/env python3
"""Phase 8 P5: penetration repair v2 driven by manifold3d (E.6) penetrating pairs.

Driver list = ``p2s.metrics.ppen_paper.evaluate_scene`` rest-state penetrating
link pairs (manifold3d d=2V/(AD)>0.005, all link pairs, no exemption — the
same definition as F6 ①/②).  ``mj_geomDistance`` max penetration is used only
as a fast screen/record.

For each penetrating cross-object pair the repair computes the object AABB
overlap and translates one object along the minimum-separation axis **inside
the existing trust interval**
(``|delta| <= min(max(0.25*|v|, 0.025), 0.5*half_size)``); no out-of-interval
forced moves.  Pairs that cannot be separated inside the trust interval are
recorded as unresolved in the issue ledger (never hidden).  After each
iteration the scene is re-integrated and re-evaluated with ppen_paper.

    tools/run.sh python tools/phase8/repair_v2.py \
        --run-dir <full run> --out-dir <P5 run dir>
"""

from __future__ import annotations

import os
os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

DEFAULT_MARGIN_M = 0.004
DEFAULT_MAX_ITER = 40


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=str) + "\n", encoding="utf-8")


def repair_run(run_dir: str | Path, out_dir: str | Path, *,
               max_iterations: int = DEFAULT_MAX_ITER,
               margin_m: float = DEFAULT_MARGIN_M,
               params: dict[str, Any] | None = None) -> dict[str, Any]:
    import numpy as np
    from p2s.metrics.ppen_paper import evaluate_scene
    from p2s.scene.assembly import export_scene
    from p2s.scene.penetration_repair import (_load_pose, _set_pose,
                                              load_config, trust_allowance,
                                              world_object_boxes)

    run_dir = Path(run_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(run_dir, out_dir,
                    ignore=shutil.ignore_patterns("evaluation", "derived"))
    cfg = params if params is not None else load_config()
    trust = cfg.setdefault("trust_interval", {
        "relative": 0.25, "floor_m": 0.025, "half_size_cap_fraction": 0.5})
    objects_dir = out_dir / "objects"
    object_ids = sorted(p.name for p in objects_dir.iterdir()
                        if p.is_dir() and (p / "object.xml").exists())

    xml = out_dir / "scene" / "scene.xml"
    if not xml.exists():
        export_scene(out_dir)
    before = evaluate_scene(xml, state_mode="rest")
    moves: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    started = time.monotonic()
    current = before
    for iteration in range(1, int(max_iterations) + 1):
        details = (current.get("rest") or {}).get("details") or []
        if not details:
            break
        boxes = world_object_boxes(out_dir / "scene" / "scene.xml")
        changed = False
        seen_pairs: set[tuple[str, str]] = set()
        for detail in details:
            oa = str(detail.get("object_a"))
            ob = str(detail.get("object_b"))
            if not oa or not ob:
                # derive from link ids
                oa = str(detail.get("link_a", "")).split("::", 1)[0]
                ob = str(detail.get("link_b", "")).split("::", 1)[0]
            if oa == ob:
                unresolved.append({
                    "iteration": iteration, "objects": [oa],
                    "reason": "intra_object_pair_not_translation_repairable",
                    "link_a": detail.get("link_a"),
                    "link_b": detail.get("link_b"),
                    "d": detail.get("d")})
                continue
            key = tuple(sorted((oa, ob)))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            box_a, box_b = boxes.get(oa), boxes.get(ob)
            if not box_a or not box_b:
                unresolved.append({"iteration": iteration, "objects": [oa, ob],
                                   "reason": "missing_object_box"})
                continue
            lo = np.maximum(box_a["min"], box_b["min"])
            hi = np.minimum(box_a["max"], box_b["max"])
            overlap = hi - lo
            if not np.any(overlap > 0):
                # Manifold3d overlap exists but AABB overlap is zero (nested/
                # disjoint-box geometry); record and continue.
                unresolved.append({
                    "iteration": iteration, "objects": [oa, ob],
                    "reason": "separating_axis_not_in_aabb_overlap",
                    "d": detail.get("d")})
                continue
            axis = int(np.argmin(overlap))
            needed = float(overlap[axis]) + float(margin_m)
            ca = np.asarray(box_a["center"], dtype=float)
            cb = np.asarray(box_b["center"], dtype=float)
            sign = 1.0 if ca[axis] >= cb[axis] else -1.0
            candidates = []
            for oid, box, direction in ((oa, box_a, sign), (ob, box_b, -sign)):
                object_dir = objects_dir / oid
                pose = _load_pose(object_dir)
                half = float(box["size"][axis]) / 2.0
                allowance = trust_allowance(float(pose["xyz"][axis]), half, trust)
                move = min(needed, allowance)
                if move > 1e-6:
                    candidates.append((move, oid, direction, allowance))
            if not candidates:
                unresolved.append({
                    "iteration": iteration, "objects": [oa, ob],
                    "reason": "trust_interval_exceeded", "needed_m": needed,
                    "d": detail.get("d")})
                continue
            # Prefer the candidate that can fully resolve; else the larger move.
            candidates.sort(key=lambda item: (item[0] >= needed, item[0]), reverse=True)
            move, oid, direction, allowance = candidates[0]
            object_dir = objects_dir / oid
            pose = _load_pose(object_dir)
            axis_name = ("x", "y", "z")[axis]
            before_value = float(pose["xyz"][axis])
            pose["xyz"][axis] = before_value + float(direction * move)
            _set_pose(object_dir, pose,
                      "phase8_p5_repair_v2_manifold_pair")
            moves.append({
                "iteration": iteration,
                "object_id": oid,
                "paired_with": ob if oid == oa else oa,
                "axis": axis_name,
                "delta_m": float(direction * move),
                "needed_m": needed,
                "allowance_m": float(allowance),
                "full_resolution": bool(move >= needed - 1e-9),
                "link_pair_d": detail.get("d"),
                "pose_before": before_value,
                "pose_after": float(pose["xyz"][axis]),
            })
            changed = True
        if not changed:
            break
        export_scene(out_dir)
        current = evaluate_scene(out_dir / "scene" / "scene.xml", state_mode="rest")
    after = current
    ledger = {
        "tool": "tools/phase8/repair_v2.py",
        "source_run": str(run_dir),
        "out_dir": str(out_dir),
        "driver": "p2s.metrics.ppen_paper.evaluate_scene (manifold3d d>0.005, all link pairs, no exemption)",
        "trust_interval": trust,
        "max_iterations": int(max_iterations),
        "wall_seconds": round(time.monotonic() - started, 2),
        "before": {
            "ppen_percent": before.get("ppen_percent"),
            "object_pair_percent": before.get("object_pair_percent"),
            "penetrating_objects": before.get("penetrating_objects_rest"),
            "rest": before.get("rest"),
        },
        "after": {
            "ppen_percent": after.get("ppen_percent"),
            "object_pair_percent": after.get("object_pair_percent"),
            "penetrating_objects": after.get("penetrating_objects_rest"),
            "rest": after.get("rest"),
        },
        "moves": moves,
        "unresolved": unresolved,
        "model_calls": 0,
    }
    _write_json(out_dir / "repair_v2_ledger.json", ledger)
    return ledger


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--max-iterations", type=int, default=DEFAULT_MAX_ITER)
    parser.add_argument("--margin-m", type=float, default=DEFAULT_MARGIN_M)
    args = parser.parse_args(argv)
    ledger = repair_run(Path(args.run_dir), Path(args.out_dir),
                        max_iterations=args.max_iterations,
                        margin_m=args.margin_m)
    print(json.dumps({
        "out_dir": ledger["out_dir"],
        "before": {k: ledger["before"][k] for k in (
            "ppen_percent", "object_pair_percent", "penetrating_objects")},
        "after": {k: ledger["after"][k] for k in (
            "ppen_percent", "object_pair_percent", "penetrating_objects")},
        "moves": len(ledger["moves"]),
        "unresolved": len(ledger["unresolved"]),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
