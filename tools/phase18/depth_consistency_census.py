#!/usr/bin/env python3
"""Phase 18 CP0b diagnostic B: 9-scene cross-view depth consistency census.

Zero model calls, evaluation-side read-only.  For each synthetic scene computes
the cross-view depth consistency metric (median |z_cam - depth| of other-view
masked depth points projecting into a view's object masks), before and after
the <=2% per-view scale alignment, plus the number of eligible GT instances.
Estimates the feasible subset (scenes with consistency <= 8 cm).

    tools/run.sh python tools/phase18/depth_consistency_census.py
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
DEFAULT_OUT = RUNS_P18 / "p0" / "depth_consistency_census.json"
FEASIBLE_THRESHOLD_M = 0.08


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from p2s.perception import instance_fusion as fusion
    from tools.phase18.prototype_gate import _gt_visibility

    scenes_out: dict[str, Any] = {}
    for scene in SCENES:
        print(f"[census] {scene}: start", flush=True)
        scene_dir = OFF_ARM / scene
        plan = json.loads((scene_dir / "scene" / "plan.json").read_text())
        oids = [str(e["object_id"]) for e in plan.get("objects") or []]
        scene_masks = {}
        depths = None
        cameras = None
        for oid in oids:
            ev = fusion.load_object_evidence(scene_dir / "objects" / oid)
            scene_masks[oid] = ev["masks"]
            if depths is None:
                depths = ev["depths"]
                cameras = ev["cameras"]
        # residual before scale alignment (rounds=0 -> no camera change)
        before = fusion.camera_micro_correction(scene_masks, depths, cameras,
                                                rounds=0)
        scale_res = fusion.align_depth_scales(scene_masks, depths, cameras)
        after = fusion.camera_micro_correction(scene_masks, scale_res["depths"],
                                               cameras, rounds=0)
        gt_vis = _gt_visibility(scene)
        eligible = sum(1 for v in gt_vis.values() if v["eligible"])
        r_before = before["report"].get("residual_before_median_m")
        r_after = after["report"].get("residual_before_median_m")
        scales = scale_res["scales"]
        scenes_out[scene] = {
            "n_plan_objects": len(oids),
            "eligible_gt_instances": int(eligible),
            "cross_view_depth_median_before_m": r_before,
            "cross_view_depth_median_after_scale_m": r_after,
            "cross_view_depth_median_before_cm": (None if r_before is None
                                                  else r_before * 100.0),
            "cross_view_depth_median_after_scale_cm": (
                None if r_after is None else r_after * 100.0),
            "scale_factors": {k: float(v) for k, v in scales.items()},
            "scale_adjustment_extent": {
                "min": min(scales.values()) if scales else None,
                "max": max(scales.values()) if scales else None},
            "feasible_le_8cm_after_scale": bool(
                r_after is not None and r_after <= FEASIBLE_THRESHOLD_M),
        }
        print(f"[census] {scene}: before={r_before} after={r_after} "
              f"eligible={eligible}", flush=True)
    feasible = [s for s, v in scenes_out.items()
                if v["feasible_le_8cm_after_scale"]]
    payload = {
        "stage": "phase18_cp0b_depth_consistency_census",
        "generated_at": _now(),
        "diagnostic_note": (
            "Runtime-only cross-view depth consistency (no GT used); "
            "evaluation-side read-only census."),
        "metric": ("median |z_cam - depth| of other-view masked depth points "
                   "projecting into a view's object masks, per view then "
                   "median across views (same objective as camera micro-"
                   "correction)"),
        "feasible_threshold_m": FEASIBLE_THRESHOLD_M,
        "scenes": scenes_out,
        "summary": {
            "scenes_total": len(SCENES),
            "feasible_scenes_count": len(feasible),
            "feasible_scenes": feasible,
            "infeasible_scenes": [s for s in SCENES if s not in feasible],
            "decision_rule": (
                "feasible >= 5 scenes -> layered full run (feasible layer "
                "gated, infeasible layer fallback original measurement); "
                "feasible < 5 -> branch S3"),
        },
    }
    _write(Path(args.out), payload)
    print(json.dumps(payload["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
