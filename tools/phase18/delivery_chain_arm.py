#!/usr/bin/env python3
"""Phase 18 P2 conditional delivery-chain repair arm (off=base / on=repaired).

The Phase 18 P0 three-way diagnostic found 22 objects with
|measured - delivered| > 0.2 m (>= 10 -> conditional item enabled).  This
independent two-state arm keeps the base geometry and, for every object whose
measured facts centre disagrees with the delivered visual box centre by
> 0.2 m, shifts the delivered pose by (measured - delivered) so the delivered
centre matches the measured centre.  Appearance / structure layer preserved
via update_scene_object_poses.  Evaluated with the frozen five-metric
guardrail against the P17 terminal baseline.

    tools/run.sh python tools/phase18/delivery_chain_arm.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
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
THRESHOLD_M = 0.2


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", default=str(
        RUNS_P18 / "p2" / "arms" / "delivery_chain_repair"))
    args = parser.parse_args(argv)
    from p2s.scene.placement_refine import copy_run_hardlink
    from tools.phase16.arm_scene import update_scene_object_poses
    from tools.phase17.symlink_guard import (assert_no_symlinks, tree_digest)
    from tools.phase17.identity_arm import scan_gt_free
    from tools.phase8.gap_closure_eval import predicted_object_boxes
    from tools.phase17.mechanism_eval import (
        ABSOLUTE_FLOOR_DINOV3, TWO_STATE_BASELINE, deltas_vs_baseline,
        five_metric_guardrail)

    dst_root = Path(args.out_root)
    started = _now()
    scenes_summary: dict[str, Any] = {}
    ledger: dict[str, Any] = {}
    for scene in SCENES:
        src_scene = OFF_ARM / scene
        src_before = tree_digest(src_scene)
        dst_scene = dst_root / scene
        copy_run_hardlink(src_scene, dst_scene)
        assert_no_symlinks(dst_scene, label=f"delivery repair arm {scene}")
        raw_boxes = predicted_object_boxes(dst_scene / "scene" / "scene.xml")
        scene_ledger = {}
        for obj_dir in sorted(p for p in (dst_scene / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            facts = _read(obj_dir / "facts.json")
            bbox = facts.get("bbox") or {}
            measured = bbox.get("center")
            delivered = ((raw_boxes.get(oid) or {}).get("center"))
            if measured is None or delivered is None:
                scene_ledger[oid] = {"shifted": False,
                                     "reason": "missing_measured_or_delivered"}
                continue
            delta = np.asarray(measured, dtype=float) - np.asarray(
                delivered, dtype=float)
            dist = float(np.linalg.norm(delta))
            if dist <= THRESHOLD_M:
                scene_ledger[oid] = {"shifted": False,
                                     "delta_m": dist}
                continue
            fit_path = obj_dir / "fit.json"
            fit = _read(fit_path)
            pose = dict(fit.get("pose") or {})
            xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]),
                             dtype=float) + delta
            pose["xyz"] = xyz.tolist()
            fit["pose"] = pose
            fit.setdefault("placement_refine", {})[
                "phase18_delivery_chain_repair"] = {
                    "delta": delta.tolist(), "delta_m": dist,
                    "measured_center": list(measured),
                    "delivered_center_before": list(delivered)}
            _write(fit_path, fit)
            scene_ledger[oid] = {
                "shifted": True, "delta_m": dist,
                "delta": delta.tolist(), "measured_center": list(measured),
                "delivered_center_before": list(delivered)}
        update = update_scene_object_poses(dst_scene)
        n_shifted = sum(1 for v in scene_ledger.values() if v.get("shifted"))
        scene_summary = {
            "n_objects": len(scene_ledger),
            "n_shifted": n_shifted,
            "threshold_m": THRESHOLD_M,
            "pose_update": update,
            "source_unchanged": bool(tree_digest(src_scene) == src_before),
            "arm_symlink_free": True,
        }
        produced = [dst_scene / "scene" / "scene.xml"]
        produced += [dst_scene / "objects" / oid / "fit.json"
                     for oid in scene_ledger]
        scan = scan_gt_free(produced)
        scene_summary["gt_free_scan"] = scan
        scenes_summary[scene] = scene_summary
        ledger[scene] = scene_ledger
        print(f"[delivery-repair] {scene}: shifted {n_shifted}/"
              f"{len(scene_ledger)} gt_free={scan['verified']}",
              flush=True)
    assert_no_symlinks(dst_root, label="delivery repair arm root")
    src_ok = all(v["source_unchanged"] for v in scenes_summary.values())
    scan_ok = all(v["gt_free_scan"]["verified"]
                  for v in scenes_summary.values())
    build = {
        "stage": "phase18_p2_delivery_chain_arm_build",
        "generated_at": started,
        "src_root": str(OFF_ARM), "dst_root": str(dst_root),
        "threshold_m": THRESHOLD_M,
        "n_shifted_total": sum(v["n_shifted"]
                               for v in scenes_summary.values()),
        "scenes": scenes_summary,
        "arm_build_symlink_guard": {
            "all_arm_trees_symlink_free": True,
            "all_sources_unchanged": bool(src_ok),
            "passed": bool(src_ok)},
        "gt_free_verified": bool(scan_ok),
        "ledger": ledger,
    }
    _write(RUNS_P18 / "p2" / "delivery_chain_arm_build.json", build)

    # two-state evaluation (redirect caches into runs_p18)
    import tools.phase17.mechanism_eval as me
    me.RUNS_P17 = RUNS_P18
    ev_on = me.eval_arm_root(dst_root, "p18_p2_delivery_chain",
                             mechanism=None, measure_dinov3=True,
                             out_path=RUNS_P18 / "p2" /
                             "eval_delivery_chain_on.json",
                             dinov3_out_root=RUNS_P18 / "p2" / "dinov3_out")
    off_doc = _read(RUNS_P18 / "p0" / "off_arm_reproduction.json")
    off_metrics = dict(off_doc.get("metrics")
                       or dict(TWO_STATE_BASELINE))
    on_metrics = dict(ev_on.get("metrics") or {})
    guard = five_metric_guardrail(on_metrics, TWO_STATE_BASELINE)
    deltas = deltas_vs_baseline(on_metrics, TWO_STATE_BASELINE)
    floor_ok = bool(on_metrics.get("delivered_arm_dinov3") is not None
                    and float(on_metrics["delivered_arm_dinov3"])
                    >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    adopted = bool(guard["passed"] and floor_ok)
    obj_delta = deltas.get("obj_at_25_full")
    net_positive = bool(obj_delta is not None and float(obj_delta) > 1e-9)
    if adopted:
        inclusion = ("included_positive_net_increment" if net_positive
                     else "neutral_not_adopted")
    else:
        inclusion = "not_adopted_guardrail_rollback"
    summary = {
        "stage": "phase18_p2_delivery_chain_repair_summary",
        "generated_at": _now(),
        "implementation_flags": {
            "delivery_chain_repair_two_state": True,
            "threshold_0p2m": True,
            "appearance_layer_preserved": True,
        },
        "n_shifted_total": build["n_shifted_total"],
        "trigger": {"rule": "|measured-delivered|>0.2 m", "enabled": True},
        "two_state": {
            "off": {"metrics": off_metrics, "arm_root": str(OFF_ARM)},
            "on": {"metrics": on_metrics, "arm_root": str(dst_root),
                   "eval": str(RUNS_P18 / "p2" /
                               "eval_delivery_chain_on.json")},
        },
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "absolute_floor_dinov3": ABSOLUTE_FLOOR_DINOV3,
        "floor_passed_on_arm": floor_ok,
        "deltas_vs_baseline": deltas,
        "adopted": adopted,
        "delivery_arm_inclusion": inclusion,
        "neutral_not_adopted": bool(inclusion == "neutral_not_adopted"),
        "realized_not_adopted_disclosed": not adopted,
        "gt_free_verified": bool(scan_ok),
        "arm_build_symlink_guard": build["arm_build_symlink_guard"],
        "model_calls": 0,
    }
    _write(RUNS_P18 / "p2" / "delivery_chain_repair_summary.json", summary)
    print(json.dumps({
        "n_shifted": summary["n_shifted_total"],
        "guardrail_passed": summary["guardrail_passed"],
        "failed_metrics": guard["failed_metrics"],
        "adopted": adopted,
        "deltas": deltas,
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
