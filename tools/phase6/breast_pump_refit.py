#!/usr/bin/env python3
"""Phase 6 P7: retry GT fit for med_electric_breast_pump--00004.

Tries the GT program with its unperturbed initial state and several
deterministic perturbations/initial poses; thresholds and admission config are
unchanged.  If an attempt is admitted, the best admitted fit is recorded; if
all remain rejected, the exception is preserved with full rejection reasons.

    tools/run.sh python tools/phase6/breast_pump_refit.py \
        --out /mnt/E/pixel2sim/runs_p6/p7/breast_pump_refit.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
OBJECT_ID = "med_electric_breast_pump-c4f869c539--00004"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p6" / "p7"
                                             / "breast_pump_refit.json"))
    parser.add_argument("--max-seconds", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    from p2s.eval_benchmark.p2.perturb import perturb
    from p2s.optimizer.fit import fit_program

    program = (DATA_ROOT / "runs_p3" / "p8_gt_fixed" / "objects" / OBJECT_ID
               / "program.py")
    cameras = DATA_ROOT / "testset_p3" / OBJECT_ID / "cameras.json"
    evidence = (DATA_ROOT / "runs_p3" / "p8_gt_fixed" / "_gt" / OBJECT_ID)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    attempts = [{"name": "defaults", "perturb": None},
                {"name": "perturb0", "perturb": 0},
                {"name": "perturb1", "perturb": 1},
                {"name": "perturb2", "perturb": 2},
                {"name": "perturb3", "perturb": 3}]
    rows = []
    admitted_fit = None
    for attempt in attempts:
        started = time.monotonic()
        kwargs: dict[str, Any] = {}
        if attempt["perturb"] is not None:
            perturbed = perturb(program, int(attempt["perturb"]))
            kwargs["initial_values"] = perturbed["parameters"]
            kwargs["initial_pose"] = perturbed["pose"]
        fit_path = out.parent / f"breast_pump_{attempt['name']}.json"
        try:
            fit = fit_program(
                program, evidence, fit_path, max_seconds=args.max_seconds,
                seed=args.seed, config_path=ROOT / "configs" / "optimizer.yaml",
                quality_path=ROOT / "configs" / "quality.yaml",
                cameras_path=cameras, **kwargs)
            row = {
                "attempt": attempt["name"],
                "wall_s": round(time.monotonic() - started, 2),
                "admitted": fit.get("admitted"),
                "kept_initial": fit.get("kept_initial"),
                "framed_iou": fit.get("framed_iou"),
                "candidate_framed_iou": fit.get("candidate_framed_iou"),
                "candidate_mean_iou": fit.get("candidate_mean_iou"),
                "rejection_reasons": fit.get("rejection_reasons"),
                "admission": fit.get("admission"),
                "fit_file": str(fit_path),
            }
            if fit.get("admitted"):
                admitted_fit = {"attempt": attempt["name"],
                                "fit_file": str(fit_path),
                                "framed_iou": fit.get("framed_iou")}
        except Exception as exc:
            row = {"attempt": attempt["name"],
                   "wall_s": round(time.monotonic() - started, 2),
                   "error": f"{type(exc).__name__}: {exc}"}
        rows.append(row)
        print(f"[breast_pump] {row}", flush=True)
        _write_json(out, {"object_id": OBJECT_ID, "program": str(program),
                          "evidence": str(evidence), "cameras": str(cameras),
                          "rows": rows,
                          "admitted": admitted_fit is not None,
                          "admitted_fit": admitted_fit})
        if admitted_fit is not None:
            break
    status = "admitted" if admitted_fit is not None else "exception_retained"
    payload = json.loads(out.read_text(encoding="utf-8"))
    payload["status"] = status
    _write_json(out, payload)
    print(json.dumps({"status": status, "attempts": len(rows)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
