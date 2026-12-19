#!/usr/bin/env python3
"""Phase 7 P7: report-only full-Adam reference for det-sensitive objects.

Runs the same stored program / evidence / camera setup as
``tools/phase7/det_basin_probe.py`` with the analytic (full-Adam) optimizer
profile (``configs/optimizer.yaml`` plus ``determinism.mode=analytic`` and
``ignore_deadline=true``, matching the Phase 5 ``optimizer.analytic_fixed``
reference).  This is diagnostic/report-only evidence for candidate (4) and
never enters the D1 comparison (``ok`` definition, 1e-4 tolerance and object
set unchanged).

    tools/run.sh python tools/phase7/det_full_adam_ref.py \
        --out /mnt/E/pixel2sim/runs_p7/p7/det_basin_full_adam
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
TESTSET = DATA_ROOT / "testset_p3"
STORED_OBJECT_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"
DEFAULT_OBJECTS = ["ind_portable_tire_inflator-5359af4b95--00003"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _analytic_config(path: Path) -> Path:
    data = yaml.safe_load((ROOT / "configs" / "optimizer.yaml").read_text(
        encoding="utf-8")) or {}
    data["determinism"] = {"mode": "analytic", "ignore_deadline": True}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--objects", default=",".join(DEFAULT_OBJECTS))
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--max-seconds", type=float, default=30.0)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    from p2s.optimizer.fit import fit_program

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    config_path = _analytic_config(out_root / "configs" / "full_adam.yaml")
    objects = [item.strip() for item in args.objects.split(",") if item.strip()]
    summaries = []
    for object_id in objects:
        program = STORED_OBJECT_RUN / "objects" / object_id / "program.py"
        evidence = TESTSET / object_id / "evidence"
        cameras = TESTSET / object_id / "cameras.json"
        if not program.exists() or not evidence.is_dir():
            summaries.append({"object_id": object_id,
                              "error": "stored program or evidence missing"})
            continue
        rows = []
        for attempt in range(max(1, int(args.attempts))):
            started = time.monotonic()
            fit = fit_program(
                program, evidence, out_root / f"{object_id}_attempt{attempt}.json",
                max_seconds=args.max_seconds, seed=args.seed,
                config_path=config_path,
                cameras_path=(str(cameras) if cameras.exists() else None))
            rows.append({
                "attempt": attempt,
                "framed_iou": fit.get("framed_iou"),
                "candidate_framed_iou": fit.get("candidate_framed_iou"),
                "admitted": fit.get("admitted"),
                "kept_initial": fit.get("kept_initial"),
                "rejection_reasons": fit.get("rejection_reasons") or [],
                "parameters": fit.get("parameters") or {},
                "pose": fit.get("pose") or {},
                "determinism": fit.get("determinism") or {},
                "duration_s": fit.get("duration_s"),
                "wall_s": round(time.monotonic() - started, 2),
            })
            print(f"[full_adam] {object_id} attempt{attempt}: "
                  f"framed={rows[-1]['framed_iou']} admitted={rows[-1]['admitted']} "
                  f"wall={rows[-1]['wall_s']}s", flush=True)
            _write_json(out_root / "summary.json", {
                "schema_version": 1,
                "objects": summaries + [{
                    "object_id": object_id,
                    "config": str(config_path),
                    "attempts": rows,
                    "note": "report-only full-Adam reference; not part of D1 comparison",
                }],
            })
        summaries.append({"object_id": object_id, "attempts": rows})
    return 0


if __name__ == "__main__":
    sys.exit(main())
