#!/usr/bin/env python3
"""Phase 17: two-state mechanism arm evaluator (F1/F2a/F2b/F3).

Design (plan v2):
  * OFF arm = ``runs_p16/base_arm`` (combined P15 terminal base arm; 9 scenes);
  * ON arm = hardlink copy of the OFF arm + deterministic mechanism rerun from
    stored runtime evidence / facts / fit artifacts (P1/P2a/P2b zero model
    calls; P3b Object Author calls <=250);
  * OFF-arm fresh reproduction: all 9 non-DINO metrics exact delta=0 vs the
    frozen baseline; DINOv3 reproduces 0.6613691568 within B8 tolerance 1e-3;
    failure stops the run (det_guard; never silently swap the baseline);
  * per-arm runtime cameras + per-arm Umeyama alignment (off and on never
    share a mapping matrix); GT never enters the runtime;
  * five-metric guardrail: Obj, Pair, fixed-denominator coverage, OCD, DINOv3
    measured on the candidate arm (fail-closed), against the off-arm measured
    baseline, plus the absolute DINOv3 floor on both arms.

    python3 tools/phase17/mechanism_eval.py off-repro
    python3 tools/phase17/mechanism_eval.py eval --arm-root <dir> --arm-tag <tag>
    python3 tools/phase17/mechanism_eval.py build --mechanism p1_identity_binding
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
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
RUNS_P17 = DATA_ROOT / "runs_p17"
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
SCENE_ROOT = DATA_ROOT / "scenes_p8"
GT_ROOT = SCENE_ROOT / "_gt"
FROZEN_SET = RUNS_P17 / "p0" / "matched_set_frozen.json"
COMPOSITES = RUNS_P17 / "p0" / "gt_composites_frozen.json"

BASELINE = {
    "obj_at_25_full": 0.34444444444444444,
    "obj_at_25_same_set": 0.5263157894736842,
    "pair_at_10cm_full": 0.05759123805100816,
    "pair_at_10cm_same_set": 0.10344827586206896,
    "ocd_cm_full": 79.29250922750487,
    "ocd_cm_same_set": 81.7817580348386,
    "adjacency_pair_offset_median_m": 1.2898217212280234,
    "measurement_residual_share": 0.8192703268828632,
    "closed_coverage_fixed_denominator_percent": 47.912415341920315,
    "delivered_arm_dinov3": 0.6584620916108925,
}
ABSOLUTE_FLOOR_DINOV3 = 0.6584620916108925
DINO_REPRO_BASELINE = 0.661369156758015
TWO_STATE_BASELINE = dict(BASELINE)
TWO_STATE_BASELINE["delivered_arm_dinov3"] = DINO_REPRO_BASELINE
GUARDRAIL_METRICS = (
    "obj_at_25_full", "pair_at_10cm_full",
    "closed_coverage_fixed_denominator_percent", "ocd_cm_full",
    "delivered_arm_dinov3",
)
NON_DINO_METRICS = (
    "obj_at_25_full", "obj_at_25_same_set", "pair_at_10cm_full",
    "pair_at_10cm_same_set", "ocd_cm_full", "ocd_cm_same_set",
    "adjacency_pair_offset_median_m", "measurement_residual_share",
    "closed_coverage_fixed_denominator_percent",
)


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


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def arm_cameras_path(arm_root: Path, scene: str,
                     mechanism: str | None = None) -> Path:
    arm_root = Path(arm_root)
    candidates = []
    if mechanism:
        candidates.append(arm_root / scene / "runtime_input" /
                          f"estimated_cameras.{mechanism}.json")
    candidates += [
        arm_root / scene / "runtime_input" / "estimated_cameras.json",
        arm_root / scene / "runtime_input" / "cameras.json",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return P2_ROOT / scene / "runtime_input" / "cameras.json"


def alignment_for_arm(scene: str, arm_root: Path, arm_tag: str,
                      mechanism: str | None = None,
                      *, cache_root: Path | None = None) -> dict[str, Any]:
    cache_dir = (Path(cache_root) if cache_root
                 else RUNS_P17 / "alignment_cache") / arm_tag
    cache = cache_dir / f"{scene}__umeyama.json"
    if cache.exists():
        return _read(cache)
    from tools.phase8.gap_closure_eval import scene_similarity_alignment
    cameras_path = arm_cameras_path(Path(arm_root), scene, mechanism)
    alignment = scene_similarity_alignment(
        cameras_path, GT_ROOT / scene / "cameras.json")
    alignment["_cameras_source"] = str(cameras_path)
    alignment["_arm_tag"] = arm_tag
    _write(cache, alignment)
    return alignment


def measure_arm_dinov3(arm_root: Path, arm_tag: str,
                       mechanism: str | None = None,
                       *, reuse: bool = True,
                       out_root: Path | None = None) -> dict[str, Any]:
    """Measure Scene DINOv3 on the candidate arm with the arm's own cameras."""
    arm_root = Path(arm_root)
    cache = (Path(out_root) if out_root else RUNS_P17 / "dinov3_cache") / \
        f"delivered_arm_dinov3.{arm_tag}.json"
    if reuse and cache.exists():
        cached = _read(cache)
        if cached.get("scene_dinov3") is not None:
            return cached
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3

    vals: list[float] = []
    rows: dict[str, Any] = {}
    errors: list[str] = []
    for scene in SCENES:
        cameras = arm_cameras_path(arm_root, scene, mechanism)
        print(f"[dinov3] {arm_tag} {scene}: measuring", flush=True)
        try:
            if out_root is not None:
                out_dir = Path(out_root) / "eval_out" / scene / \
                    f"rgb16_{arm_tag}"
            else:
                out_dir = arm_root / scene / "evaluation" / f"rgb16_{arm_tag}"
            res = evaluate_scene_dinov3(
                SCENE_ROOT / scene, arm_root / scene,
                cameras_path=cameras, out_dir=out_dir)
            val = res.get("scene_dinov3")
        except Exception as exc:
            val = None
            res = {"errors": [f"{type(exc).__name__}: {exc}"]}
        if val is None:
            errors.append(f"{scene}: {res.get('errors')}")
            rows[scene] = {"scene_dinov3": None,
                           "errors": res.get("errors")}
            continue
        vals.append(float(val))
        rows[scene] = {"scene_dinov3": float(val), "cameras": str(cameras)}
        print(f"[dinov3] {arm_tag} {scene}: {float(val):.6f}", flush=True)
    mean = (sum(vals) / len(vals)) if len(vals) == len(SCENES) else None
    payload = {
        "stage": "phase17_delivered_arm_dinov3",
        "arm_tag": arm_tag, "arm_root": str(arm_root),
        "mechanism": mechanism,
        "scene_dinov3": mean,
        "per_scene": rows,
        "errors": errors,
        "note": ("measured on the candidate arm itself with the arm's own "
                 "runtime cameras; missing -> None (fail-closed)"),
    }
    _write(cache, payload)
    return payload


def _metrics_from_agg(agg: dict[str, Any]) -> dict[str, Any]:
    return {
        "obj_at_25_full": agg["full_column"]["obj_at_25"],
        "obj_at_25_same_set": agg["same_set_column"]["obj_at_25"],
        "pair_at_10cm_full": agg["full_column"]["pair_at_10cm"],
        "pair_at_10cm_same_set": agg["same_set_column"]["pair_at_10cm"],
        "ocd_cm_full": agg["full_column"]["ocd_cm"],
        "ocd_cm_same_set": agg["same_set_column"]["ocd_cm"],
        "adjacency_pair_offset_median_m":
            agg["same_set_column"]["adjacency_pair_offset_median_m"],
        "measurement_residual_share": agg["measurement_residual_share"],
        "closed_coverage_fixed_denominator_percent":
            agg["closed_coverage_fixed_denominator_percent"],
    }


def eval_arm_root(arm_root: Path, arm_tag: str, *,
                  mechanism: str | None = None,
                  measure_dinov3: bool = True,
                  out_path: Path | None = None,
                  scenes: Sequence[str] | None = None,
                  dinov3_out_root: Path | None = None,
                  ) -> dict[str, Any]:
    from tools.phase14.entity_eval import aggregate_rows
    from tools.phase16.mechanism_eval import eval_scene_with_alignment

    frozen_raw = _read(FROZEN_SET)
    frozen = {"same_set": {"objects": frozen_raw.get("objects") or [],
                           "pairs": frozen_raw.get("pairs") or []}}
    composites = _read(COMPOSITES)
    scenes = list(scenes or SCENES)
    rows = []
    alignments = {}
    for scene in scenes:
        print(f"[eval] {arm_tag} {scene}: metrics", flush=True)
        alignment = alignment_for_arm(scene, Path(arm_root), arm_tag,
                                      mechanism)
        alignments[scene] = alignment.get("_cameras_source")
        rows.append(eval_scene_with_alignment(scene, Path(arm_root), frozen,
                                              composites, alignment))
    agg = aggregate_rows(rows)
    metrics = _metrics_from_agg(agg)
    dino_doc = None
    if measure_dinov3:
        dino_doc = measure_arm_dinov3(Path(arm_root), arm_tag, mechanism,
                                      out_root=dinov3_out_root)
        metrics["delivered_arm_dinov3"] = dino_doc.get("scene_dinov3")
    payload = {
        "stage": "phase17_arm_eval",
        "arm_tag": arm_tag,
        "arm_root": str(arm_root),
        "mechanism": mechanism,
        "generated_at": _now(),
        "alignment_camera_sources": alignments,
        "aggregate": agg,
        "metrics": metrics,
        "dinov3": dino_doc,
        "rows": rows,
    }
    if out_path is not None:
        _write(out_path, payload)
    return payload


def five_metric_guardrail(candidate: Mapping[str, Any],
                          baseline: Mapping[str, Any] = TWO_STATE_BASELINE,
                          *, eps: float = 1e-9) -> dict[str, Any]:
    from tools.phase17.final_gate import five_metric_guardrail as _g
    return _g(dict(candidate), dict(baseline), eps=eps)


def deltas_vs_baseline(metrics: Mapping[str, Any],
                       baseline: Mapping[str, Any] | None = None
                       ) -> dict[str, Any]:
    baseline = dict(baseline or TWO_STATE_BASELINE)
    out = {}
    for key in ("obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
                "measurement_residual_share",
                "closed_coverage_fixed_denominator_percent",
                "delivered_arm_dinov3"):
        value = metrics.get(key)
        base = baseline.get(key)
        out[key] = (float(value) - float(base)
                    if value is not None and base is not None else None)
    return out


def off_arm_reproduction(*, tolerance: float = 1.0e-3,
                         out_path: Path | None = None,
                         fresh: bool = True) -> dict[str, Any]:
    """Freshly re-measure the P16 terminal off arm (runs_p16/base_arm).

    Hard rules (plan §5):
      * reproduce all 9 non-DINO metrics exactly (delta=0);
      * DINOv3 reproduces 0.6613691568 within tolerance 1e-3 and >= floor.
    """
    arm_root = OFF_ARM
    tag = "p17_off_arm_repro"
    if fresh:
        cache_dir = RUNS_P17 / "alignment_cache" / tag
        if cache_dir.is_dir():
            for path in cache_dir.glob("*.json"):
                path.unlink()
        for cache in (
                RUNS_P17 / "dinov3_cache" / f"delivered_arm_dinov3.{tag}.json",
                RUNS_P17 / "p0" / "dinov3_out_repro"
                / f"delivered_arm_dinov3.{tag}.json"):
            if cache.exists():
                cache.unlink()
    from tools.phase17.symlink_guard import find_symlinks
    symlinks = find_symlinks(arm_root)
    manifest_doc = _read(RUNS_P17 / "p0" / "off_arm_manifest.json")
    repair_doc = _read(RUNS_P17 / "p0" / "off_arm_repair_report.json")
    ev = eval_arm_root(arm_root, tag, mechanism=None, measure_dinov3=True,
                       dinov3_out_root=RUNS_P17 / "p0" / "dinov3_out_repro")
    metrics = ev["metrics"]
    geometry_checks = {}
    geometry_failed = []
    for key in NON_DINO_METRICS:
        got = metrics.get(key)
        want = BASELINE.get(key)
        delta = (float(got) - float(want) if got is not None
                 and want is not None else None)
        ok = bool(delta is not None and abs(delta) <= 1e-12)
        geometry_checks[key] = {"got": got, "terminal": want,
                                "delta": delta, "exact_zero": ok}
        if not ok:
            geometry_failed.append(key)
    dino = metrics.get("delivered_arm_dinov3")
    dino_delta = (float(dino) - DINO_REPRO_BASELINE
                  if dino is not None else None)
    dino_repro_ok = bool(dino is not None
                         and abs(float(dino) - DINO_REPRO_BASELINE) <= tolerance)
    floor_ok = bool(dino is not None
                    and float(dino) >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    payload = {
        "stage": "phase17_p0_off_arm_reproduction_check",
        "generated_at": _now(),
        "off_arm": str(arm_root),
        "off_arm_kind": ("materialised combined P15 terminal base arm "
                         "(P16 terminal delivery arm; no P16 mechanism)"),
        "tolerance_b8": float(tolerance),
        "passed": bool(not geometry_failed and dino_repro_ok and floor_ok
                       and not symlinks),
        "geometry_all_exact_zero": not geometry_failed,
        "off_arm_symlink_count": len(symlinks),
        "off_arm_symlink_free": not symlinks,
        "off_arm_manifest_files": manifest_doc.get("n_files"),
        "off_arm_restoration_chain": {
            "incident": ("P16 P2 arm build wrote fitted-facts rebuilds "
                         "through symlinked meshes into "
                         "runs_p14/p1/arms/combination (33 objects / 294 "
                         "files); runs_p16/base_arm symlinked those meshes"),
            "incident_record": (
                "docs/corrections/2026-12-27-p16-symlink-writeback-incident.md"),
            "repair_record": "docs/phase17/p0_off_arm_repair.md",
            "repair_report": str(RUNS_P17 / "p0" / "off_arm_repair_report.json"),
            "manifest": str(RUNS_P17 / "p0" / "off_arm_manifest.json"),
            "candidate_arms": repair_doc.get("candidate_arms"),
            "repaired_objects": len(repair_doc.get("repaired_objects") or []),
            "alias_fixes": repair_doc.get("alias_fixes"),
            "off_arm_repaired": str(arm_root),
            "original_arms_untouched": [
                "/mnt/E/pixel2sim/runs_p16/base_arm",
                "/mnt/E/pixel2sim/runs_p14/p1/arms/combination"],
        },
        "geometry_failed_metrics": geometry_failed,
        "geometry_checks": geometry_checks,
        "dinov3": {
            "measured": dino,
            "expected_reproduction": DINO_REPRO_BASELINE,
            "delta": dino_delta,
            "tolerance_b8": float(tolerance),
            "reproduction_ok": dino_repro_ok,
            "hard_floor": ABSOLUTE_FLOOR_DINOV3,
            "floor_passed": floor_ok,
        },
        "two_state_baseline": dict(TWO_STATE_BASELINE),
        "metrics": metrics,
        "per_scene_dinov3": (ev.get("dinov3") or {}).get("per_scene"),
        "eval": ev,
    }
    out = Path(out_path) if out_path else (
        RUNS_P17 / "p0" / "off_arm_reproduction.json")
    _write(out, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_repro = sub.add_parser("off-repro")
    p_repro.add_argument("--tolerance", type=float, default=1.0e-3)
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("--arm-root", required=True)
    p_eval.add_argument("--arm-tag", required=True)
    p_eval.add_argument("--mechanism", default=None)
    p_eval.add_argument("--no-dinov3", action="store_true")
    p_eval.add_argument("--out", default=None)
    p_build = sub.add_parser("build")
    p_build.add_argument("--mechanism", required=True,
                         choices=["p1_identity_binding", "p2a_local_pose",
                                  "p2b_recorrespondence",
                                  "p3b_blender_native"])
    p_build.add_argument("--scenes", default=None)
    p_build.add_argument("--max-seconds", type=float, default=30.0)
    p_build.add_argument("--max-objects-per-scene", type=int, default=None)
    args = parser.parse_args(argv)
    if args.cmd == "off-repro":
        payload = off_arm_reproduction(tolerance=args.tolerance)
        print(json.dumps({k: payload[k] for k in (
            "passed", "geometry_all_exact_zero",
            "geometry_failed_metrics", "dinov3")}, indent=1))
        return 0 if payload["passed"] else 1
    if args.cmd == "eval":
        ev = eval_arm_root(Path(args.arm_root), args.arm_tag,
                           mechanism=args.mechanism,
                           measure_dinov3=not args.no_dinov3,
                           out_path=Path(args.out) if args.out else None)
        print(json.dumps({"arm_tag": args.arm_tag,
                          "metrics": ev["metrics"],
                          "guardrail": five_metric_guardrail(ev["metrics"])},
                         indent=1))
        return 0
    if args.cmd == "build":
        scenes = args.scenes.split(",") if args.scenes else None
        if args.mechanism == "p1_identity_binding":
            from tools.phase17.identity_arm import build_p1_arm
            build = build_p1_arm(scenes=scenes,
                                 max_seconds=args.max_seconds)
        elif args.mechanism == "p2a_local_pose":
            from tools.phase17.local_pose_arm import build_p2a_arm
            build = build_p2a_arm(scenes=scenes,
                                  max_seconds=args.max_seconds)
        elif args.mechanism == "p2b_recorrespondence":
            from tools.phase17.recorrespondence_arm import build_p2b_arm
            build = build_p2b_arm(scenes=scenes)
        else:
            from tools.phase17.blender_native_arm import build_p3b_arm
            build = build_p3b_arm(scenes=scenes)
        print(json.dumps({"mechanism": args.mechanism,
                          "dst_root": build.get("dst_root"),
                          "scenes": list((build.get("scenes") or {}).keys())},
                         indent=1, default=str))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
