#!/usr/bin/env python3
"""Phase 12 P1: assemble F1 prior/scale summary (with causal ablations).

Evaluates the refined run root (``runs_p12/p1``) and the ablation roots
(``runs_p12/p1_prior_only``, ``runs_p12/p1_scale_only``) with the frozen
instrument (semantic_v2 + Umeyama), compares with the Phase 11 terminal run
(``runs_p11/p1``) and writes ``runs_p12/p1/prior_scale_summary.json``:

* F1 metrics (Obj@25% / Pair@10cm / OCD) and plan-formula measurement share;
* residual before/after (matched measurement/assembly mean errors + share);
* causal ablation table (prior_only / scale_only / both) from separate runs;
* prior-purity source disclosure (from ``prior_calibration.json``).

    python3 tools/phase12/prior_scale_eval.py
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

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p12")
DEFAULT_BASELINE = Path("/mnt/E/pixel2sim/runs_p11/p1")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _plan_share(residual: dict[str, Any]) -> float | None:
    scene_means: list[float] = []
    for scene in residual.get("scenes") or []:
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


def _ensure_eval(run_root: Path, *, label: str) -> dict[str, Any]:
    import tools.phase10.placement_refine_eval as pre
    import tools.phase10.placement_residual as pr

    summary_path = run_root / "placement_summary.json"
    residual_path = run_root / "placement_residual_post.json"
    if not summary_path.exists():
        pre.main(["--run-root", str(run_root), "--out", str(summary_path),
                  "--label", label])
    if not residual_path.exists():
        pr.main(["--run-root", str(run_root), "--out", str(residual_path)])
    return {"summary": _read(summary_path), "residual": _read(residual_path)}


def _metrics(summary: dict[str, Any], residual: dict[str, Any]
             ) -> dict[str, Any]:
    agg = residual.get("aggregate") or {}
    return {
        "obj_at_25": summary.get("obj_at_25"),
        "pair_at_10cm": summary.get("pair_at_10cm"),
        "ocd_cm": summary.get("ocd_cm"),
        "matched_objects_total": summary.get("matched_objects_total"),
        "measurement_residual_share_plan_formula": _plan_share(residual),
        "measurement_residual_share_legacy_mean_norm": (
            (agg.get("error_shares_by_mean_norm") or {}).get("measurement")),
        "mean_center_error_m": agg.get("mean_center_error_m"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default=str(DEFAULT_RUNS))
    parser.add_argument("--baseline-root", default=str(DEFAULT_BASELINE))
    parser.add_argument("--max-views", type=int, default=None,
                        help="reserved; default evaluation uses the same instrument")
    args = parser.parse_args(argv)
    del args.max_views
    runs_root = Path(args.runs_root)
    run_root = runs_root / "p1"
    baseline = Path(args.baseline_root)
    after = _ensure_eval(run_root, label="p12_p1_prior_scale")
    before = _ensure_eval(baseline, label="p11_p1_baseline")
    before_m = _metrics(before["summary"], before["residual"])
    after_m = _metrics(after["summary"], after["residual"])

    ablations: dict[str, Any] = {}
    for arm, folder in (("prior_only", "p1_prior_only"),
                        ("scale_only", "p1_scale_only")):
        arm_root = runs_root / folder
        if not (arm_root / "scene").exists() and not (
                arm_root / "robocasa_layout02_style01").exists():
            continue
        res = _ensure_eval(arm_root, label=f"p12_p1_{arm}")
        refin = _read(arm_root / "prior_scale_refine_summary.json")
        ablations[arm] = {
            **_metrics(res["summary"], res["residual"]),
            "mode": refin.get("mode"),
            "scenes": refin.get("scenes"),
        }
    ablations["both"] = {
        **after_m,
        "mode": "both",
        "note": "main run (both arms)",
    }
    calibration = _read(run_root / "prior_calibration.json")
    report = calibration.get("report") or {}
    refine = _read(run_root / "prior_scale_refine_summary.json")
    payload = {
        "stage": "phase12_p1_prior_scale_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama"},
        "obj_at_25": after_m["obj_at_25"],
        "pair_at_10cm": after_m["pair_at_10cm"],
        "ocd_cm": after_m["ocd_cm"],
        "matched_objects_total": after_m["matched_objects_total"],
        "measurement_residual_share": after_m[
            "measurement_residual_share_plan_formula"],
        "measurement_residual_share_formula": (
            "per-object |meas|/(|meas|+|asm|) over matched GT objects, "
            "scene mean, 9-scene equal-weight mean (Phase 12 protocol)"),
        "measurement_residual_share_legacy_mean_norm": after_m[
            "measurement_residual_share_legacy_mean_norm"],
        "residual_before_after": {
            "before": before_m,
            "after": after_m,
            "measurement_share_before_plan_formula": before_m[
                "measurement_residual_share_plan_formula"],
            "measurement_share_after_plan_formula": after_m[
                "measurement_residual_share_plan_formula"],
        },
        "prior_purity_recorded": bool(report.get("purity_sources")),
        "prior_purity_sources": report.get("purity_sources") or [],
        "prior_calibration": report,
        "causal_ablation": ablations,
        "mode": refine.get("mode"),
        "model_calls": 0,
    }
    out = run_root / "prior_scale_summary.json"
    _write(out, payload)
    print(f"WROTE {out}")
    print(json.dumps({
        "baseline": {k: before_m[k] for k in (
            "obj_at_25", "pair_at_10cm", "ocd_cm",
            "measurement_residual_share_plan_formula")},
        "after": {k: after_m[k] for k in (
            "obj_at_25", "pair_at_10cm", "ocd_cm",
            "measurement_residual_share_plan_formula")},
        "ablations": {k: {kk: v.get(kk) for kk in (
            "obj_at_25", "pair_at_10cm", "ocd_cm",
            "measurement_residual_share_plan_formula")}
            for k, v in ablations.items()},
    }, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
