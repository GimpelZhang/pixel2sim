#!/usr/bin/env python3
"""Phase 8 P3: paper-benchmark runner (full arm) + mechanical four-arm derivation.

Full arm (F4): Phase 3 Agent pipeline (Scene Coordinator gpt-6-luna + Object
Author mimo-v2.6-pro) consuming the derived runtime input (RGB-only package +
VGGT-Ω estimated cameras + MoGe-3 predicted depth + gpt-6-luna model plan).
No ground-truth camera/depth/layout is read; both the raw RGB-only package and
the derived runtime input are asserted free of GT artifacts.

Four arms (mechanical derivation from the same Agent artifacts, zero model
calls): full / w/o fitting / w/o repair / w/o both.  Switches follow
docs/phase8/protocol.md §4:
  * w/o fitting: uses the pre-fit authored program (``program_prefit.py``
    snapshot taken before the first optimizer fit) and the measurement
    initial pose; skips optimizer.fit;
  * w/o repair: skips export-time watertight repair only (E.7 construct);
  * penetration_repair stays OFF in all arms.

    tools/run.sh python tools/phase8/run_paper_benchmark.py full \
        --scene-id robocasa_layout02_style01 --run-root /mnt/E/pixel2sim/runs_p8/p3_calib \
        --max-rounds 1

    tools/run.sh python tools/phase8/run_paper_benchmark.py derive \
        --run-dir /mnt/E/pixel2sim/runs_p8/p3_calib/robocasa_layout02_style01
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_SCENE_ROOT = Path("/mnt/E/pixel2sim/scenes_p8")
DEFAULT_P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
DEFAULT_RUN_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p3")
DEFAULT_AGENTS_CONFIG = ROOT / "configs" / "agents.yaml"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=str) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _make_agents_config(base: Path, out: Path, *,
                        coordinator_max_calls: int | None = None,
                        coordinator_finish_reserve: int | None = None,
                        coordinator_wall_s: float | None = None,
                        object_max_calls: int | None = None,
                        object_finish_reserve: int | None = None,
                        object_wall_s: float | None = None) -> Path:
    import yaml

    data = yaml.safe_load(base.read_text(encoding="utf-8")) or {}
    agents = data.setdefault("agents", {})
    coord = agents.setdefault("scene_coordinator", {})
    author = agents.setdefault("object_author", {})
    cb = coord.setdefault("budget", {})
    ct = coord.setdefault("timeouts", {})
    ab = author.setdefault("budget", {})
    at = author.setdefault("timeouts", {})
    if coordinator_max_calls is not None:
        cb["max_calls"] = int(coordinator_max_calls)
    if coordinator_finish_reserve is not None:
        cb["finish_reserve_calls"] = int(coordinator_finish_reserve)
    if coordinator_wall_s is not None:
        ct["wall_seconds"] = float(coordinator_wall_s)
    if object_max_calls is not None:
        ab["max_calls"] = int(object_max_calls)
    if object_finish_reserve is not None:
        ab["finish_reserve_calls"] = int(object_finish_reserve)
    if object_wall_s is not None:
        at["wall_seconds"] = float(object_wall_s)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
                   encoding="utf-8")
    return out


def _receipt_counts(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "traces" / "tool_receipts.jsonl"
    by_role: dict[str, int] = {}
    total = 0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            total += 1
            role = str(record.get("role"))
            by_role[role] = by_role.get(role, 0) + 1
    return {"total": total, "by_role": by_role}


# --------------------------------------------------------------------------
# full arm
# --------------------------------------------------------------------------

def run_full_arm(scene_id: str, *, scene_dir: Path, p2_dir: Path,
                 run_dir: Path, max_rounds: int = 3,
                 agents_config: Path = DEFAULT_AGENTS_CONFIG,
                 config_overrides: dict[str, Any] | None = None,
                 frame_check: bool = True,
                 force: bool = False,
                 min_rounds: int = 1,
                 deep_mode: bool = False,
                 critic_max_objects: int = 3,
                 resume: bool = False) -> dict[str, Any]:
    from p2s.agents.llm_client import LLMClient
    from p2s.agents.scene_coordinator import SceneCoordinator
    from p2s.scene.rgb_only import assert_derived_runtime_input, assert_rgb_only

    scene_dir = Path(scene_dir)
    p2_dir = Path(p2_dir)
    run_dir = Path(run_dir)
    # GT leak guards: raw RGB-only package + derived runtime input.
    assert_rgb_only(scene_dir)
    runtime_input = p2_dir / "runtime_input"
    assert_derived_runtime_input(runtime_input)

    plan_path = p2_dir / "scene" / "plan.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"P2 model plan missing: {plan_path}")
    plan = _read_json(plan_path)
    plan_call = (_read_json(p2_dir / "scene" / "plan_call.json")
                 if (p2_dir / "scene" / "plan_call.json").exists() else {})
    if run_dir.exists():
        if resume:
            pass
        elif not force:
            raise SystemExit(f"run directory exists: {run_dir}")
        else:
            shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    config_path = Path(agents_config)
    if config_overrides:
        config_path = _make_agents_config(
            Path(agents_config), run_dir / "agents_config.yaml",
            **config_overrides)

    stamped = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    started = time.monotonic()
    client = LLMClient(role="scene_coordinator", config_path=config_path)
    coordinator = SceneCoordinator(
        run_dir, runtime_input, client=client, plan_override=plan,
        config_path=config_path, max_rounds=int(max_rounds),
        frame_check=bool(frame_check), min_rounds=int(min_rounds),
        deep_mode=bool(deep_mode), critic_max_objects=int(critic_max_objects),
        resume_existing=bool(resume))
    summary = coordinator.run()
    wall_s = time.monotonic() - started
    receipts = _receipt_counts(run_dir)
    plan_calls = int(plan_call.get("calls") or 0)
    role_budget = (summary or {}).get("budget") or {}
    total_calls = int(summary.get("total_calls") or receipts["total"]) + plan_calls
    meta = {
        "stage": "phase8_p3",
        "arm": "full",
        "scene_id": scene_id,
        "started_at": stamped,
        "wall_seconds": round(wall_s, 2),
        "run_dir": str(run_dir),
        "scene_input": str(scene_dir),
        "runtime_input": str(runtime_input),
        "p2_dir": str(p2_dir),
        "plan_call": {key: plan_call.get(key) for key in (
            "model", "calls", "usage", "ok", "n_objects", "timestamp")},
        "budget_config": {
            "coordinator": role_budget,
            "config_path": str(config_path),
        },
        "calls": {
            "plan_call": plan_calls,
            "agent_receipts": receipts["total"],
            "by_role": receipts["by_role"],
            "summary_total_calls": summary.get("total_calls"),
            "combined_calls_including_plan": total_calls,
        },
        "max_rounds": int(max_rounds),
        "frame_check": bool(frame_check),
        "scene_report_passed": bool((summary.get("scene_report") or {}).get("passed")),
        "coordinator_summary": str(run_dir / "summary.json"),
        "status": "completed",
    }
    _write_json(run_dir / "paper_benchmark.json", meta)
    return meta


# --------------------------------------------------------------------------
# mechanical 4-arm derivation
# --------------------------------------------------------------------------

def _measurement_initial_pose(object_dir: Path) -> dict[str, Any]:
    from p2s.mcp_server.backend import RealBackend

    pose = RealBackend._initial_pose(object_dir)
    if pose is None:
        return {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
    return pose


def _link_or_copy(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        os.symlink(src.resolve(), dst, target_is_directory=True)
    else:
        try:
            os.symlink(src.resolve(), dst)
        except OSError:
            shutil.copy2(src, dst)


def derive_arm(full_run_dir: Path, arm: str) -> dict[str, Any]:
    """Derive one ablation arm mechanically from full-arm artifacts."""
    from p2s.mcp_server.backend import RealBackend
    from p2s.physics_export.export import export_asset
    from p2s.physics_export.validate import validate_asset
    from p2s.scene.assembly import export_scene
    from p2s.scene.phase8_arms import ARMS

    if arm not in ARMS or arm == "full":
        raise ValueError(f"derive_arm expects one of w_o_fitting/w_o_repair/w_o_both, got {arm!r}")
    settings = dict(ARMS[arm])
    full_run_dir = Path(full_run_dir)
    arm_dir = full_run_dir / "derived" / arm
    if arm_dir.exists():
        shutil.rmtree(arm_dir)
    (arm_dir / "scene").mkdir(parents=True, exist_ok=True)
    for name in ("plan.json", "free_objects.json"):
        src = full_run_dir / "scene" / name
        if src.exists():
            shutil.copy2(src, arm_dir / "scene" / name)

    backend = RealBackend()
    objects_root = full_run_dir / "objects"
    object_records: list[dict[str, Any]] = []
    started = time.monotonic()
    if objects_root.is_dir():
        for src_obj in sorted(p for p in objects_root.iterdir() if p.is_dir()):
            object_id = src_obj.name
            dst_obj = arm_dir / "objects" / object_id
            dst_obj.mkdir(parents=True, exist_ok=True)
            record: dict[str, Any] = {"object_id": object_id,
                                      "fit_pose": bool(settings["fit_pose"]),
                                      "watertight_repair": bool(settings["watertight_repair"])}
            program = src_obj / "program.py"
            if not program.exists():
                for marker in ("unmeasured.json", "object.json"):
                    if (src_obj / marker).exists():
                        shutil.copy2(src_obj / marker, dst_obj / marker)
                record["status"] = "no_program"
                object_records.append(record)
                continue
            for name in ("facts.json", "object.json", "cameras.json"):
                if (src_obj / name).exists():
                    shutil.copy2(src_obj / name, dst_obj / name)
            for name in ("evidence", "observations"):
                src_sub = src_obj / name
                if src_sub.is_dir():
                    _link_or_copy(src_sub, dst_obj / name)
            # Program source: pre-fit authored source for w/o fitting.
            source_program = program
            if not settings["fit_pose"]:
                prefit = src_obj / "program_prefit.py"
                if prefit.exists():
                    source_program = prefit
                    record["program_source"] = "program_prefit.py"
                else:
                    record["program_source"] = "program.py (no prefit snapshot)"
            else:
                record["program_source"] = "program.py"
            shutil.copy2(source_program, dst_obj / "program.py")
            # Pose / fit payload.
            if settings["fit_pose"] and (src_obj / "fit.json").exists():
                shutil.copy2(src_obj / "fit.json", dst_obj / "fit.json")
                record["fit_source"] = "full_arm_fit.json"
            else:
                initial_pose = _measurement_initial_pose(dst_obj)
                payload = {
                    "pose": initial_pose,
                    "parameters": {},
                    "admitted": True,
                    "kept_initial": True,
                    "source": "phase8_arm_no_fitting_measurement_initial",
                }
                (dst_obj / "fit.json").write_text(
                    json.dumps(payload, indent=2) + "\n", encoding="utf-8")
                record["fit_source"] = "measurement_initial_pose"
            # Deterministic rebuild (fresh unrepaired meshes from program).
            try:
                backend.build(dst_obj)
                export_asset(dst_obj, repair=bool(settings["watertight_repair"]))
                report = validate_asset(dst_obj)
                record["status"] = "exported"
                record["physics_passed"] = bool(report.get("passed"))
                record["export_findings"] = len(report.get("findings") or [])
            except Exception as exc:
                record["status"] = "build_or_export_failed"
                record["error"] = f"{type(exc).__name__}: {exc}"
            object_records.append(record)
    wall_s = time.monotonic() - started
    try:
        scene_report = export_scene(arm_dir)
        scene_summary = {
            "ok": True,
            "passed": bool(scene_report.get("passed")),
            "n_objects": scene_report.get("n_objects"),
            "scan": {key: (scene_report.get("scan") or {}).get(key) for key in (
                "ppen_percent", "ppen_percent_declared", "ppen_percent_no_exempt",
                "checked_pairs", "total_pairs", "max_penetration_m")},
        }
    except Exception as exc:
        scene_summary = {"ok": False,
                         "error": f"{type(exc).__name__}: {exc}"}
    meta = {
        "stage": "phase8_p3",
        "arm": arm,
        "derived_from": str(full_run_dir),
        "settings": settings,
        "penetration_repair": False,
        "derivation_wall_seconds": round(wall_s, 2),
        "objects": object_records,
        "scene": scene_summary,
        "model_calls": 0,
    }
    _write_json(arm_dir / "derive_summary.json", meta)
    return meta


def derive_all_arms(full_run_dir: Path) -> dict[str, Any]:
    results = {}
    for arm in ("w_o_fitting", "w_o_repair", "w_o_both"):
        results[arm] = derive_arm(full_run_dir, arm)
    _write_json(Path(full_run_dir) / "derived" / "derivation_summary.json", results)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    full = sub.add_parser("full", help="run the full arm through the Agent pipeline")
    full.add_argument("--scene-id", required=True)
    full.add_argument("--scene-dir", default=None)
    full.add_argument("--p2-dir", default=None)
    full.add_argument("--run-root", default=str(DEFAULT_RUN_ROOT))
    full.add_argument("--run-dir", default=None)
    full.add_argument("--max-rounds", type=int, default=3)
    full.add_argument("--agents-config", default=str(DEFAULT_AGENTS_CONFIG))
    full.add_argument("--coordinator-max-calls", type=int, default=None)
    full.add_argument("--coordinator-finish-reserve", type=int, default=None)
    full.add_argument("--coordinator-wall-s", type=float, default=None)
    full.add_argument("--object-max-calls", type=int, default=None)
    full.add_argument("--object-finish-reserve", type=int, default=None)
    full.add_argument("--object-wall-s", type=float, default=None)
    full.add_argument("--no-frame-check", action="store_true")
    full.add_argument("--force", action="store_true")
    full.add_argument("--min-rounds", type=int, default=1)
    full.add_argument("--deep-mode", action="store_true")
    full.add_argument("--critic-max-objects", type=int, default=3)
    full.add_argument("--resume", action="store_true")

    derive = sub.add_parser("derive", help="mechanically derive the other 3 arms")
    derive.add_argument("--run-dir", required=True)

    args = parser.parse_args(argv)
    if args.command == "full":
        scene_id = args.scene_id
        scene_dir = Path(args.scene_dir or (DEFAULT_SCENE_ROOT / scene_id))
        p2_dir = Path(args.p2_dir or (DEFAULT_P2_ROOT / scene_id))
        run_dir = Path(args.run_dir or (Path(args.run_root) / scene_id))
        overrides = {}
        for key, value in (
                ("coordinator_max_calls", args.coordinator_max_calls),
                ("coordinator_finish_reserve", args.coordinator_finish_reserve),
                ("coordinator_wall_s", args.coordinator_wall_s),
                ("object_max_calls", args.object_max_calls),
                ("object_finish_reserve", args.object_finish_reserve),
                ("object_wall_s", args.object_wall_s)):
            if value is not None:
                overrides[key] = value
        meta = run_full_arm(
            scene_id, scene_dir=scene_dir, p2_dir=p2_dir, run_dir=run_dir,
            max_rounds=args.max_rounds,
            agents_config=Path(args.agents_config),
            config_overrides=overrides or None,
            frame_check=not args.no_frame_check, force=args.force,
            min_rounds=args.min_rounds, deep_mode=args.deep_mode,
            critic_max_objects=args.critic_max_objects, resume=args.resume)
        print(json.dumps(meta, indent=2, ensure_ascii=False, default=str))
        return 0
    if args.command == "derive":
        results = derive_all_arms(Path(args.run_dir))
        print(json.dumps({arm: {
            "objects_exported": sum(1 for o in item["objects"]
                                    if o.get("status") == "exported"),
            "objects_total": len(item["objects"]),
            "scene": item["scene"],
            "derivation_wall_seconds": item["derivation_wall_seconds"],
        } for arm, item in results.items()}, indent=2, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
