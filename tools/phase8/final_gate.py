#!/usr/bin/env python3
"""Phase 8 P7: paired F6/F7 final gate evaluation (baseline P3 full vs final).

Aggregates protocold per-scene metrics from ``evaluation/arms_summary.json``
in the baseline root (P3 full arm) and final root (P7 final runs), applies the
fixed aggregation policies and evaluates the F6/F7 hard and soft gates:

F6 (final full arm vs base full arm, paired):
  1. paper P-Pen (E.6 scene-level pair-count, all 9 scenes worst-fill 100%)
     median <= 10% AND median relative reduction >= 50%;
  2. manifold3d penetrating objects over rest ∪ state sets (state_mode=all
     evaluation) <= 1 per scene for >= 8/9 scenes;
  3. OCD all-9 mean (failed scene filled with GT scene diagonal) relative
     reduction >= 30%.
F7:
  Scene DINOv3 (valid-scene equal weight) >= 0.65 AND absolute gain >= 0.10;
  Closed primary (delivered area-weighted, valid-scene equal weight) >= 95%.
Soft: DINOv3 >= 0.76; P-Pen median <= 1%; OCD <= 20 cm; v1-delta >= 44.74 pp.

    python3 tools/phase8/final_gate.py \
        --baseline-root /mnt/E/pixel2sim/runs_p8/p3 \
        --final-root /mnt/E/pixel2sim/runs_p8/p7/final
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in str(Path(__file__).resolve()):
    pass
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.paper_compare import SCENES, _gt_scene_diagonal_cm, collect_scene

V1_DELTA_TARGET_PP = 44.74


def _arm_row(scene_data: dict[str, Any], arm: str) -> dict[str, Any]:
    return (scene_data.get("arms") or {}).get(arm) or {}


def _failed(value: Any, fill: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fill
    return number if number == number else fill


def _valid_mean(values: list[Any]) -> float | None:
    good = [float(v) for v in values if v is not None]
    return statistics.mean(good) if good else None


def evaluate_gates(baseline_root: Path, final_root: Path,
                   gt_root: Path) -> dict[str, Any]:
    base_scenes = [collect_scene(scene, baseline_root, gt_root)
                   for scene in SCENES]
    final_scenes = [collect_scene(scene, final_root, gt_root)
                    for scene in SCENES]
    ppen_base, ppen_final, ocd_base, ocd_final = [], [], [], []
    dino_base, dino_final, closed_base, closed_final = [], [], [], []
    penetrating_counts: list[int] = []
    v1_base, v1_final = [], []
    per_scene: dict[str, Any] = {}
    for scene in SCENES:
        bs = next((s for s in base_scenes if s["scene_id"] == scene), None) or {}
        fs = next((s for s in final_scenes if s["scene_id"] == scene), None) or {}
        b = _arm_row(bs, "full")
        f = _arm_row(fs, "full")
        diag = _gt_scene_diagonal_cm(gt_root / scene / "gt_objects.json")
        ppen_base.append(_failed(b.get("ppen_paper_percent"), 100.0))
        ppen_final.append(_failed(f.get("ppen_paper_percent"), 100.0))
        ocd_base.append(_failed(b.get("ocd_cm"), diag))
        ocd_final.append(_failed(f.get("ocd_cm"), diag))
        if f.get("scene_dinov3") is not None:
            dino_final.append(float(f["scene_dinov3"]))
        if b.get("scene_dinov3") is not None:
            dino_base.append(float(b["scene_dinov3"]))
        if f.get("closed_primary") is not None:
            closed_final.append(float(f["closed_primary"]))
        if b.get("closed_primary") is not None:
            closed_base.append(float(b["closed_primary"]))
        objs = f.get("penetrating_objects_any")
        counts = len(objs) if isinstance(objs, list) else None
        penetrating_counts.append(int(counts) if counts is not None else 999)
        v1_base.append(_failed(b.get("ppen_v1_percent"), 100.0))
        v1_final.append(_failed(f.get("ppen_v1_percent"), 100.0))
        per_scene[scene] = {
            "baseline_full": b, "final_full": f,
            "gt_diagonal_cm": diag,
            "ppen_base": ppen_base[-1], "ppen_final": ppen_final[-1],
            "ocd_base_cm": ocd_base[-1], "ocd_final_cm": ocd_final[-1],
            "penetrating_objects_final": counts,
        }
    ppen_base_median = statistics.median(ppen_base)
    ppen_final_median = statistics.median(ppen_final)
    ppen_reduction = ((ppen_base_median - ppen_final_median) / ppen_base_median
                      if ppen_base_median > 0 else None)
    ocd_base_mean = statistics.mean(ocd_base)
    ocd_final_mean = statistics.mean(ocd_final)
    ocd_reduction = ((ocd_base_mean - ocd_final_mean) / ocd_base_mean
                     if ocd_base_mean > 0 else None)
    scenes_le1 = sum(1 for count in penetrating_counts if count <= 1)
    dino_base_mean = _valid_mean(dino_base)
    dino_final_mean = _valid_mean(dino_final)
    dino_gain = ((dino_final_mean - dino_base_mean)
                 if dino_base_mean is not None and dino_final_mean is not None
                 else None)
    closed_base_mean = _valid_mean(closed_base)
    closed_final_mean = _valid_mean(closed_final)
    v1_delta_base = statistics.mean(v1_base)
    v1_delta_final = statistics.mean(v1_final)
    v1_delta = v1_delta_base - v1_delta_final

    f6_pass = bool(
        ppen_final_median <= 10.0
        and ppen_reduction is not None and ppen_reduction >= 0.50
        and scenes_le1 >= 8
        and ocd_reduction is not None and ocd_reduction >= 0.30)
    f7_pass = bool(
        dino_final_mean is not None and dino_final_mean >= 0.65
        and dino_gain is not None and dino_gain >= 0.10
        and closed_final_mean is not None and closed_final_mean >= 95.0)
    return {
        "baseline_root": str(baseline_root),
        "final_root": str(final_root),
        "F6": {
            "passed": f6_pass,
            "ppen_base_median": ppen_base_median,
            "ppen_final_median": ppen_final_median,
            "ppen_relative_reduction": ppen_reduction,
            "ppen_thresholds": {"median_max_percent": 10.0,
                                "relative_reduction_min": 0.50},
            "scenes_with_le_1_penetrating_object": scenes_le1,
            "penetrating_object_counts": penetrating_counts,
            "penetrating_objects_threshold": {"min_scenes": 8, "max_objects": 1},
            "ocd_base_mean_cm": ocd_base_mean,
            "ocd_final_mean_cm": ocd_final_mean,
            "ocd_relative_reduction": ocd_reduction,
            "ocd_threshold": {"mean_relative_reduction_min": 0.30},
            "soft": {
                "ppen_median_le_1": ppen_final_median <= 1.0,
                "ocd_mean_le_20cm": ocd_final_mean <= 20.0,
                "v1_delta_pp": v1_delta,
                "v1_delta_target_pp": V1_DELTA_TARGET_PP,
                "v1_delta_meets_target": v1_delta >= V1_DELTA_TARGET_PP,
            },
        },
        "F7": {
            "passed": f7_pass,
            "dinov3_base_mean": dino_base_mean,
            "dinov3_final_mean": dino_final_mean,
            "dinov3_absolute_gain": dino_gain,
            "dinov3_thresholds": {"min": 0.65, "absolute_gain_min": 0.10},
            "dinov3_soft_target_0.76": bool(
                dino_final_mean is not None and dino_final_mean >= 0.76),
            "closed_base_mean": closed_base_mean,
            "closed_final_mean": closed_final_mean,
            "closed_threshold": {"min_percent": 95.0},
        },
        "per_scene": per_scene,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--final-root", default="/mnt/E/pixel2sim/runs_p8/p7/final")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p8/p7/final_gate.json")
    args = parser.parse_args(argv)
    result = evaluate_gates(Path(args.baseline_root), Path(args.final_root),
                            Path(args.gt_root))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({"F6": {k: v for k, v in result["F6"].items() if k != "per_scene"},
                      "F7": result["F7"]}, indent=2, ensure_ascii=False,
                     default=float))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
