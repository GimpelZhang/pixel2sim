#!/usr/bin/env python3
"""Phase 9 P1: F1 measurement-loop evaluation (fallback rate + paper metrics).

Reads the P1 9-scene runs (``runs_p9/p1/<scene>``), computes:
  * depth-region fallback fraction over planned objects (missing facts count
    as fallback) with per-scene and method breakdown;
  * recheck accounting (objects rechecked, prior coverage, degraded paths);
  * paper metric stack per scene via the Phase 8 eval stack (placement
    Obj@25% / Pair@10cm / OCD, Closed, P-Pen paper/v1, Scene DINOv3, interaction);
  * F1 aggregate (9-scene equal weight; failed scene placement=0, OCD filled
    with GT diagonal) and two-state judgment against configs/gate_p9.yaml.

    tools/run.sh python tools/phase9/measure_loop_eval.py \
        --run-root /mnt/E/pixel2sim/runs_p9/p1
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FALLBACK_METHODS = ("depth_region_cluster", "depth_region_fallback",
                    "hybrid_depth_percentile", "batch_depth_region_prior")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _is_fallback(facts: dict[str, Any] | None) -> bool:
    """Depth-region fallback (the F1① quantity): method-based only.

    A rechecked object whose measurement is ``remeasure_masked_union`` but
    whose constraint is untrusted is NOT a depth-region fallback; it is tracked
    separately as low/untrusted confidence.
    """
    if not facts:
        return True
    method = str(((facts.get("source") or {}).get("method")) or "")
    return method in FALLBACK_METHODS or "depth_region" in method


def _is_low_confidence(facts: dict[str, Any] | None) -> bool:
    if not facts:
        return True
    conf = facts.get("confidence") or {}
    return str(conf.get("kind") or "") in ("low", "untrusted")


def scene_measurement_quality(run_dir: Path, plan_dir: Path) -> dict[str, Any]:
    plan_path = plan_dir / "scene" / "plan.json"
    plan = _json(plan_path) if plan_path.exists() else {}
    planned = [str(e.get("object_id")) for e in plan.get("objects") or []]
    objects = run_dir / "objects"
    fallback = []
    low_conf = []
    missing = []
    methods: dict[str, int] = {}
    rechecked = []
    prior_matched = 0
    prior_unmatched = 0
    degraded: dict[str, int] = {}
    for oid in planned:
        fp = objects / oid / "facts.json"
        if not fp.exists():
            missing.append(oid)
            methods["missing"] = methods.get("missing", 0) + 1
            continue
        facts = _json(fp)
        method = str(((facts.get("source") or {}).get("method")) or "unknown")
        methods[method] = methods.get(method, 0) + 1
        if _is_fallback(facts):
            fallback.append(oid)
        if _is_low_confidence(facts):
            low_conf.append(oid)
        conf = facts.get("confidence") or {}
        if conf.get("rechecked"):
            rechecked.append(oid)
            if conf.get("prior_matched"):
                prior_matched += 1
            else:
                prior_unmatched += 1
                path = str(conf.get("degraded_path") or "unmatched")
                degraded[path] = degraded.get(path, 0) + 1
            if conf.get("degraded_path"):
                path = str(conf["degraded_path"])
                degraded[path] = degraded.get(path, 0) + 1
    n_planned = len(planned)
    fallback_count = len(set(fallback) | set(missing))
    return {
        "scene_id": run_dir.name,
        "n_planned": n_planned,
        "n_delivered_objects": len(list(objects.glob("*/facts.json"))) if objects.is_dir() else 0,
        "n_fallback": fallback_count,
        "fallback_objects": sorted(set(fallback) | set(missing)),
        "fallback_fraction": (fallback_count / n_planned) if n_planned else None,
        "n_low_confidence": len(set(low_conf) | set(missing)),
        "low_confidence_objects": sorted(set(low_conf) | set(missing)),
        "low_confidence_fraction": ((len(set(low_conf) | set(missing)) / n_planned)
                                    if n_planned else None),
        "methods": methods,
        "rechecked_objects": sorted(rechecked),
        "recheck_count": len(rechecked),
        "recheck_prior_matched": prior_matched,
        "recheck_prior_unmatched": prior_unmatched,
        "recheck_degraded_paths": degraded,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--gate-config", default=str(ROOT / "configs" / "gate_p9.yaml"))
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--skip-eval", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    from tools.phase8.gap_closure_eval import evaluate_run
    from tools.phase8.paper_compare import SCENES, _gt_scene_diagonal_cm

    cfg = yaml.safe_load(Path(args.gate_config).read_text(encoding="utf-8"))
    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    run_root = Path(args.run_root)
    p2_root = Path(args.p2_root)
    scene_root = Path(args.scene_root)
    rows = []
    for scene in scenes:
        run_dir = run_root / scene
        quality = scene_measurement_quality(run_dir, p2_root / scene)
        metrics = None
        if not args.skip_eval and (run_dir / "scene" / "scene.xml").exists():
            started = time.monotonic()
            try:
                result = evaluate_run(
                    run_dir, scene_id=scene,
                    scene_dir=scene_root / scene,
                    p2_dir=p2_root / scene,
                    gt_dir=scene_root / "_gt" / scene,
                    arm="full", state_mode="rest",
                    out=run_dir / "evaluation" / "metrics_full.json")
                metrics = {
                    "obj_at_25": (result.get("placement") or {}).get("obj_at_25"),
                    "pair_at_10cm": (result.get("placement") or {}).get("pair_at_10cm"),
                    "ocd_cm": (result.get("placement") or {}).get("ocd_cm"),
                    "closed_primary": (result.get("closed") or {}).get("primary_percent"),
                    "closed_coverage": ((result.get("closed") or {}).get(
                        "coverage_penalty") or {}).get("closed_percent"),
                    "ppen_paper_percent": (result.get("ppen_paper") or {}).get("ppen_percent"),
                    "ppen_v1_percent": (result.get("ppen_v1") or {}).get("ppen_v1_percent"),
                    "scene_dinov3": (result.get("scene_dinov3") or {}).get("value"),
                    "interaction_ok": (result.get("interaction") or {}).get("ok"),
                    "errors": result.get("errors"),
                    "wall_seconds": round(time.monotonic() - started, 2),
                }
            except Exception as exc:
                metrics = {"errors": [f"{type(exc).__name__}: {exc}"]}
            print(f"[p1-eval] {scene}: fallback={quality['fallback_fraction']} "
                  f"obj={metrics.get('obj_at_25')} pair={metrics.get('pair_at_10cm')} "
                  f"ocd={metrics.get('ocd_cm')} rechecked={quality['recheck_count']} "
                  f"errors={metrics.get('errors')}", flush=True)
        else:
            print(f"[p1-eval] {scene}: fallback={quality['fallback_fraction']} "
                  f"(metrics skipped)", flush=True)
        rows.append({"scene_id": scene, "quality": quality, "metrics": metrics})
    # Aggregate (9-scene equal weight).
    n = len(rows)
    fallback_total = sum(r["quality"]["n_planned"] for r in rows)
    fallback_count = sum(r["quality"]["n_fallback"] for r in rows)
    fallback_fraction = (fallback_count / fallback_total) if fallback_total else None
    lowconf_count = sum(r["quality"]["n_low_confidence"] for r in rows)
    lowconf_fraction = (lowconf_count / fallback_total) if fallback_total else None
    scene_fallback = [r["quality"]["fallback_fraction"] for r in rows
                      if r["quality"]["fallback_fraction"] is not None]
    obj_vals, pair_vals, ocd_vals = [], [], []
    eval_complete = True
    for row in rows:
        m = row["metrics"]
        scene = row["scene_id"]
        diag = _gt_scene_diagonal_cm(scene_root / "_gt" / scene / "gt_objects.json")
        if m is None:
            eval_complete = False
            obj_vals.append(0.0)
            pair_vals.append(0.0)
            ocd_vals.append(diag)
            continue
        obj_vals.append(float(m["obj_at_25"]) if m.get("obj_at_25") is not None else 0.0)
        pair_vals.append(float(m["pair_at_10cm"]) if m.get("pair_at_10cm") is not None else 0.0)
        ocd_vals.append(float(m["ocd_cm"]) if m.get("ocd_cm") is not None else diag)
    obj_mean = statistics.mean(obj_vals) if obj_vals else None
    pair_mean = statistics.mean(pair_vals) if pair_vals else None
    ocd_mean = statistics.mean(ocd_vals) if ocd_vals else None
    injection_path = run_root / "measure_loop_injection.json"
    injection = None
    if injection_path.exists():
        injection = _json(injection_path)
    injection_ok = bool(injection and injection.get("ok"))
    g1 = cfg["F1"]["gates"]
    hard_pass = bool(
        eval_complete and injection_ok
        and fallback_fraction is not None and fallback_fraction <= g1["fallback_fraction"]["hard_max"]
        and obj_mean is not None and obj_mean >= g1["obj_at_25"]["hard_min"]
        and pair_mean is not None and pair_mean >= g1["pair_at_10cm"]["hard_min"]
        and ocd_mean is not None and ocd_mean <= g1["ocd_cm"]["hard_max"])
    summary = {
        "stage": "phase9_p1",
        "run_root": str(run_root),
        "scenes": rows,
        "fallback_fraction": fallback_fraction,
        "fallback_fraction_object_weighted": fallback_fraction,
        "fallback_fraction_scene_mean": (statistics.mean(scene_fallback)
                                         if scene_fallback else None),
        "fallback_objects_total": fallback_count,
        "low_confidence_objects_total": lowconf_count,
        "low_confidence_fraction": lowconf_fraction,
        "planned_objects_total": fallback_total,
        "obj_at_25": obj_mean,
        "pair_at_10cm": pair_mean,
        "ocd_cm": ocd_mean,
        "evaluation_complete": eval_complete,
        "injection_ok": injection_ok,
        "F1_hard_pass": hard_pass,
        "F1_gates": g1,
    }
    out = Path(args.out) if args.out else run_root / "measure_loop_summary.json"
    _write(out, summary)
    print(f"[p1-eval] fallback={fallback_fraction} obj={obj_mean} "
          f"pair={pair_mean} ocd={ocd_mean} F1_hard_pass={hard_pass} -> {out}",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
