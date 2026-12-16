#!/usr/bin/env python3
"""Phase 6 P6: sand_art determinism regression root-cause probe.

Fits ``fur_pivot_mounted_sand_art-8aaa2272cb--00003`` under several det
variants (finite-difference eps, adaptive FD, larger CEM pool) and compares
Framed IoU / admission / parameters against the full-Adam reference.

    tools/run.sh python tools/phase6/det_sand_art_probe.py \
        --out /mnt/E/pixel2sim/runs_p6/p6/sand_probe
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
OBJECT_ID = "fur_pivot_mounted_sand_art-8aaa2272cb--00003"
BENCHMARK_ROOT = DATA_ROOT / "benchmark_p2"
DET_CONFIG = ROOT / "configs" / "optimizer.det.yaml"
ANALYTIC_CONFIG = ROOT / "configs" / "optimizer.analytic_fixed.yaml"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _variants() -> dict[str, dict[str, Any]]:
    base = yaml.safe_load(DET_CONFIG.read_text(encoding="utf-8"))
    variants: dict[str, dict[str, Any]] = {"det_base": copy.deepcopy(base)}
    for eps in (3e-3, 1e-2, 3e-2):
        cfg = copy.deepcopy(base)
        cfg["determinism"]["fd_eps"] = eps
        variants[f"eps_{eps:g}"] = cfg
    for flat, max_eps in ((1e-4, 4e-2), (1e-4, 8e-2), (1e-3, 8e-2)):
        cfg = copy.deepcopy(base)
        cfg["determinism"].update({"fd_adaptive": True,
                                   "fd_flat_threshold": flat,
                                   "fd_max_eps": max_eps})
        variants[f"adaptive_{flat:g}_{max_eps:g}"] = cfg
    cfg = copy.deepcopy(base)
    cfg["initial_search"]["population"] = 128
    cfg["initial_search"]["keep"] = 24
    variants["cem128"] = cfg
    return variants


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p6" / "p6" / "sand_probe"))
    parser.add_argument("--only", default=None)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--perturb-seed", type=int, default=0)
    parser.add_argument("--max-seconds", type=float, default=30.0)
    args = parser.parse_args(argv)
    from p2s.eval_benchmark.p2.perturb import perturb
    from p2s.optimizer.fit import fit_program

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    directory = BENCHMARK_ROOT / OBJECT_ID
    program = directory / "program.py"
    perturbed = perturb(program, args.perturb_seed)
    rows = []
    for name, cfg in _variants().items():
        if args.only and args.only not in name:
            continue
        cfg_path = out_root / "configs" / f"{name}.yaml"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        started = time.monotonic()
        fit = fit_program(
            program, directory, out_root / f"{name}.json",
            max_seconds=args.max_seconds, seed=args.seed,
            config_path=cfg_path,
            quality_path=ROOT / "configs" / "quality.yaml",
            cameras_path=directory / "cameras.json",
            initial_values=perturbed["parameters"],
            initial_pose=perturbed["pose"])
        row = {
            "variant": name,
            "wall_s": round(time.monotonic() - started, 2),
            "framed_iou": fit.get("framed_iou"),
            "candidate_framed_iou": fit.get("candidate_framed_iou"),
            "admitted": fit.get("admitted"),
            "kept_initial": fit.get("kept_initial"),
            "rejection_reasons": fit.get("rejection_reasons"),
            "admission_mean_before": (fit.get("admission") or {}).get("mean_before"),
            "admission_mean_after": (fit.get("admission") or {}).get("mean_after"),
            "params": fit.get("parameters"),
            "determinism": fit.get("determinism"),
            "duration_s": fit.get("duration_s"),
        }
        rows.append(row)
        print(f"[sand_probe] {name}: framed={row['framed_iou']:.4f} "
              f"cand={row['candidate_framed_iou']:.4f} admitted={row['admitted']} "
              f"reasons={row['rejection_reasons']} wall={row['wall_s']}s",
              flush=True)
        _write_json(out_root / "summary.json", {"object_id": OBJECT_ID,
                                                 "rows": rows})
    # Full-Adam reference repeats (analytic_fixed ignores deadline).
    if not args.only:
        for attempt in range(2):
            started = time.monotonic()
            fit = fit_program(
                program, directory, out_root / f"full_adam_run{attempt}.json",
                max_seconds=args.max_seconds, seed=args.seed,
                config_path=ANALYTIC_CONFIG,
                quality_path=ROOT / "configs" / "quality.yaml",
                cameras_path=directory / "cameras.json",
                initial_values=perturbed["parameters"],
                initial_pose=perturbed["pose"])
            row = {"variant": f"full_adam_run{attempt}",
                   "wall_s": round(time.monotonic() - started, 2),
                   "framed_iou": fit.get("framed_iou"),
                   "candidate_framed_iou": fit.get("candidate_framed_iou"),
                   "admitted": fit.get("admitted"),
                   "kept_initial": fit.get("kept_initial"),
                   "rejection_reasons": fit.get("rejection_reasons"),
                   "admission_mean_after": (fit.get("admission") or {}).get("mean_after"),
                   "params": fit.get("parameters")}
            rows.append(row)
            print(f"[sand_probe] {row['variant']}: framed={row['framed_iou']:.4f} "
                  f"admitted={row['admitted']}", flush=True)
        _write_json(out_root / "summary.json", {"object_id": OBJECT_ID,
                                                 "rows": rows})
    return 0


if __name__ == "__main__":
    sys.exit(main())
