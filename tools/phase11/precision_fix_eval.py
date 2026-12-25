#!/usr/bin/env python3
"""Phase 11 P1: assemble F1 summary for the precision-refinement run.

Reads the evaluated placement summary + post-refinement residual decomposition
of ``runs_p11/p1`` and the frozen baseline ``runs_p10/p1``; writes
``runs_p11/p1/precision_fix_summary.json`` with:

* F1 metrics (Obj@25% / Pair@10cm / OCD), fixed-denominator coverage;
* residual before/after (matched measurement/assembly mean errors + share);
* independent attribution (ablation summaries recorded by separate runs).

    python3 tools/phase11/precision_fix_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _plan_share(payload: dict[str, Any]) -> float | None:
    """Plan v1 final F1(4) formula: per-object |meas|/(|meas|+|asm|),
    averaged within each scene over matched objects, then equal-weight mean
    across the 9 scenes."""
    scene_means: list[float] = []
    for scene in payload.get("scenes") or []:
        vals = []
        for obj in scene.get("objects") or []:
            if not obj.get("matched"):
                continue
            m = float(obj.get("error_measurement_m") or 0.0)
            a = float(obj.get("error_assembly_m") or 0.0)
            if m + a > 0:
                vals.append(m / (m + a))
        if vals:
            scene_means.append(sum(vals) / len(vals))
    if not scene_means:
        return None
    return float(sum(scene_means) / len(scene_means))


def _residual_summary(path: Path) -> dict[str, Any]:
    payload = _read(path)
    agg = payload.get("aggregate") or {}
    return {
        "path": str(path),
        "matched_objects": agg.get("matched_objects_total"),
        "mean_center_error_m": agg.get("mean_center_error_m"),
        "error_shares": agg.get("error_shares_by_mean_norm"),
        "measurement_residual_share_plan_formula": _plan_share(payload),
        "obj_at_25": (agg.get("delivered") or {}).get("obj_at_25"),
        "pair_at_10cm": (agg.get("delivered") or {}).get("pair_at_10cm"),
        "ocd_cm": (agg.get("delivered") or {}).get("ocd_cm"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p11/p1")
    parser.add_argument("--baseline-root", default="/mnt/E/pixel2sim/runs_p10/p1")
    parser.add_argument("--ablations", default="p1_v4,p1_var_median,p1_var2,p1_v6,p1_v8,p1_v9")
    args = parser.parse_args(argv)
    run_root = Path(args.run_root)
    base_root = Path(args.baseline_root)
    summary = _read(run_root / "placement_summary.json")
    before = _residual_summary(base_root / "placement_residual_post.json")
    after = _residual_summary(run_root / "placement_residual_post.json")
    ablations = {}
    for name in [a.strip() for a in args.ablations.split(",") if a.strip()]:
        path = Path("/mnt/E/pixel2sim/runs_p11") / name / "placement_summary.json"
        if path.exists():
            d = _read(path)
            refin = _read(Path("/mnt/E/pixel2sim/runs_p11") / name / "precision_refine_summary.json")
            ablations[name] = {
                "obj_at_25": d.get("obj_at_25"),
                "pair_at_10cm": d.get("pair_at_10cm"),
                "ocd_cm": d.get("ocd_cm"),
                "flags": (refin or {}).get("flags"),
            }
    legacy_share = (after.get("error_shares") or {}).get("measurement")
    share = after.get("measurement_residual_share_plan_formula")
    payload = {
        "stage": "phase11_p1_precision_fix_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama"},
        "obj_at_25": summary.get("obj_at_25"),
        "pair_at_10cm": summary.get("pair_at_10cm"),
        "ocd_cm": summary.get("ocd_cm"),
        "closed_coverage_fixed_denominator_percent": summary.get(
            "closed_coverage_fixed_denominator_percent"),
        "matched_objects_total": summary.get("matched_objects_total"),
        "measurement_residual_share": share,
        "measurement_residual_share_formula": (
            "per-object |meas|/(|meas|+|asm|) over matched GT objects, "
            "scene mean, 9-scene equal-weight mean (plan v1 final F1(4))"),
        "measurement_residual_share_legacy_mean_norm": legacy_share,
        "measurement_residual_share_baseline_plan_formula": before.get(
            "measurement_residual_share_plan_formula"),
        "residual_before_after": {
            "before": before,
            "after": after,
            "measurement_share_before_plan_formula": before.get(
                "measurement_residual_share_plan_formula"),
            "measurement_share_after_plan_formula": share,
            "measurement_share_before_legacy_mean_norm": (
                before.get("error_shares") or {}).get("measurement"),
            "measurement_share_after_legacy_mean_norm": legacy_share,
        },
        "independent_attribution": {
            "recorded": True,
            "note": ("Ablations run as separate runner invocations with distinct "
                     "flags; full precision refit (all evidence views, union/"
                     "median) vs conservative dense-view adoption vs no depth "
                     "filter; see docs/phase11/measure_precision_fix.md."),
            "ablations": ablations,
        },
        "flags": _read(run_root / "precision_refine_summary.json").get("flags"),
        "model_calls": 0,
    }
    out = run_root / "precision_fix_summary.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({k: payload[k] for k in (
        "obj_at_25", "pair_at_10cm", "ocd_cm",
        "measurement_residual_share")}, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
