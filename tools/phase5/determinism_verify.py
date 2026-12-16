#!/usr/bin/env python3
"""Phase 5 P1/E2: deterministic repeatability verification (5 programs x 2).

Runs the five benchmark programs with the largest same-seed drift measured by
diagnose_determinism.py under ``configs/optimizer.det.yaml`` twice, with the
same seed and initial perturbation, and checks:

  * every parameter differs by at most 1e-4 of its search-interval width;
  * Framed IoU difference <= 1e-4;
  * admission and kept-initial decisions agree.

    tools/run.sh python tools/phase5/determinism_verify.py \
        --objects o1,o2,o3,o4,o5 \
        --out /mnt/E/pixel2sim/runs_p5/det_verify/verify.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
BENCHMARK_ROOT = DATA_ROOT / "benchmark_p2"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def compare_fits(a: dict[str, Any], b: dict[str, Any], param_tol: float,
                 iou_tol: float) -> dict[str, Any]:
    ranges = a.get("search_ranges") or {}
    bounds = a.get("bounds") or {}
    worst_fraction = 0.0
    worst_name = None
    per_param = {}
    for name in sorted(set(a.get("parameters") or {}) |
                       set(b.get("parameters") or {})):
        if name not in a["parameters"] or name not in b["parameters"]:
            return {"ok": False, "error": f"missing parameter {name}"}
        interval = ranges.get(name) or bounds.get(name)
        width = float(interval[1]) - float(interval[0]) if interval else 0.0
        delta = abs(float(a["parameters"][name]) - float(b["parameters"][name]))
        fraction = delta / width if width > 1e-12 else delta
        per_param[name] = {"delta": delta, "fraction": fraction,
                           "width": width,
                           "ok": fraction <= param_tol}
        if fraction > worst_fraction:
            worst_fraction = fraction
            worst_name = name
    framed_a, framed_b = a.get("framed_iou"), b.get("framed_iou")
    framed_delta = abs(float(framed_a) - float(framed_b))
    framed_ok = framed_delta <= iou_tol
    admitted_same = a.get("admitted") == b.get("admitted")
    kept_same = a.get("kept_initial") == b.get("kept_initial")
    pose_a = a.get("pose") or {}
    pose_b = b.get("pose") or {}
    pose_delta = max(
        [abs(float(x) - float(y)) for x, y in
         zip((pose_a.get("rpy") or []) + (pose_a.get("xyz") or []),
             (pose_b.get("rpy") or []) + (pose_b.get("xyz") or []))] or [0.0])
    ok = (all(item["ok"] for item in per_param.values()) and framed_ok
          and admitted_same and kept_same)
    return {"ok": bool(ok),
            "max_param_fraction": worst_fraction,
            "worst_param": worst_name,
            "param_tolerance": param_tol,
            "parameters": per_param,
            "framed_iou": {"a": framed_a, "b": framed_b,
                           "delta": framed_delta, "tolerance": iou_tol,
                           "ok": framed_ok},
            "pose_max_abs_delta": pose_delta,
            "admitted": [a.get("admitted"), b.get("admitted")],
            "kept_initial": [a.get("kept_initial"), b.get("kept_initial")],
            "admitted_same": admitted_same,
            "kept_initial_same": kept_same}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--objects", required=True)
    parser.add_argument("--config", default=str(ROOT / "configs" / "optimizer.det.yaml"))
    parser.add_argument("--quality", default=str(ROOT / "configs" / "quality.yaml"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--perturb-seed", type=int, default=0)
    parser.add_argument("--max-seconds", type=float, default=30.0)
    parser.add_argument("--param-tol", type=float, default=1e-4)
    parser.add_argument("--iou-tol", type=float, default=1e-4)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "det_verify"))
    args = parser.parse_args(argv)
    from p2s.eval_benchmark.p2.perturb import perturb
    from p2s.optimizer.fit import fit_program

    out_root = Path(args.out).parent
    out_root.mkdir(parents=True, exist_ok=True)
    object_ids = [item.strip() for item in args.objects.split(",") if item.strip()]
    rows = []
    for object_id in object_ids:
        directory = BENCHMARK_ROOT / object_id
        program = directory / "program.py"
        if not program.exists():
            rows.append({"object_id": object_id, "ok": False,
                         "error": f"missing program: {program}"})
            continue
        perturbed = perturb(program, args.perturb_seed)
        fits = []
        started = time.monotonic()
        for attempt in range(2):
            out_json = out_root / f"{object_id}_run{attempt}.json"
            fit = fit_program(
                program, directory, out_json, max_seconds=args.max_seconds,
                seed=args.seed, config_path=args.config,
                quality_path=args.quality,
                cameras_path=directory / "cameras.json",
                initial_values=perturbed["parameters"],
                initial_pose=perturbed["pose"])
            fits.append(fit)
            print(f"[verify] {object_id} run{attempt}: "
                  f"framed={fit.get('framed_iou')} "
                  f"admitted={fit.get('admitted')} "
                  f"duration={fit.get('duration_s')}s", flush=True)
        comparison = compare_fits(fits[0], fits[1], args.param_tol, args.iou_tol)
        row = {"object_id": object_id, **comparison,
               "durations_s": [fits[0].get("duration_s"),
                               fits[1].get("duration_s")],
               "wall_s": round(time.monotonic() - started, 2),
               "determinism": fits[0].get("determinism")}
        rows.append(row)
        print(f"[verify] {object_id}: ok={row.get('ok')} "
              f"param={row.get('max_param_fraction')} "
              f"framed={row.get('framed_iou', {}).get('delta')}", flush=True)
        _write_json(out_root / "verify.json",
                    {"config": args.config, "seed": args.seed,
                     "perturb_seed": args.perturb_seed,
                     "param_tolerance": args.param_tol,
                     "iou_tolerance": args.iou_tol,
                     "rows": rows,
                     "ok": all(r.get("ok") for r in rows)})
    payload = {"config": args.config, "seed": args.seed,
               "perturb_seed": args.perturb_seed,
               "param_tolerance": args.param_tol,
               "iou_tolerance": args.iou_tol,
               "rows": rows, "ok": all(r.get("ok") for r in rows)}
    _write_json(Path(args.out), payload)
    print(json.dumps({"ok": payload["ok"], "objects": len(rows),
                      "failed": [r["object_id"] for r in rows if not r.get("ok")]},
                     indent=2))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
