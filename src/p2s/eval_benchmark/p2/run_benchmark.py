"""P9 batch runs: perturb the starting point, fit, and score recovery."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from p2s.eval_benchmark.p2.perturb import perturb
from p2s.optimizer.fit import fit_program


def _declared_values(program: Path) -> dict[str, float]:
    from p2s.dsl.twin.scene import run_program
    spec = run_program(program, None)
    return {name: float(meta["value"]) for name, meta in spec.params.items()}


def _rotation_error_deg(a: list[float], b: list[float]) -> float:
    from scipy.spatial.transform import Rotation
    ra = Rotation.from_euler("xyz", [float(v) for v in a])
    rb = Rotation.from_euler("xyz", [float(v) for v in b])
    return float(np.degrees((ra.inv() * rb).magnitude()))


def _recovery(result: dict[str, Any], true_values: dict[str, float],
              true_pose: dict[str, Any]) -> dict[str, Any]:
    searched = [name for name, info in result["identifiable"].items()
                if info["identifiable"]]
    hits = []
    unrecovered = []
    for name in searched:
        truth = float(true_values[name])
        got = float(result["parameters"][name])
        rel = abs(got - truth) / max(abs(truth), 1e-9)
        hits.append(rel <= 0.10)
        if rel > 0.10:
            unrecovered.append({"param": name, "truth": truth, "fit": got,
                                "relative_error": rel})
    fraction = (sum(hits) / len(hits)) if hits else 1.0
    rot = _rotation_error_deg(result["pose"]["rpy"], true_pose.get("rpy", [0, 0, 0]))
    # Parameter recovery judges constants only (p2s_design): a rotationally
    # symmetric object's yaw is unobservable and does not affect the result.
    return {"searched": searched, "fraction": fraction, "rotation_error_deg": rot,
            "unrecovered": unrecovered, "recovered": fraction >= 0.90}


def run_set(root: str | Path, set_name: str, evidence: str, seeds: list[int],
            out_dir: str | Path, config: str | Path, max_seconds: float = 30.0,
            device: str = "cuda") -> dict[str, Any]:
    root = Path(root)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if set_name == "dev":
        dirs = sorted(p for p in (root / "dev").iterdir()
                      if p.is_dir() and (p / "program.py").exists()
                      and (p / "gt" / "mask").is_dir())
    else:
        dirs = sorted(p for p in root.iterdir()
                      if p.is_dir() and (p / "program.py").exists()
                      and (p / "theta_star.json").exists()
                      and (p / "gt" / "mask").is_dir())
    programs = []
    for directory in dirs:
        program = directory / "program.py"
        declared = _declared_values(program)
        if set_name == "dev":
            true_values = declared
            true_pose = {"rpy": [0.0, 0.0, 0.0], "xyz": [0.0, 0.0, 0.0]}
        else:
            theta = json.loads((directory / "theta_star.json").read_text(encoding="utf-8"))
            true_values = {k: float(v) for k, v in theta["parameters"].items()}
            true_pose = theta.get("pose", {"rpy": [0, 0, 0], "xyz": [0, 0, 0]})
        evidence_dir = directory if evidence == "gt" else directory / "evidence"
        if not evidence_dir.exists():
            raise FileNotFoundError(f"missing evidence: {evidence_dir}")
        per_seed = []
        for seed in seeds:
            perturbed = perturb(program, seed, base_values=declared,
                                base_pose={"rpy": [0, 0, 0], "xyz": [0, 0, 0]})
            fit_out = out / directory.name / f"seed{seed}.json"
            fit_out.parent.mkdir(parents=True, exist_ok=True)
            print(f"[run] {directory.name} seed {seed}", flush=True)
            result = fit_program(program, evidence_dir, fit_out,
                                 max_seconds=max_seconds, seed=seed,
                                 config_path=config, device=device,
                                 cameras_path=directory / "cameras.json",
                                 initial_values=perturbed["parameters"],
                                 initial_pose=perturbed["pose"])
            recovery = _recovery(result, true_values, true_pose)
            print(f"[run] {directory.name} seed {seed}: "
                  f"framed={result['framed_iou']:.4f} "
                  f"mean={result['mean_iou']:.4f} "
                  f"recovered={recovery['recovered']} "
                  f"duration={result['duration_s']}s", flush=True)
            per_seed.append({
                "seed": seed,
                "framed_iou": result["framed_iou"],
                "mean_iou": result["mean_iou"],
                "duration_s": result["duration_s"],
                "admitted": result["admitted"],
                "param_recovery": recovery,
                "fit": str(fit_out),
            })
        iou_all = all(item["framed_iou"] >= 0.75 for item in per_seed)
        max_duration = max(item["duration_s"] for item in per_seed)
        recovered_count = sum(item["param_recovery"]["recovered"] for item in per_seed)
        passed = iou_all and max_duration <= max_seconds and recovered_count >= 4
        programs.append({"program": directory.name, "seeds": per_seed,
                         "iou_all": iou_all, "max_duration_s": max_duration,
                         "param_recovered": recovered_count, "passed": passed})

    totals = {
        "programs": len(programs),
        "iou_passed": sum(1 for p in programs
                          if all(s["framed_iou"] >= 0.75 for s in p["seeds"])),
        "param_passed": sum(1 for p in programs if p["param_recovered"] >= 4),
        "passed": sum(1 for p in programs if p["passed"]),
        "median_duration_s": float(np.median(
            [s["duration_s"] for p in programs for s in p["seeds"]]))
        if programs else 0.0,
        "max_duration_s": max((s["duration_s"] for p in programs for s in p["seeds"]),
                              default=0.0),
    }
    summary = {"set": set_name, "evidence": evidence, "seeds": seeds,
               "programs": programs, "totals": totals}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n",
                                      encoding="utf-8")
    return summary
