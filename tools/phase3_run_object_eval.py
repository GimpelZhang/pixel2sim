#!/usr/bin/env python3
"""Phase 3 P8: run the Object Author on the 20-object test set.

Modes:
  perceived  -- agent sees SAM 3 / MoGe evidence (C4)
  gt         -- agent sees ground-truth masks/depth as evidence (C8 diagnostic)

For every object: build a run directory, run the real Object Author loop, then
re-score ``p2s build`` + ``p2s export`` from a clean directory and record the
fitted Framed IoU.  Truth is used only for scoring / gt evidence, never shown as
numbers to the agent.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_run_object_eval.py \\
        --mode perceived
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path

DEFAULT_SET = Path("/mnt/E/pixel2sim/testset_p3")
DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p3")


def _prepare(run_dir: Path, test_root: Path, record: dict, mode: str) -> Path:
    object_id = record["object_id"]
    obj_dir = run_dir / "objects" / object_id
    obj_dir.mkdir(parents=True, exist_ok=True)
    src = test_root / object_id
    for name in ("object.json", "cameras.json"):
        if (src / name).exists():
            shutil.copy2(src / name, obj_dir / name)
    for sub in ("rgb", "observations"):
        if (src / sub).is_dir():
            shutil.copytree(src / sub, obj_dir / "observations", dirs_exist_ok=True)
            break
    if mode == "perceived":
        if (src / "evidence").is_dir():
            shutil.copytree(src / "evidence", obj_dir / "evidence", dirs_exist_ok=True)
    else:
        gt_src = test_root / "_gt" / object_id
        gt_dst = run_dir / "_gt" / object_id
        if (gt_src / "gt").is_dir():
            shutil.copytree(gt_src / "gt", gt_dst / "gt", dirs_exist_ok=True)
    return obj_dir


def _score(run_dir: Path, test_root: Path, object_id: str, mode: str) -> dict:
    from p2s.blender_worker.client import BlenderError, build as blender_build
    from p2s.physics_export.export import ExportError, export_asset
    from p2s.physics_export.validate import ValidationError, validate_asset
    from p2s.optimizer.fit import FitError, fit_program

    obj_dir = run_dir / "objects" / object_id
    program = obj_dir / "program.py"
    score: dict = {"executable": False, "export_ok": False, "physics_ok": False,
                   "framed_iou": None, "error": None}
    if not program.exists():
        score["error"] = "no program.py"
        return score
    work = obj_dir / "score_build"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    shutil.copy2(program, work / "program.py")
    try:
        blender_build(work / "program.py", work, timeout=900.0)
        score["executable"] = True
    except (BlenderError, OSError) as exc:
        score["error"] = f"build: {exc}"
        return score
    try:
        export_asset(work)
        score["export_ok"] = True
    except (ExportError, FileNotFoundError, ValueError) as exc:
        score["error"] = f"export: {exc}"
        return score
    try:
        report = validate_asset(work)
        score["physics_ok"] = bool(report.get("passed"))
    except (ValidationError, FileNotFoundError, ValueError) as exc:
        score["error"] = f"validate: {exc}"

    fit_path = obj_dir / "fit.json"
    if fit_path.exists():
        try:
            score["framed_iou"] = json.loads(fit_path.read_text(
                encoding="utf-8")).get("framed_iou")
        except ValueError:
            pass
    if score["framed_iou"] is None:
        evidence = (obj_dir / "evidence") if mode == "perceived" \
            else (run_dir / "_gt" / object_id / "gt")
        try:
            result = fit_program(program, evidence, obj_dir / "score_fit.json",
                                 max_seconds=30.0)
            score["framed_iou"] = result.get("framed_iou")
        except (FitError, FileNotFoundError, ValueError) as exc:
            score["error"] = f"fit: {exc}"
    return score


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["perceived", "gt"], required=True)
    parser.add_argument("--set", default=str(DEFAULT_SET))
    parser.add_argument("--runs", default=str(DEFAULT_RUNS))
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--objects", default=None, help="comma-separated ids")
    parser.add_argument("--max-objects", type=int, default=None)
    parser.add_argument("--max-calls", type=int, default=None)
    parser.add_argument("--max-text-turns", type=int, default=5)
    parser.add_argument("--extra-instruction", default=None)
    args = parser.parse_args(argv)

    from p2s.agents.object_author import ObjectAuthor

    test_root = Path(args.set)
    run_id = args.run_id or (f"p8_{args.mode}_"
                             + _dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_dir = Path(args.runs) / run_id
    records = [json.loads(line) for line in
               (test_root / "selection.jsonl").read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if args.objects:
        keep = set(args.objects.split(","))
        records = [r for r in records if r["object_id"] in keep]
    if args.max_objects:
        records = records[:args.max_objects]

    results = []
    for index, record in enumerate(records, 1):
        object_id = record["object_id"]
        obj_dir = _prepare(run_dir, test_root, record, args.mode)
        author = ObjectAuthor(run_dir, object_id, evidence_source=args.mode,
                              max_text_turns=args.max_text_turns,
                              extra_instruction=args.extra_instruction)
        if args.max_calls:
            author.budget.max_calls = args.max_calls
        try:
            summary = author.run()
        except Exception as exc:  # keep the evaluation going
            print(f"[p8 {args.mode}] {object_id} author exception: "
                  f"{type(exc).__name__}: {exc}", flush=True)
            partial = author.budget.to_dict() if "author" in dir() else {"calls_used": 0}
            summary = {"object_id": object_id, "finished": False,
                       "failure": f"{type(exc).__name__}: {exc}",
                       "budget": partial}
        score = _score(run_dir, test_root, object_id, args.mode)
        result = {"object_id": object_id, "author": summary, "score": score}
        results.append(result)
        print(f"[p8 {args.mode}] {index}/{len(records)} {object_id}: "
              f"exec={score['executable']} export={score['export_ok']} "
              f"framed={score['framed_iou']} calls="
              f"{summary.get('budget', {}).get('calls_used')}", flush=True)

    executable = sum(r["score"]["executable"] and r["score"]["export_ok"]
                     for r in results)
    physics = sum(r["score"].get("physics_ok", False) for r in results)
    framed = [r["score"]["framed_iou"] for r in results
              if r["score"]["framed_iou"] is not None]
    calls = [r["author"].get("budget", {}).get("calls_used", 0) for r in results]
    summary = {
        "mode": args.mode, "run_id": run_id, "n": len(results),
        "executable": executable,
        "executable_rate": (executable / len(results)) if results else 0.0,
        "physics_ok": physics,
        "framed_iou_mean": (sum(framed) / len(framed)) if framed else None,
        "framed_iou_n": len(framed),
        "calls_max": max(calls) if calls else 0,
        "calls_mean": (sum(calls) / len(calls)) if calls else 0.0,
        "results": results,
    }
    out = run_dir / "summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"[p8 {args.mode}] executable {executable}/{len(results)} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
