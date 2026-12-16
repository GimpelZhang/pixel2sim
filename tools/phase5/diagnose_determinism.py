#!/usr/bin/env python3
"""Phase 5 P1: determinism diagnosis probes (B8).

Two probe families:

1. ``backward`` - same scene, same targets: run nvdiffrast forward and the
   optimizer loss backward twice and compare outputs/gradients bit-for-bit.
   Isolates GPU atomic accumulation from search/RNG/deadline effects.
2. ``drift`` - same seed fitted twice on a set of benchmark programs with a
   given optimizer config; reports the maximum parameter drift as a fraction
   of the search-interval width, framed-IoU drift, admission agreement and
   durations.  Used to rank the 30 benchmark programs and select the 5 largest
   drift candidates for E2.

    tools/run.sh python tools/phase5/diagnose_determinism.py backward \
        --object /mnt/E/pixel2sim/testset_p3/<object_id> \
        --program-run /mnt/E/pixel2sim/runs_p3/p8_perceived_20261212_055334 \
        --out /mnt/E/pixel2sim/runs_p5/det_probe/backward.json
    tools/run.sh python tools/phase5/diagnose_determinism.py drift \
        --set benchmark --config configs/optimizer.yaml \
        --out /mnt/E/pixel2sim/runs_p5/det_probe/drift.json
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


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _max_abs_diff(a: Any, b: Any) -> float | None:
    import torch

    if a is None or b is None:
        return None
    if isinstance(a, torch.Tensor):
        return float((a.detach().float() - b.detach().float()).abs().max())
    return float(abs(float(a) - float(b)))


def _setup_object(object_dir: Path, program_run: Path | None,
                  evidence: str) -> dict[str, Any]:
    """Load one real object's program, evidence and cameras for the probe."""
    import json as _json
    import torch

    from p2s.dsl.twin.scene import TwinProgram
    from p2s.optimizer.fit import _load_config, _load_quality, _merge_quality, _make_scene
    from p2s.optimizer.params import all_bounds
    from p2s.optimizer.targets import load_targets

    object_id = object_dir.name
    program = None
    if program_run is not None:
        candidate = program_run / "objects" / object_id / "program.py"
        if candidate.exists():
            program = candidate
    if program is None:
        candidate = object_dir / "program.py"
        if candidate.exists():
            program = candidate
    if program is None:
        raise FileNotFoundError(f"no program.py for {object_id}")
    cameras_path = object_dir / "cameras.json"
    if not cameras_path.exists() and program_run is not None:
        cameras_path = program_run / "objects" / object_id / "cameras.json"
    cameras = _json.loads(cameras_path.read_text(encoding="utf-8"))
    cameras["views"] = [{**v, "image_size": v.get(
        "image_size", cameras.get("resolution", [768, 768]))}
        for v in cameras["views"]]
    evidence_dir = object_dir / evidence
    if not evidence_dir.exists():
        evidence_dir = object_dir / "evidence"
    if not evidence_dir.exists():
        evidence_dir = object_dir
    if not (evidence_dir / "mask").is_dir():
        # perceived-style evidence: mask/ under evidence/
        candidate = program_run / "objects" / object_id / "evidence" if program_run else None
        if candidate is not None and (candidate / "mask").is_dir():
            evidence_dir = candidate
    return {"object_id": object_id, "program": program,
            "cameras": cameras, "evidence": evidence_dir}


def probe_backward(args: argparse.Namespace) -> int:
    import torch

    from p2s.dsl.twin.render import get_context, rasterize
    from p2s.dsl.twin.scene import TwinProgram
    from p2s.optimizer.fit import (_load_config, _load_quality,
                                   _merge_quality, _make_scene, _unit_initial)
    from p2s.optimizer.loss import compute_losses
    from p2s.optimizer.params import all_bounds, POSE_ROT, POSE_TRANS
    from p2s.optimizer.targets import load_targets, resize_targets

    if args.deterministic:
        torch.use_deterministic_algorithms(True, warn_only=True)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
    device = args.device
    get_context(device)
    object_dir = Path(args.object)
    info = _setup_object(object_dir, Path(args.program_run) if args.program_run else None,
                         args.evidence)
    config = _load_config(args.config)
    _merge_quality(config, _load_quality(args.quality))
    program = TwinProgram(info["program"])
    bounds = all_bounds(program, float(config["bounds"]["relative_half_width"]),
                        float(config["bounds"]["absolute_half_width_m"]))
    link_names = [link.name for link in
                  __import__("p2s.dsl.twin.scene", fromlist=["run_program"]).run_program(
                      info["program"], None).links]
    targets = load_targets(info["evidence"], info["cameras"]["views"], link_names, device)
    resolution = int(config["raster"]["search_resolution"])
    target_batch = resize_targets(targets, resolution, resolution, batch=1,
                                  device=device)
    initial_unit = _unit_initial(bounds, None).to(device)
    pose_unit = torch.full((5,), 0.5, dtype=torch.float32, device=device)

    def one_run():
        unit = initial_unit.detach().clone().to(device).requires_grad_(True)
        pose = pose_unit.detach().clone().to(device).requires_grad_(True)
        scene = _make_scene(program, bounds, unit, pose, device=device)
        out = rasterize([scene], info["cameras"]["views"], resolution, device=device)
        loss = compute_losses(out, target_batch, config)["total"].mean()
        loss.backward()
        return (out.alpha.detach().clone(), out.depth.detach().clone(),
                out.link_masks.detach().clone(), loss.detach().clone(),
                unit.grad.detach().clone(), pose.grad.detach().clone())

    runs = []
    for _ in range(max(2, args.repeats)):
        torch.cuda.synchronize()
        started = time.monotonic()
        runs.append(one_run())
        torch.cuda.synchronize()
        print(f"[backward] run {len(runs)} {time.monotonic() - started:.3f}s",
              flush=True)
    first = runs[0]
    diffs = []
    for index, run in enumerate(runs[1:], start=2):
        diffs.append({
            "run": index,
            "alpha_max_abs": _max_abs_diff(first[0], run[0]),
            "depth_max_abs": _max_abs_diff(first[1], run[1]),
            "link_masks_max_abs": _max_abs_diff(first[2], run[2]),
            "loss_abs": _max_abs_diff(first[3], run[3]),
            "unit_grad_max_abs": _max_abs_diff(first[4], run[4]),
            "pose_grad_max_abs": _max_abs_diff(first[5], run[5]),
            "unit_grad_bitwise_equal": bool(torch.equal(first[4], run[4])),
            "pose_grad_bitwise_equal": bool(torch.equal(first[5], run[5])),
        })
        print(json.dumps(diffs[-1]), flush=True)
    result = {"object_id": info["object_id"], "program": str(info["program"]),
              "device": device, "resolution": resolution,
              "deterministic_flags": bool(args.deterministic),
              "repeats": len(runs), "diffs": diffs,
              "loss": float(first[3]),
              "unit_grad_abs_max": float(first[4].abs().max()),
              "pose_grad_abs_max": float(first[5].abs().max())}
    _write_json(Path(args.out), result)
    print(json.dumps(result, indent=2)[:2000])
    return 0


def _fit_once(info: dict[str, Any], config: Path, quality: Path | None,
              max_seconds: float, seed: int, perturb_seed: int,
              out_json: Path) -> dict[str, Any]:
    from p2s.eval_benchmark.p2.perturb import perturb
    from p2s.optimizer.fit import fit_program

    program = info["program"]
    perturbed = perturb(program, perturb_seed)
    return fit_program(
        program, info["evidence"], out_json, max_seconds=max_seconds,
        seed=seed, config_path=config, cameras_path=info["cameras_path"],
        initial_values=perturbed["parameters"], initial_pose=perturbed["pose"],
        quality_path=quality)


def _object_dirs(set_name: str) -> list[Path]:
    if set_name == "benchmark":
        root = DATA_ROOT / "benchmark_p2"
        return sorted(p for p in root.iterdir()
                      if p.is_dir() and (p / "program.py").exists()
                      and (p / "gt" / "mask").is_dir())
    if set_name == "testset":
        root = DATA_ROOT / "testset_p3"
        rows = [json.loads(line) for line in
                (root / "selection.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()]
        return [root / row["object_id"] for row in rows]
    raise ValueError(set_name)


def _drift_between(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    ranges = a.get("search_ranges") or {}
    bounds = a.get("bounds") or {}
    max_fraction = 0.0
    worst = None
    per_param = {}
    for name in sorted(set(a.get("parameters") or {}) | set(b.get("parameters") or {})):
        if name not in a["parameters"] or name not in b["parameters"]:
            continue
        width = 0.0
        interval = ranges.get(name) or bounds.get(name)
        if interval:
            width = float(interval[1]) - float(interval[0])
        delta = abs(float(a["parameters"][name]) - float(b["parameters"][name]))
        fraction = delta / width if width > 1e-12 else delta
        per_param[name] = {"delta": delta, "fraction": fraction,
                           "width": width}
        if fraction > max_fraction:
            max_fraction = fraction
            worst = name
    framed_a, framed_b = a.get("framed_iou"), b.get("framed_iou")
    framed_delta = (abs(float(framed_a) - float(framed_b))
                    if framed_a is not None and framed_b is not None else None)
    return {"max_param_fraction": max_fraction, "worst_param": worst,
            "framed_iou_delta": framed_delta,
            "params_differing": sum(1 for v in per_param.values()
                                    if v["delta"] > 0),
            "admitted_same": a.get("admitted") == b.get("admitted"),
            "kept_initial_same": a.get("kept_initial") == b.get("kept_initial"),
            "per_param": per_param}


def command_drift(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark.p2.perturb import perturb

    out_root = Path(args.out).parent
    out_root.mkdir(parents=True, exist_ok=True)
    if args.objects:
        wanted = set(args.objects.split(","))
    else:
        wanted = None
    rows = []
    directories = _object_dirs(args.set)
    if wanted:
        directories = [d for d in directories if d.name in wanted]
    if args.limit:
        directories = directories[:args.limit]
    for directory in directories:
        object_id = directory.name
        program = directory / "program.py"
        evidence = (directory / "evidence" if args.evidence == "perceived"
                    and (directory / "evidence" / "mask").is_dir() else directory)
        info = {"program": program, "evidence": evidence,
                "cameras_path": directory / "cameras.json"}
        fits = []
        started = time.monotonic()
        for attempt in range(2):
            out_json = out_root / f"{object_id}_run{attempt}.json"
            fit = _fit_once(
                info, Path(args.config),
                Path(args.quality) if args.quality else None,
                args.max_seconds, args.seed, args.perturb_seed, out_json)
            fits.append(fit)
        drift = _drift_between(fits[0], fits[1])
        row = {"object_id": object_id, **drift,
               "duration_s": [fits[0].get("duration_s"),
                              fits[1].get("duration_s")],
               "kept_initial": [fits[0].get("kept_initial"),
                                fits[1].get("kept_initial")],
               "admitted": [fits[0].get("admitted"), fits[1].get("admitted")],
               "wall_s": round(time.monotonic() - started, 2)}
        rows.append(row)
        print(f"[drift] {object_id}: param={drift['max_param_fraction']:.3e} "
              f"framed={drift['framed_iou_delta']:.3e} "
              f"adm={row['admitted']} wall={row['wall_s']}s", flush=True)
        _write_json(Path(args.out), {"set": args.set, "config": args.config,
                                      "quality": args.quality,
                                      "seed": args.seed,
                                      "perturb_seed": args.perturb_seed,
                                      "max_seconds": args.max_seconds,
                                      "rows": rows})
    rows.sort(key=lambda r: (r["max_param_fraction"],
                             r["framed_iou_delta"] or 0.0), reverse=True)
    worst = [r["object_id"] for r in rows[:args.top_n]]
    payload = {"set": args.set, "config": args.config, "quality": args.quality,
               "seed": args.seed, "perturb_seed": args.perturb_seed,
               "max_seconds": args.max_seconds, "rows": rows,
               "top": worst}
    _write_json(Path(args.out), payload)
    print(json.dumps({"top": worst}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    back = sub.add_parser("backward")
    back.add_argument("--object", required=True)
    back.add_argument("--program-run", default=None)
    back.add_argument("--evidence", default="evidence")
    back.add_argument("--config", default="configs/optimizer.yaml")
    back.add_argument("--quality", default="configs/quality.yaml")
    back.add_argument("--device", default="cuda")
    back.add_argument("--repeats", type=int, default=3)
    back.add_argument("--deterministic", action="store_true")
    back.add_argument("--out", required=True)
    drift = sub.add_parser("drift")
    drift.add_argument("--set", default="benchmark", choices=["benchmark", "testset"])
    drift.add_argument("--objects", default=None)
    drift.add_argument("--limit", type=int, default=None)
    drift.add_argument("--config", default="configs/optimizer.yaml")
    drift.add_argument("--quality", default="configs/quality.yaml")
    drift.add_argument("--evidence", choices=["gt", "perceived"], default="gt")
    drift.add_argument("--seed", type=int, default=0)
    drift.add_argument("--perturb-seed", type=int, default=0)
    drift.add_argument("--max-seconds", type=float, default=30.0)
    drift.add_argument("--top-n", type=int, default=5)
    drift.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "backward":
        return probe_backward(args)
    return command_drift(args)


if __name__ == "__main__":
    sys.exit(main())
