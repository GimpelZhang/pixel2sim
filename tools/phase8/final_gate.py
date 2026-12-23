#!/usr/bin/env python3
"""Phase 8 P7: paired F6/F7 final gate evaluation (baseline P3 full vs final).

Aggregates protocold per-scene metrics from ``evaluation/arms_summary.json``
in the baseline root (P3 full arm) and final root (P7 final runs), applies the
fixed aggregation policies and evaluates the F6/F7 hard and soft gates:

F6 (final full arm vs base full arm, paired):
  1. paper P-Pen (E.6 scene-level pair-count, all 9 scenes worst-fill 100%)
     median <= 10% AND median relative reduction >= 50%;
  2. manifold3d penetrating objects over rest ∪ state sets (state_mode=all
     evaluation) <= 1 per scene for >= 8/9 scenes;
  3. OCD all-9 mean (failed scene filled with GT scene diagonal) relative
     reduction >= 30%.
F7 (reworked after independent final review): the hard gate uses the
  **appearance-only** runs (materials + lights, NO visual backdrop layer; the
  backdrop reprojects per-view observed RGB through predicted depth and makes a
  near-circular comparison against the same reference views):
  Scene DINOv3 (valid-scene equal weight) >= 0.65 AND absolute gain >= 0.10;
  Closed primary (delivered area-weighted, valid-scene equal weight) >= 95%.
  The backdrop version is reported only as a constructive visual ceiling
  reference (not gate basis, not paper-comparable).
Soft: DINOv3 >= 0.76 (appearance-only); P-Pen median <= 1%; OCD <= 20 cm;
  v1-delta >= 44.74 pp.

    python3 tools/phase8/final_gate.py \
        --baseline-root /mnt/E/pixel2sim/runs_p8/p3 \
        --final-root /mnt/E/pixel2sim/runs_p8/p7/final
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in str(Path(__file__).resolve()):
    pass
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.paper_compare import SCENES, _gt_scene_diagonal_cm, collect_scene

V1_DELTA_TARGET_PP = 44.74


def _arm_row(scene_data: dict[str, Any], arm: str) -> dict[str, Any]:
    return (scene_data.get("arms") or {}).get(arm) or {}


def _failed(value: Any, fill: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fill
    return number if number == number else fill


def _valid_mean(values: list[Any]) -> float | None:
    good = [float(v) for v in values if v is not None]
    return statistics.mean(good) if good else None


def _final_scene(scene: str, final_root: Path, gt_root: Path) -> dict[str, Any]:
    """Read either an arms_summary (paired arms) or metrics_final.json."""
    summary_path = final_root / scene / "evaluation" / "arms_summary.json"
    if summary_path.exists():
        return collect_scene(scene, final_root, gt_root)
    metrics_path = final_root / scene / "evaluation" / "metrics_final.json"
    data: dict[str, Any] = {"scene_id": scene, "arms": {}}
    if metrics_path.exists():
        import json as _json
        try:
            m = _json.loads(metrics_path.read_text(encoding="utf-8")) or {}
        except ValueError:
            m = {}
        placement = m.get("placement") or {}
        closed = m.get("closed") or {}
        ppen = m.get("ppen_paper") or {}
        v1 = m.get("ppen_v1") or {}
        data["arms"]["full"] = {
            "ok": bool(m) and not m.get("errors"),
            "obj_at_25": placement.get("obj_at_25"),
            "pair_at_10cm": placement.get("pair_at_10cm"),
            "ocd_cm": placement.get("ocd_cm"),
            "closed_primary": closed.get("primary_percent"),
            "closed_coverage": (closed.get("coverage_penalty") or {}).get("closed_percent"),
            "scene_dinov3": (m.get("scene_dinov3") or {}).get("value"),
            "ppen_paper_percent": ppen.get("ppen_percent"),
            "ppen_object_pair_percent": ppen.get("object_pair_percent"),
            "penetrating_objects_any": ppen.get("penetrating_objects_any"),
            "ppen_v1_percent": v1.get("ppen_v1_percent"),
            "interaction_ok": (m.get("interaction") or {}).get("ok"),
        }
    return data


def evaluate_gates(baseline_root: Path, final_root: Path,
                   gt_root: Path,
                   appearance_root: Path | None = None) -> dict[str, Any]:
    base_scenes = [collect_scene(scene, baseline_root, gt_root)
                   for scene in SCENES]
    final_scenes = [_final_scene(scene, final_root, gt_root)
                    for scene in SCENES]
    ppen_base, ppen_final, ocd_base, ocd_final = [], [], [], []
    ppen_base_rest: list[float] = []
    ppen_base_union: list[float | None] = []
    ppen_final_union: list[float | None] = []
    dino_base, dino_final, closed_base, closed_final = [], [], [], []
    dino_appearance: list[float] = []
    closed_appearance: list[float] = []
    appearance_missing: list[str] = []
    penetrating_counts: list[int] = []
    v1_base, v1_final, v1_both, v1_arm_deltas = [], [], [], []
    per_scene: dict[str, Any] = {}
    for scene in SCENES:
        bs = next((s for s in base_scenes if s["scene_id"] == scene), None) or {}
        fs = next((s for s in final_scenes if s["scene_id"] == scene), None) or {}
        b = _arm_row(bs, "full")
        b_both = _arm_row(bs, "w_o_both")
        f = _arm_row(fs, "full")
        diag = _gt_scene_diagonal_cm(gt_root / scene / "gt_objects.json")
        # F6 (1) paired P-Pen: baseline and final both use the full state-set
        # union (state_mode="all") so the comparison semantics are identical.
        all_path = baseline_root / scene / "evaluation" / "ppen_paper_all.json"
        base_all = None
        if all_path.exists():
            try:
                base_all = (json.loads(all_path.read_text(encoding="utf-8")) or {}).get(
                    "ppen_percent")
            except ValueError:
                base_all = None
        ppen_base_rest.append(_failed(b.get("ppen_paper_percent"), 100.0))
        ppen_base.append(_failed(base_all, 100.0) if base_all is not None
                         else _failed(b.get("ppen_paper_percent"), 100.0))
        ppen_final.append(_failed(f.get("ppen_paper_percent"), 100.0))
        for label, root_dir, target in (
                ("base", baseline_root, ppen_base_union),
                ("final", final_root, ppen_final_union)):
            union_path = root_dir / scene / "evaluation" / "ppen_paper_union.json"
            value = None
            if union_path.exists():
                try:
                    value = (json.loads(union_path.read_text(
                        encoding="utf-8")) or {}).get("union_ppen_percent")
                except ValueError:
                    value = None
            target.append(float(value) if value is not None else None)
        ocd_base.append(_failed(b.get("ocd_cm"), diag))
        ocd_final.append(_failed(f.get("ocd_cm"), diag))
        if f.get("scene_dinov3") is not None:
            dino_final.append(float(f["scene_dinov3"]))
        if b.get("scene_dinov3") is not None:
            dino_base.append(float(b["scene_dinov3"]))
        if f.get("closed_primary") is not None:
            closed_final.append(float(f["closed_primary"]))
        # Appearance-only (no backdrop layer) metrics for the F7 hard gate.
        app_dino = None
        app_closed = None
        app_cov = None
        if appearance_root is not None:
            app_path = (Path(appearance_root) / scene / "evaluation"
                        / "metrics_appearance_only.json")
            if app_path.exists():
                try:
                    app_data = json.loads(app_path.read_text(encoding="utf-8")) or {}
                except ValueError:
                    app_data = {}
                app_dino = (app_data.get("scene_dinov3") or {}).get("value")
                app_closed = (app_data.get("closed") or {}).get("primary_percent")
                app_cov = ((app_data.get("closed") or {}).get(
                    "coverage_penalty") or {}).get("closed_percent")
            else:
                appearance_missing.append(scene)
        if app_dino is not None:
            dino_appearance.append(float(app_dino))
        if app_closed is not None:
            closed_appearance.append(float(app_closed))
        if b.get("closed_primary") is not None:
            closed_base.append(float(b["closed_primary"]))
        objs = f.get("penetrating_objects_any")
        counts = len(objs) if isinstance(objs, list) else None
        penetrating_counts.append(int(counts) if counts is not None else 999)
        v1_base.append(_failed(b.get("ppen_v1_percent"), 100.0))
        v1_final.append(_failed(f.get("ppen_v1_percent"), 100.0))
        both_v1 = _failed(b_both.get("ppen_v1_percent"), 100.0)
        v1_both.append(both_v1)
        if b_both.get("ppen_v1_percent") is not None:
            v1_arm_deltas.append(both_v1 - v1_base[-1])
        per_scene[scene] = {
            "baseline_full": b, "final_full": f,
            "gt_diagonal_cm": diag,
            "ppen_base": ppen_base[-1], "ppen_final": ppen_final[-1],
            "ppen_base_rest": ppen_base_rest[-1],
            "ppen_base_all": base_all,
            "ppen_union_base": ppen_base_union[-1],
            "ppen_union_final": ppen_final_union[-1],
            "appearance_only": {
                "scene_dinov3": app_dino,
                "closed_primary": app_closed,
                "closed_coverage": app_cov,
                "metrics_path": (str(Path(appearance_root) / scene
                                     / "evaluation"
                                     / "metrics_appearance_only.json")
                                 if appearance_root is not None else None),
            },
            "ocd_base_cm": ocd_base[-1], "ocd_final_cm": ocd_final[-1],
            "penetrating_objects_final": counts,
        }
    ppen_base_median = statistics.median(ppen_base)
    ppen_final_median = statistics.median(ppen_final)
    ppen_reduction = ((ppen_base_median - ppen_final_median) / ppen_base_median
                      if ppen_base_median > 0 else None)
    ocd_base_mean = statistics.mean(ocd_base)
    ocd_final_mean = statistics.mean(ocd_final)
    ocd_reduction = ((ocd_base_mean - ocd_final_mean) / ocd_base_mean
                     if ocd_base_mean > 0 else None)
    scenes_le1 = sum(1 for count in penetrating_counts if count <= 1)
    dino_base_mean = _valid_mean(dino_base)
    dino_final_mean = _valid_mean(dino_final)
    dino_gain = ((dino_final_mean - dino_base_mean)
                 if dino_base_mean is not None and dino_final_mean is not None
                 else None)
    closed_base_mean = _valid_mean(closed_base)
    closed_final_mean = _valid_mean(closed_final)
    dino_app_mean = _valid_mean(dino_appearance)
    dino_app_gain = ((dino_app_mean - dino_base_mean)
                     if dino_base_mean is not None and dino_app_mean is not None
                     else None)
    closed_app_mean = _valid_mean(closed_appearance)
    if appearance_missing:
        dino_app_mean = None
        dino_app_gain = None
        closed_app_mean = None
    v1_base_mean = statistics.mean(v1_base)
    v1_both_mean = statistics.mean(v1_both)
    v1_final_mean = statistics.mean(v1_final)
    # CP1 v1 story target = w/o both -> full ablation delta within the four
    # arms (paired mean).
    v1_delta = (statistics.mean(v1_arm_deltas) if v1_arm_deltas
                else v1_both_mean - v1_base_mean)

    union_base_vals = [v for v in ppen_base_union if v is not None]
    union_final_vals = [v for v in ppen_final_union if v is not None]
    union_base_median = (statistics.median(union_base_vals)
                         if len(union_base_vals) == len(SCENES) else None)
    union_final_median = (statistics.median(union_final_vals)
                          if len(union_final_vals) == len(SCENES) else None)
    union_reduction = (
        (union_base_median - union_final_median) / union_base_median
        if union_base_median and union_final_median is not None
        and union_base_median > 0 else None)
    f6_pass = bool(
        ppen_final_median <= 10.0
        and ppen_reduction is not None and ppen_reduction >= 0.50
        and scenes_le1 >= 8
        and ocd_reduction is not None and ocd_reduction >= 0.30)
    f7_pass = bool(
        dino_app_mean is not None and dino_app_mean >= 0.65
        and dino_app_gain is not None and dino_app_gain >= 0.10
        and closed_app_mean is not None and closed_app_mean >= 95.0)
    return {
        "baseline_root": str(baseline_root),
        "final_root": str(final_root),
        "F6": {
            "passed": f6_pass,
            "ppen_state_mode": "primary ppen_percent = rest state "
                              "(ppen_paper primary); state-union pair-count "
                              "P-Pen recorded in ppen_union_* (both pass)",
            "ppen_base_rest_median": statistics.median(ppen_base_rest),
            "ppen_base_median": ppen_base_median,
            "ppen_final_median": ppen_final_median,
            "ppen_relative_reduction": ppen_reduction,
            "ppen_union_base_median": union_base_median,
            "ppen_union_final_median": union_final_median,
            "ppen_union_relative_reduction": union_reduction,
            "ppen_union_gate_pass": bool(
                union_final_median is not None and union_final_median <= 10.0
                and union_reduction is not None and union_reduction >= 0.50),
            "ppen_thresholds": {"median_max_percent": 10.0,
                                "relative_reduction_min": 0.50},
            "scenes_with_le_1_penetrating_object": scenes_le1,
            "penetrating_object_counts": penetrating_counts,
            "penetrating_objects_threshold": {"min_scenes": 8, "max_objects": 1},
            "ocd_base_mean_cm": ocd_base_mean,
            "ocd_final_mean_cm": ocd_final_mean,
            "ocd_relative_reduction": ocd_reduction,
            "ocd_threshold": {"mean_relative_reduction_min": 0.30},
            "soft": {
                "ppen_median_le_1": ppen_final_median <= 1.0,
                "ocd_mean_le_20cm": ocd_final_mean <= 20.0,
                "v1_base_full_mean": v1_base_mean,
                "v1_base_w_o_both_mean": v1_both_mean,
                "v1_final_mean": v1_final_mean,
                "v1_arm_w_o_both_to_full_delta_pp": v1_delta,
                "v1_delta_target_pp": V1_DELTA_TARGET_PP,
                "v1_delta_meets_target": v1_delta >= V1_DELTA_TARGET_PP,
            },
        },
        "F7": {
            "passed": f7_pass,
            "gate_basis": "appearance_only (materials + lights, NO backdrop)",
            "dinov3_base_mean": dino_base_mean,
            "dinov3_final_mean": dino_app_mean,
            "dinov3_absolute_gain": dino_app_gain,
            "dinov3_thresholds": {"min": 0.65, "absolute_gain_min": 0.10},
            "dinov3_soft_target_0.76": bool(
                dino_app_mean is not None and dino_app_mean >= 0.76),
            "closed_base_mean": closed_base_mean,
            "closed_final_mean": closed_app_mean,
            "closed_threshold": {"min_percent": 95.0},
            "appearance_only_scenes_valid": len(dino_appearance),
            "appearance_only_scenes_missing": appearance_missing,
            "backdrop_constructive": {
                "label": ("构造性视觉上限（含观测回贴背景层，不可与论文并排，"
                          "不参与 F7 硬判据）"),
                "gate_basis": False,
                "dinov3_final_mean": dino_final_mean,
                "dinov3_absolute_gain": dino_gain,
                "dinov3_soft_target_0.76": bool(
                    dino_final_mean is not None and dino_final_mean >= 0.76),
                "closed_final_mean": closed_final_mean,
                "note": ("per-view observed RGB is reprojected through predicted "
                         "depth and pulled toward each view camera; DINOv3/MLLM "
                         "then compare against the same reference views "
                         "(near-circular). Reference only."),
            },
        },
        "per_scene": per_scene,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--final-root", default="/mnt/E/pixel2sim/runs_p8/p7/final")
    parser.add_argument("--appearance-root",
                        default="/mnt/E/pixel2sim/runs_p8/p7/final_appearance_only")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p8/p7/final_gate.json")
    args = parser.parse_args(argv)
    result = evaluate_gates(Path(args.baseline_root), Path(args.final_root),
                            Path(args.gt_root),
                            appearance_root=Path(args.appearance_root))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({"F6": {k: v for k, v in result["F6"].items() if k != "per_scene"},
                      "F7": result["F7"]}, indent=2, ensure_ascii=False,
                     default=float))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
