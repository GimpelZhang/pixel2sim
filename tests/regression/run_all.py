#!/usr/bin/env python3
"""Phase 4 D1 regression suite: one command, four layers.

Layers
  1. unit       - the complete unit-test suite (pytest tests/unit)
  2. benchmark  - 30 Phase 2 benchmark programs: build + export + parity (no model)
  3. scenes     - 5 delivered scene.xml files: load + scene_scan + interaction (no model)
  4. objects    - 20 Phase 3 test objects: stored program replay = build/fit/validate

Everything runs inside the p2s container:

    tools/run.sh python tests/regression/run_all.py --out /mnt/E/pixel2sim/regression_p4/runs/<id>

Compare two runs (B8 tolerance for fitted outputs):

    tools/run.sh python tests/regression/run_all.py compare RUN_A RUN_B --out comparison.json

``--layers`` accepts a comma-separated subset of unit,benchmark,scenes,objects.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
DEFAULT_OUT_ROOT = DATA_ROOT / "regression_p4" / "runs"
DEFAULT_CONFIG = ROOT / "configs" / "optimizer.det.yaml"
BENCHMARK_ROOT = DATA_ROOT / "benchmark_p2"
TEST_OBJECT_ROOT = DATA_ROOT / "testset_p3"
# The delivered Phase 3 programs are the C4 run (20/20 executable); the final
# accepted scene.xml files are the three runs named in docs/phase3/c5_exemptions.md.
STORED_OBJECT_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"
SCENE_RUNS = [
    DATA_ROOT / "runs_p3" / "p8_scene_relax" / "robocasa_layout02_style01",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout04_style03",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout05_style05",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout07_style07",
    DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout09_style09",
]
FIT_TIME_LIMIT_S = 30.0
# B8 tolerances are owned by tests/regression/compare.py (PARAM_TOL_FRACTION
# and IOU_TOL, both 1e-3 of the search-interval width / IoU).

LAYER_NAMES = ("unit", "benchmark", "scenes", "objects")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _round(value: Any, digits: int = 9) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, list):
        return [_round(item, digits) for item in value]
    if isinstance(value, dict):
        return {key: _round(item, digits) for key, item in value.items()}
    return value


def _load_interaction_module():
    path = ROOT / "tools" / "phase3_interaction_test.py"
    spec = importlib.util.spec_from_file_location("phase3_interaction_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# layer 1: unit tests
# --------------------------------------------------------------------------
def parse_pytest_counts(stdout: str) -> dict[str, int]:
    """Parse pytest's summary line regardless of item order.

    pytest prints e.g. "2 failed, 757 passed, 30 skipped in 12.3s" (failures
    first), so each count must be matched independently.
    """
    text = " ".join(str(stdout or "").split())
    counts: dict[str, int] = {}
    for key, pattern in (
            ("passed", r"(\d+) passed"),
            ("skipped", r"(\d+) skipped"),
            ("failed", r"(\d+) failed"),
            ("errors", r"(\d+) errors?")):
        match = re.search(pattern, text)
        counts[key] = int(match.group(1)) if match else 0
    return counts


def layer_unit(out: Path) -> dict[str, Any]:
    layer = out / "unit"
    layer.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/unit"],
        cwd=ROOT, capture_output=True, text=True, timeout=600)
    test_ids = sorted(line.strip() for line in collected.stdout.splitlines()
                      if "::" in line)
    _write_json(layer / "collected.json", test_ids)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/unit"],
        cwd=ROOT, capture_output=True, text=True, timeout=3600)
    (layer / "pytest.out").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    counts = parse_pytest_counts(proc.stdout)
    return {"returncode": proc.returncode, "counts": counts,
            "collected": len(test_ids),
            "duration_s": round(time.monotonic() - started, 3),
            "tail": "\n".join(proc.stdout.strip().splitlines()[-8:])}


# --------------------------------------------------------------------------
# layer 2: 30 benchmark programs
# --------------------------------------------------------------------------
def layer_benchmark(out: Path, limit: int | None = None) -> dict[str, Any]:
    from p2s.blender_worker.client import build
    from p2s.eval_benchmark.p2.parity import run_parity
    from p2s.physics_export.export import export_asset

    layer = out / "benchmark30"
    layer.mkdir(parents=True, exist_ok=True)
    rows = _read_jsonl(BENCHMARK_ROOT / "selection.jsonl")
    if limit is not None:
        rows = rows[:limit]
    records: list[dict[str, Any]] = []
    for row in rows:
        object_id = row["object_id"]
        source = BENCHMARK_ROOT / object_id
        work = layer / object_id
        started = time.monotonic()
        record: dict[str, Any] = {"object_id": object_id, "build_ok": False,
                                  "export_ok": False, "parity": None,
                                  "spec_sha256": None, "error": None}
        try:
            work.mkdir(parents=True, exist_ok=True)
            program = work / "program.py"
            shutil.copy2(source / "program.py", program)
            cameras = None
            if (source / "cameras.json").exists():
                cameras = work / "cameras.json"
                shutil.copy2(source / "cameras.json", cameras)
            build_dir = work / "build"
            build(program, build_dir, timeout=900.0)
            record["build_ok"] = True
            record["spec_sha256"] = _sha256_file(build_dir / "spec.json")
            export_asset(build_dir)
            record["export_ok"] = True
            if cameras is not None:
                record["parity"] = _round(run_parity(build_dir,
                                                     cameras_path=cameras))
        except Exception as exc:  # a broken object must not stop the suite
            record["error"] = f"{type(exc).__name__}: {exc}"
        record["duration_s"] = round(time.monotonic() - started, 3)
        records.append(record)
        print(f"[regression benchmark] {object_id}: build={record['build_ok']} "
              f"export={record['export_ok']} "
              f"parity={None if record['parity'] is None else record['parity'].get('passed')}",
              flush=True)
    _write_json(layer / "records.json", records)
    return {
        "n": len(records),
        "build_ok": sum(r["build_ok"] for r in records),
        "export_ok": sum(r["export_ok"] for r in records),
        "parity_pass": sum(bool((r["parity"] or {}).get("passed")) for r in records),
        "records": records,
    }


# --------------------------------------------------------------------------
# layer 3: 5 delivered scenes
# --------------------------------------------------------------------------
def layer_scenes(out: Path) -> dict[str, Any]:
    import mujoco

    from p2s.scene.assembly import _fixture_exemptions, _load_free_objects
    from p2s.scene.scan import scene_scan

    interaction_mod = _load_interaction_module()
    layer = out / "scenes5"
    layer.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    for run_dir in SCENE_RUNS:
        name = run_dir.name
        record: dict[str, Any] = {"scene_id": name, "run_dir": str(run_dir),
                                  "load_ok": False, "error": None}
        try:
            xml = run_dir / "scene" / "scene.xml"
            model = mujoco.MjModel.from_xml_path(str(xml))
            record["load_ok"] = True
            names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, i) or ""
                     for i in range(model.nbody)]
            objects = sorted({n.split("__", 1)[0] for n in names if "__" in n})
            free = _load_free_objects(run_dir, objects)
            exempt = _fixture_exemptions(objects, free)
            scan = scene_scan(xml, exempt_objects=exempt, free_objects=free)
            interaction = interaction_mod.run(xml)
            record.update({
                "object_bodies": len(objects),
                "free_objects_present": sorted(o for o in free if o in objects),
                "scene_scan": {key: _round(scan.get(key)) for key in (
                    "total_pairs", "exempt_pairs", "checked_pairs",
                    "penetrating_pairs", "ppen_percent", "max_penetration_m")},
                "interaction": {
                    "ok": interaction.get("ok"),
                    "joints_checked": interaction.get("joints_checked"),
                    "free_bodies_pushed": interaction.get("free_bodies_pushed"),
                    "failures": len(interaction.get("failures") or []),
                },
            })
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
        records.append(record)
        print(f"[regression scenes] {name}: load={record['load_ok']} "
              f"scan={record.get('scene_scan')} interaction="
              f"{(record.get('interaction') or {}).get('ok')}", flush=True)
    _write_json(layer / "records.json", records)
    return {
        "n": len(records),
        "load_ok": sum(r["load_ok"] for r in records),
        "scan_ok": sum(
            bool(r.get("scene_scan"))
            and r["scene_scan"]["ppen_percent"] < 3.0
            and r["scene_scan"]["max_penetration_m"] >= -0.05 for r in records),
        "interaction_ok": sum(bool((r.get("interaction") or {}).get("ok"))
                              for r in records),
        "records": records,
    }


# --------------------------------------------------------------------------
# layer 4: 20 stored test-object programs
# --------------------------------------------------------------------------
def layer_objects(out: Path, config: Path, limit: int | None = None,
                  quality: Path | None = None) -> dict[str, Any]:
    from p2s.blender_worker.client import build
    from p2s.optimizer.fit import fit_program
    from p2s.physics_export.export import export_asset
    from p2s.physics_export.validate import validate_asset

    layer = out / "objects20"
    layer.mkdir(parents=True, exist_ok=True)
    rows = _read_jsonl(TEST_OBJECT_ROOT / "selection.jsonl")
    if limit is not None:
        rows = rows[:limit]
    records: list[dict[str, Any]] = []
    for row in rows:
        object_id = row["object_id"]
        source_program = STORED_OBJECT_RUN / "objects" / object_id / "program.py"
        evidence_source = TEST_OBJECT_ROOT / object_id / "evidence"
        work = layer / object_id
        started = time.monotonic()
        record: dict[str, Any] = {
            "object_id": object_id, "build_ok": False, "export_ok": False,
            "validate_ok": False, "physics_passed": False,
            "fit": None, "error": None,
        }
        try:
            if not source_program.exists():
                raise FileNotFoundError(f"stored program missing: {source_program}")
            if not evidence_source.is_dir():
                raise FileNotFoundError(f"evidence missing: {evidence_source}")
            work.mkdir(parents=True, exist_ok=True)
            program = work / "program.py"
            shutil.copy2(source_program, program)
            for name in ("cameras.json", "object.json"):
                if (TEST_OBJECT_ROOT / object_id / name).exists():
                    shutil.copy2(TEST_OBJECT_ROOT / object_id / name, work / name)
            shutil.copytree(evidence_source, work / "evidence", dirs_exist_ok=True)
            build_dir = work / "build"
            build(program, build_dir, timeout=900.0)
            record["build_ok"] = True
            record["spec_sha256"] = _sha256_file(build_dir / "spec.json")
            export_asset(build_dir)
            record["export_ok"] = True
            report = validate_asset(build_dir)
            record["validate_ok"] = True
            record["physics_passed"] = bool(report.get("passed"))
            fit = fit_program(
                program, work / "evidence", work / "fit.json",
                max_seconds=FIT_TIME_LIMIT_S, seed=0, config_path=str(config),
                quality_path=(str(quality) if quality is not None else None),
                cameras_path=work / "cameras.json")
            record["fit"] = {
                "parameters": _round(fit.get("parameters") or {}),
                "bounds": _round(fit.get("bounds") or {}),
                "search_ranges": _round(fit.get("search_ranges") or {}),
                "pose": _round(fit.get("pose") or {}),
                "framed_iou": _round(fit.get("framed_iou")),
                "mean_iou": _round(fit.get("mean_iou")),
                "admitted": fit.get("admitted"),
                "kept_initial": fit.get("kept_initial"),
            }
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
        record["duration_s"] = round(time.monotonic() - started, 3)
        records.append(record)
        print(f"[regression objects] {object_id}: build={record['build_ok']} "
              f"export={record['export_ok']} validate={record['validate_ok']} "
              f"framed={(record.get('fit') or {}).get('framed_iou')}", flush=True)
    _write_json(layer / "records.json", records)
    return {
        "n": len(records),
        "build_ok": sum(r["build_ok"] for r in records),
        "export_ok": sum(r["export_ok"] for r in records),
        "validate_ok": sum(r["validate_ok"] for r in records),
        "physics_passed": sum(r["physics_passed"] for r in records),
        "records": records,
    }


# --------------------------------------------------------------------------
# orchestrator
# --------------------------------------------------------------------------
def run(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    layers = [name.strip() for name in args.layers.split(",") if name.strip()]
    unknown = [name for name in layers if name not in LAYER_NAMES]
    if unknown:
        raise SystemExit(f"unknown layers: {unknown}; choose from {LAYER_NAMES}")
    config = Path(args.config)
    quality = Path(args.quality) if getattr(args, "quality", None) else None
    started = _dt.datetime.now().astimezone()
    summary: dict[str, Any] = {
        "schema_version": 1,
        "label": args.label or out.name,
        "started_at": started.isoformat(timespec="seconds"),
        "commit": _git_commit(),
        "config": {"path": str(config), "sha256": _sha256_file(config)},
        "quality": ({"path": str(quality), "sha256": _sha256_file(quality)}
                    if quality is not None else None),
        "layers_requested": layers,
        "layers": {},
        "ok": False,
    }
    t0 = time.monotonic()
    for name in layers:
        print(f"[regression] starting layer {name}", flush=True)
        if name == "unit":
            summary["layers"][name] = layer_unit(out)
        elif name == "benchmark":
            summary["layers"][name] = layer_benchmark(out, args.max_benchmark)
        elif name == "scenes":
            summary["layers"][name] = layer_scenes(out)
        elif name == "objects":
            summary["layers"][name] = layer_objects(out, config,
                                                    args.max_objects, quality)
    summary["duration_s"] = round(time.monotonic() - t0, 3)
    summary["finished_at"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    summary["ok"] = _summary_ok(summary["layers"])
    _write_json(out / "summary.json", summary)
    print(f"[regression] summary -> {out / 'summary.json'} ok={summary['ok']}",
          flush=True)
    return 0 if summary["ok"] else 1


def _git_commit() -> str | None:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, timeout=30)
        return proc.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _summary_ok(layers: dict[str, Any]) -> bool:
    if not layers:
        return False
    for name, layer in layers.items():
        if name == "unit":
            if layer.get("returncode") != 0 or (layer.get("counts") or {}).get("failed"):
                return False
        elif name == "benchmark":
            if layer.get("build_ok") != layer.get("n"):
                return False
            if layer.get("export_ok") != layer.get("n"):
                return False
            if any((r.get("parity") or {}).get("passed") is False
                   for r in layer.get("records") or []):
                return False
        elif name == "scenes":
            if layer.get("load_ok") != layer.get("n"):
                return False
            if layer.get("interaction_ok") != layer.get("n"):
                return False
        elif name == "objects":
            if layer.get("build_ok") != layer.get("n"):
                return False
            if layer.get("export_ok") != layer.get("n"):
                return False
            if layer.get("validate_ok") != layer.get("n"):
                return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    run_parser = sub.add_parser("run", help="run the regression layers")
    run_parser.add_argument("--out", default=None)
    run_parser.add_argument("--label", default=None)
    run_parser.add_argument("--layers", default=",".join(LAYER_NAMES))
    run_parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    run_parser.add_argument("--quality", default=None,
                            help="quality profile (default: configs/quality.yaml)")
    run_parser.add_argument("--max-benchmark", type=int, default=None,
                            help="smoke-testing only: first N benchmark objects")
    run_parser.add_argument("--max-objects", type=int, default=None,
                            help="smoke-testing only: first N replay objects")
    compare_parser = sub.add_parser("compare", help="compare two runs")
    compare_parser.add_argument("run_a")
    compare_parser.add_argument("run_b")
    compare_parser.add_argument("--out", default=None)
    # Default (no subcommand): run.
    args = parser.parse_args(argv)
    if args.command == "compare":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from compare import compare_runs

        result = compare_runs(Path(args.run_a), Path(args.run_b))
        out = Path(args.out) if args.out else Path(args.run_b) / "comparison.json"
        _write_json(out, result)
        print(json.dumps({k: v for k, v in result.items() if k != "details"},
                         indent=2, ensure_ascii=False))
        return 0 if result["ok"] else 1
    if args.command in (None, "run"):
        if getattr(args, "out", None) is None:
            stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            args.out = str(DEFAULT_OUT_ROOT / stamp)
        if not hasattr(args, "layers"):
            args.layers = ",".join(LAYER_NAMES)
        if not hasattr(args, "config"):
            args.config = str(DEFAULT_CONFIG)
        if not hasattr(args, "max_benchmark"):
            args.max_benchmark = None
        if not hasattr(args, "max_objects"):
            args.max_objects = None
        if not hasattr(args, "quality"):
            args.quality = None
        code = run(args)
        # Torch/nvdiffrast teardown can hang after the summary is written;
        # exit the process directly so the container finishes cleanly.
        sys.stdout.flush()
        sys.stderr.flush()
        import os as _os

        _os._exit(code)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
