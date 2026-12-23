#!/usr/bin/env python3
"""Phase 9 P2: joint repair evaluation (F3 two-state judgment + F3② OCD check).

For each scene:
  * run ``p2s.scene.joint_repair.repair_scene`` on the P1 run -> runs_p9/p2;
  * evaluate before (P1) and after (P2) with the paper metric stack on the
    same estimated cameras / GT frame (evaluation-side only):
      - P-Pen rest + full state-union penetrating object counts and intra-
        object self-intersection object counts (E.6, manifold3d);
      - placement Obj@25% / Pair@10cm / OCD (OCD before vs after is F3②, an
        evaluation-side check; the run-time repair only used GT-free signals);
  * verify anti-trust-drop: identical delivered object ids before/after.

Aggregates F3 gates from configs/gate_p9.yaml:
  ① scenes with union penetrating objects <=1 >= 8/9;
  ② OCD after <= OCD before (evaluation-side);
  ③ scenes with zero intra-object self-intersection objects >= 8/9;
  ④ P-Pen rest median <=10%, union pair-count P-Pen <=3.81%;
  negative-sample false repair = 0.

    tools/run.sh python tools/phase9/joint_repair_eval.py
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import yaml

os.environ.setdefault("MUJOCO_GL", "egl")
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


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _ppen_union(xml: Path) -> dict[str, Any]:
    from p2s.metrics.ppen_paper import evaluate_scene

    res = evaluate_scene(xml, state_mode="all")
    rest = res.get("rest") or {}
    total_pairs = int(rest.get("total_link_pairs") or 0)
    union_pairs = int(res.get("penetrating_pair_count_any") or 0)
    intra_objects = set()
    intra_pairs = []
    for entry in res.get("penetrating_pairs_any") or []:
        oa = str(entry.get("link_a", "")).split("::", 1)[0]
        ob = str(entry.get("link_b", "")).split("::", 1)[0]
        if oa and oa == ob:
            intra_objects.add(oa)
            intra_pairs.append({"object": oa,
                                "link_a": entry.get("link_a"),
                                "link_b": entry.get("link_b"),
                                "d": entry.get("d"), "state": entry.get("state")})
    return {
        "rest_ppen_percent": res.get("ppen_percent"),
        "union_ppen_percent": (100.0 * union_pairs / total_pairs
                               if total_pairs else None),
        "union_penetrating_link_pairs": union_pairs,
        "total_link_pairs": total_pairs,
        "penetrating_objects_any": res.get("penetrating_objects_any") or [],
        "n_penetrating_objects_any": len(res.get("penetrating_objects_any") or []),
        "intra_object_objects": sorted(intra_objects),
        "n_intra_object_objects": len(intra_objects),
        "intra_object_pairs": intra_pairs,
    }


def _placement(run_dir: Path, scene: str, scene_root: Path, p2_root: Path,
               out_path: Path) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import evaluate_run

    result = evaluate_run(run_dir, scene_id=scene,
                          scene_dir=scene_root / scene,
                          p2_dir=p2_root / scene,
                          gt_dir=scene_root / "_gt" / scene,
                          arm="p2", state_mode="rest", out=out_path)
    return {
        "obj_at_25": (result.get("placement") or {}).get("obj_at_25"),
        "pair_at_10cm": (result.get("placement") or {}).get("pair_at_10cm"),
        "ocd_cm": (result.get("placement") or {}).get("ocd_cm"),
        "closed_primary": (result.get("closed") or {}).get("primary_percent"),
        "errors": result.get("errors"),
    }


def _delivered_objects(run_dir: Path) -> list[str]:
    return sorted(p.name for p in (run_dir / "objects").iterdir()
                  if p.is_dir() and (p / "object.xml").exists())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p9/p1")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p9/p2")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--repair-only", action="store_true")
    parser.add_argument("--eval-only", action="store_true")
    parser.add_argument("--gate-config", default=str(ROOT / "configs" / "gate_p9.yaml"))
    args = parser.parse_args(argv)

    from p2s.scene.joint_repair import repair_scene

    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    src_root = Path(args.src_root)
    out_root = Path(args.out_root)
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    rows = []
    for scene in scenes:
        src = src_root / scene
        out = out_root / scene
        if not (src / "scene" / "scene.xml").exists():
            rows.append({"scene_id": scene, "error": "missing source scene.xml"})
            continue
        started = time.monotonic()
        if not args.eval_only:
            ledger = repair_scene(src, out)
            print(f"[p2] {scene}: repair moves={ledger['n_moves']} "
                  f"unresolved={ledger['n_unresolved']} "
                  f"ppen {ledger['before']['ppen_percent']}->"
                  f"{ledger['after']['ppen_percent']} "
                  f"objects {ledger['before']['n_penetrating_objects']}->"
                  f"{ledger['after']['n_penetrating_objects']}", flush=True)
        else:
            ledger = json.loads((out / "joint_repair_ledger.json").read_text(encoding="utf-8"))
        if args.repair_only:
            rows.append({"scene_id": scene, "repair": ledger,
                         "wall_seconds": round(time.monotonic() - started, 2)})
            continue
        before_union = _ppen_union(src / "scene" / "scene.xml")
        after_union = _ppen_union(out / "scene" / "scene.xml")
        before_place = _placement(src, scene, scene_root, p2_root,
                                  out / "evaluation" / "metrics_before.json")
        after_place = _placement(out, scene, scene_root, p2_root,
                                 out / "evaluation" / "metrics_after.json")
        before_ids = _delivered_objects(src)
        after_ids = _delivered_objects(out)
        # Negative-sample check: every moved object was in a before penetrating
        # pair (no unnecessary repair of healthy objects).
        before_objects = set(before_union["penetrating_objects_any"])
        moved_objects = {m.get("object_id") for m in ledger.get("moves", [])
                         if m.get("type") == "cross_object_translation"}
        unpenetrating_moves = sorted(moved_objects - before_objects)
        row = {
            "scene_id": scene,
            "before_union": before_union,
            "after_union": after_union,
            "before_placement": before_place,
            "after_placement": after_place,
            "delivered_objects_before": before_ids,
            "delivered_objects_after": after_ids,
            "objects_preserved": before_ids == after_ids,
            "repair": {
                "n_moves": ledger.get("n_moves"),
                "n_unresolved": ledger.get("n_unresolved"),
                "moves": ledger.get("moves"),
                "unresolved": ledger.get("unresolved"),
                "remeasure_triggered": ledger.get("remeasure_triggered"),
                "sweep_repairs": ledger.get("sweep_repairs"),
                "n_sweep_repairs": ledger.get("n_sweep_repairs"),
                "before_ppen_rest": ledger.get("before", {}).get("ppen_percent"),
                "after_ppen_rest": ledger.get("after", {}).get("ppen_percent"),
            },
            "negative_sample_false_repair": len(unpenetrating_moves),
            "unpenetrating_moves": unpenetrating_moves,
            "wall_seconds": round(time.monotonic() - started, 2),
        }
        rows.append(row)
        print(f"[p2-eval] {scene}: union_objects {before_union['n_penetrating_objects_any']}"
              f"->{after_union['n_penetrating_objects_any']} "
              f"intra_objects {before_union['n_intra_object_objects']}"
              f"->{after_union['n_intra_object_objects']} "
              f"ocd {before_place.get('ocd_cm')}->{after_place.get('ocd_cm')} "
              f"preserved={row['objects_preserved']} "
              f"neg_false={row['negative_sample_false_repair']}", flush=True)

    if args.repair_only:
        _write(out_root / "repair_only_summary.json",
               {"scenes": rows, "stage": "phase9_p2_repair_only"})
        return 0

    valid = [r for r in rows if "after_union" in r]
    cfg = yaml.safe_load(Path(args.gate_config).read_text(encoding="utf-8"))
    g = cfg["F3"]["gates"]
    scenes_le1 = sum(1 for r in valid
                     if r["after_union"]["n_penetrating_objects_any"] <= 1)
    zero_intra = sum(1 for r in valid
                     if r["after_union"]["n_intra_object_objects"] == 0)
    ocd_before = [r["before_placement"]["ocd_cm"] for r in valid
                  if r["before_placement"].get("ocd_cm") is not None]
    ocd_after = [r["after_placement"]["ocd_cm"] for r in valid
                 if r["after_placement"].get("ocd_cm") is not None]
    ocd_mean_before = statistics.mean(ocd_before) if ocd_before else None
    ocd_mean_after = statistics.mean(ocd_after) if ocd_after else None
    ocd_not_rise = bool(
        len(ocd_before) == len(scenes) and len(ocd_after) == len(scenes)
        and ocd_mean_after <= ocd_mean_before + 1e-9)
    rest_ppen = [r["after_union"]["rest_ppen_percent"] for r in valid
                 if r["after_union"].get("rest_ppen_percent") is not None]
    union_ppen = [r["after_union"]["union_ppen_percent"] for r in valid
                  if r["after_union"].get("union_ppen_percent") is not None]
    rest_median = statistics.median(rest_ppen) if len(rest_ppen) == len(scenes) else None
    union_median = statistics.median(union_ppen) if len(union_ppen) == len(scenes) else None
    false_repair = sum(r["negative_sample_false_repair"] for r in valid)
    preserved_all = all(r["objects_preserved"] for r in valid)
    f3_hard = bool(
        len(valid) == len(scenes) and scenes_le1 >= g["scenes_with_union_penetrating_objects_le_1"]["hard_min"]
        and ocd_not_rise
        and zero_intra >= g["scenes_with_zero_intra_object_self_intersection"]["hard_min"]
        and rest_median is not None and rest_median <= g["ppen_rest_median_percent"]["hard_max"]
        and union_median is not None and union_median <= g["ppen_union_pair_count_percent"]["hard_max"]
        and false_repair == 0 and preserved_all)
    summary = {
        "stage": "phase9_p2",
        "src_root": str(src_root),
        "out_root": str(out_root),
        "scenes": rows,
        "scenes_with_union_penetrating_objects_le_1": scenes_le1,
        "scenes_with_zero_intra_object_self_intersection": zero_intra,
        "ocd_mean_before_cm": ocd_mean_before,
        "ocd_mean_after_cm": ocd_mean_after,
        "ocd_not_rise_after_repair": ocd_not_rise,
        "ppen_rest_median_percent": rest_median,
        "ppen_union_pair_count_percent": union_median,
        "negative_sample_false_repair": false_repair,
        "objects_preserved_all_scenes": preserved_all,
        "F3_hard_pass": f3_hard,
        "F3_gates": g,
    }
    _write(out_root / "joint_repair_summary.json", summary)
    print(f"[p2-eval] le1={scenes_le1}/9 zero_intra={zero_intra}/9 "
          f"ocd {ocd_mean_before}->{ocd_mean_after} rest_med={rest_median} "
          f"union_med={union_median} F3_hard={f3_hard}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
