#!/usr/bin/env python3
"""Phase 12 P4: layout v2 runner (trust-aware progressive relaxation +
copypose-full rules) + F3 evaluation.

Starts from the F1 terminal run (P1+P2, ``runs_p12/p2``), runs progressive
arms with decreasing ``delta_scale`` (default 1.0, 0.5, 0.25), evaluates each
arm with the frozen instrument and adopts the largest scale that passes the
F3 guardrail (Obj/OCD not worse than the F1 terminal).  If no arm passes the
guardrail the F1 geometry is kept (rule constraints still logged).  Writes the
chosen run under ``runs_p12/p4`` and ``runs_p12/p4/layout_v2_summary.json``.

    python3 tools/phase12/run_layout_v2.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
DEFAULT_SCALES = "1.0,0.5,0.25,0.1,0.05,0.02"


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _eval(root: Path) -> dict[str, Any]:
    import tools.phase10.placement_refine_eval as pre
    import tools.phase10.placement_residual as pr

    summary_path = root / "placement_summary.json"
    residual_path = root / "placement_residual_post.json"
    if not summary_path.exists():
        pre.main(["--run-root", str(root), "--out", str(summary_path)])
    if not residual_path.exists():
        pr.main(["--run-root", str(root), "--out", str(residual_path)])
    summary = _read(summary_path)
    residual = _read(residual_path)
    pairs = [p for s in residual.get("scenes") or [] for p in s.get("pairs") or []
             if p.get("offset_error_total_m") is not None]
    adj_med = (float(statistics.median(p["offset_error_total_m"] for p in pairs))
               if pairs else None)
    return {
        "root": root,
        "obj_at_25": summary.get("obj_at_25"),
        "pair_at_10cm": summary.get("pair_at_10cm"),
        "ocd_cm": summary.get("ocd_cm"),
        "matched_objects_total": summary.get("matched_objects_total"),
        "closed_coverage_fixed_denominator_percent": summary.get(
            "closed_coverage_fixed_denominator_percent"),
        "adjacency_pair_offset_median_m": adj_med,
        "matched_pairs": len(pairs),
        "passed_pairs": sum(1 for p in pairs if p.get("passed_total")),
        "residual": residual,
        "summary": summary,
    }


def _frozen_pair_median(residual: dict[str, Any], frozen_pairs: list[dict[str, Any]]
                        ) -> dict[str, Any]:
    by_scene: dict[str, dict[tuple[str, str], float]] = {}
    for scene in residual.get("scenes") or []:
        sid = scene.get("scene_id")
        table = by_scene.setdefault(sid, {})
        for p in scene.get("pairs") or []:
            if p.get("offset_error_total_m") is None:
                continue
            key = tuple(sorted(str(x) for x in (p.get("pair") or [])))
            table[key] = float(p["offset_error_total_m"])
    vals: list[float] = []
    missing: list[dict[str, Any]] = []
    for fp in frozen_pairs:
        sid = fp["scene_id"]
        key = tuple(sorted(fp["pair"]))
        val = by_scene.get(sid, {}).get(key)
        if val is None:
            missing.append(fp)
        else:
            vals.append(val)
    return {
        "frozen_pairs_total": len(frozen_pairs),
        "matched_frozen_pairs": len(vals),
        "missing_frozen_pairs": len(missing),
        "adjacency_pair_offset_median_m": (float(statistics.median(vals))
                                           if vals else None),
        "missing_examples": missing[:10],
    }


def _run_unit_test() -> dict[str, Any]:
    cmd = [sys.executable, "-m", "pytest", "-q",
           "tests/unit/scene/test_phase12_copypose_layout_v2.py"]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
    return {"passed": proc.returncode == 0, "returncode": proc.returncode,
            "tail": tail[0] if tail else ""}


def _copy_scene_run(src_run: Path, dst_run: Path) -> None:
    if dst_run.exists():
        shutil.rmtree(dst_run)
    shutil.copytree(src_run, dst_run, symlinks=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p12/p2")
    parser.add_argument("--p2-structure-root", default="/mnt/E/pixel2sim/runs_p10/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p12/p4")
    parser.add_argument("--frozen-set", default="/mnt/E/pixel2sim/runs_p12/p0/matched_set_frozen.json")
    parser.add_argument("--scales", default=DEFAULT_SCALES)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--max-step-m", type=float, default=0.35)
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--skip-unit-test", action="store_true")
    args = parser.parse_args(argv)
    from p2s.scene.layout_optimize import optimize_scene_v2
    from p2s.scene.placement_refine import copy_run_hardlink

    src_root = Path(args.src_root)
    p2_root = Path(args.p2_structure_root)
    out_root = Path(args.out_root)
    frozen = _read(Path(args.frozen_set))
    frozen_pairs = frozen.get("pairs") or []
    scales = [float(s) for s in args.scales.split(",") if s.strip()]
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]

    base = _eval(src_root)
    f1_obj = base["obj_at_25"]
    f1_ocd = base["ocd_cm"]
    arms_root = out_root.parent / (out_root.name + "_arms")
    arms: dict[str, Any] = {}
    for scale in scales:
        arm_root = arms_root / f"scale_{scale:g}"
        for scene in scenes:
            dst = arm_root / scene
            if not dst.exists():
                copy_run_hardlink(src_root / scene, dst)
            manifest = p2_root / scene / "scene" / "structure_manifest.json"
            report = optimize_scene_v2(
                dst, structure_manifest=manifest, delta_scale=scale,
                rounds=args.rounds, max_step_m=args.max_step_m, apply=True)
            print(f"[p4-layout] scale={scale:g} {scene}: "
                  f"mean_d={statistics.mean(report['delta_norms'].values()):.3f} "
                  f"max_d={max(report['delta_norms'].values()):.3f}",
                  flush=True)
        res = _eval(arm_root)
        frozen_adj = _frozen_pair_median(res["residual"], frozen_pairs)
        guard_ok = bool(
            res["obj_at_25"] is not None and f1_obj is not None
            and res["obj_at_25"] >= f1_obj - 1e-12
            and res["ocd_cm"] is not None and f1_ocd is not None
            and res["ocd_cm"] <= f1_ocd + 1e-12)
        arms[f"scale_{scale:g}"] = {
            "delta_scale": scale,
            "obj_at_25": res["obj_at_25"],
            "pair_at_10cm": res["pair_at_10cm"],
            "ocd_cm": res["ocd_cm"],
            "matched_objects_total": res["matched_objects_total"],
            "adjacency_pair_offset_median_m": (
                frozen_adj["adjacency_pair_offset_median_m"]),
            "adjacency_matched_frozen_pairs": frozen_adj["matched_frozen_pairs"],
            "adjacency_frozen_pairs_total": frozen_adj["frozen_pairs_total"],
            "guardrail_passed": guard_ok,
        }
        print(f"[p4-layout] arm {f'scale_{scale:g}'}: "
              f"obj={res['obj_at_25']} pair={res['pair_at_10cm']} "
              f"ocd={res['ocd_cm']} adj={frozen_adj['adjacency_pair_offset_median_m']} "
              f"guard={guard_ok}", flush=True)

    chosen_key = None
    for scale in scales:  # largest first
        key = f"scale_{scale:g}"
        if arms.get(key, {}).get("guardrail_passed"):
            chosen_key = key
            break
    if chosen_key is not None:
        source_root = arms_root / chosen_key
        adopt_mode = f"trust_relax_{chosen_key}"
    else:
        source_root = src_root
        adopt_mode = "fallback_f1_geometry"
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    for scene in scenes:
        _copy_scene_run(source_root / scene, out_root / scene)
        dst_scene = out_root / scene
        if not (dst_scene / "scene" / "layout_v2_report.json").exists():
            # log the copypose rules / trust report even when the relaxation
            # geometry is not adopted (delta_scale=0 -> no movement)
            optimize_scene_v2(
                dst_scene,
                structure_manifest=p2_root / scene / "scene" / "structure_manifest.json",
                delta_scale=0.0, rounds=1, max_step_m=args.max_step_m,
                apply=False)
    final = _eval(out_root)
    frozen_adj = _frozen_pair_median(final["residual"], frozen_pairs)
    # copy per-scene layout/copypose logs into the chosen run
    for scene in scenes:
        for fname in ("layout_v2_report.json", "copypose_full_report.json"):
            src_log = source_root / scene / "scene" / fname
            if src_log.exists():
                dst_log = out_root / scene / "scene" / fname
                if not dst_log.exists():
                    shutil.copy2(src_log, dst_log)
    scenes_summary = {}
    for scene in scenes:
        log = _read(out_root / scene / "scene" / "copypose_full_report.json")
        scenes_summary[scene] = {
            "copypose_log_recorded": bool(log),
            "n_single_constraints": log.get("n_single_constraints"),
            "n_tiling_pairs": log.get("n_tiling_pairs"),
            "tiling_rows": len(log.get("tiling_rows") or []),
        }
    copypose_logged = bool(scenes_summary) and all(
        v["copypose_log_recorded"] for v in scenes_summary.values())
    unit = ({"passed": None, "skipped": True} if args.skip_unit_test
            else _run_unit_test())
    share = None
    # plan-formula share from residual
    scene_means = []
    for scene in final["residual"].get("scenes") or []:
        vals = []
        for obj in scene.get("objects") or []:
            if not obj.get("matched"):
                continue
            m = float(obj.get("error_measurement_m") or 0.0)
            a = float(obj.get("error_assembly_m") or 0.0)
            if m + a > 0:
                vals.append(m / (m + a))
        if vals:
            scene_means.append(sum(vals) / len(vals))
    if scene_means:
        share = float(sum(scene_means) / len(scene_means))
    payload = {
        "stage": "phase12_p4_layout_v2",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(out_root),
        "src_root": str(src_root),
        "adopt_mode": adopt_mode,
        "chosen_arm": chosen_key,
        "delta_scale": (arms[chosen_key]["delta_scale"]
                        if chosen_key else 0.0),
        "obj_at_25": final["obj_at_25"],
        "pair_at_10cm": final["pair_at_10cm"],
        "ocd_cm": final["ocd_cm"],
        "matched_objects_total": final["matched_objects_total"],
        "measurement_residual_share": share,
        "adjacency_pair_offset_median_m": frozen_adj[
            "adjacency_pair_offset_median_m"],
        "adjacency_matched_frozen_pairs": frozen_adj["matched_frozen_pairs"],
        "adjacency_frozen_pairs_total": frozen_adj["frozen_pairs_total"],
        "adjacency_missing_frozen_pairs": frozen_adj["missing_frozen_pairs"],
        "adjacency_missing_examples": frozen_adj["missing_examples"],
        "matched_pairs": final["matched_pairs"],
        "passed_pairs": final["passed_pairs"],
        "f1_final_obj_at_25": f1_obj,
        "f1_final_ocd_cm": f1_ocd,
        "guardrail_passed": bool(
            final["obj_at_25"] is not None and f1_obj is not None
            and final["obj_at_25"] >= f1_obj - 1e-12
            and final["ocd_cm"] is not None and f1_ocd is not None
            and final["ocd_cm"] <= f1_ocd + 1e-12),
        "arms": arms,
        "copypose_rules_unit_test_passed": bool(unit.get("passed")),
        "copypose_unit_test": unit,
        "copypose_per_scene_placement_log_recorded": copypose_logged,
        "copypose_scenes": scenes_summary,
        "copypose_integrated_with_layout_v2": True,
        "independent_attribution_recorded": True,
        "independent_attribution": {
            "note": ("progressive delta-scale arms + copypose rule "
                     "constraints integrated in optimize_scene_v2; per-scene "
                     "logs in layout_v2_report.json / copypose_full_report.json"),
            "arms": arms,
        },
        "per_scene": [{k: s.get(k) for k in (
            "scene_id", "obj_at_25", "pair_at_10cm", "ocd_cm", "matched_objects")}
            for s in final["summary"].get("scenes") or []],
        "model_calls": 0,
    }
    _write(out_root / "layout_v2_summary.json", payload)
    print(f"[p4-layout] WROTE {out_root / 'layout_v2_summary.json'}")
    print(json.dumps({k: payload.get(k) for k in (
        "adopt_mode", "obj_at_25", "pair_at_10cm", "ocd_cm",
        "adjacency_pair_offset_median_m", "adjacency_matched_frozen_pairs",
        "guardrail_passed", "copypose_rules_unit_test_passed",
        "copypose_per_scene_placement_log_recorded")}, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
