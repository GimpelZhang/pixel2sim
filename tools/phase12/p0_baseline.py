#!/usr/bin/env python3
"""Phase 12 P0: freeze the matched-set ID lists, migration matrix and baseline.

The Phase 12 plan freezes ONE baseline (Phase 11 terminal, commit f937b85) and
ONE comparison set: the 57 matched GT objects / 58 matched GT neighbor pairs of
Phase 11 P0/P1 (``runs_p11/p1/placement_residual_post.json``; baseline source
runs_p11/p0 + p1).  Any assignment change — including the Phase 11 P3 -> Phase
12 migration — must be reported as a migration matrix.

Writes ``/mnt/E/pixel2sim/runs_p12/p0/matched_set_frozen.json`` with:

* canonical sorted lists of frozen object IDs (scene_id, gt_id) and pair IDs
  (scene_id, [a, b]) plus their canonical sha256;
* full GT denominators (90 objects / 134 neighbor pairs);
* the P11 P3 -> P12 (P1 frozen set) migration matrix;
* the frozen baseline numbers with their source files/runs.

    python3 tools/phase12/p0_baseline.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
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
DEFAULT_P11 = Path("/mnt/E/pixel2sim/runs_p11")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p12/p0/matched_set_frozen.json")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _extract_ids(residual: dict[str, Any]) -> tuple[list[dict[str, Any]],
                                                   list[dict[str, Any]]]:
    objs: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    for scene in residual.get("scenes") or []:
        sid = str(scene.get("scene_id"))
        for obj in scene.get("objects") or []:
            if obj.get("matched"):
                objs.append({"scene_id": sid, "gt_id": str(obj.get("gt_id")),
                             "components": [str(c) for c in
                                            (obj.get("components") or [])]})
        for pair in scene.get("pairs") or []:
            ps = sorted(str(p) for p in (pair.get("pair") or []))
            if len(ps) == 2:
                pairs.append({"scene_id": sid, "pair": ps})
    objs.sort(key=lambda r: (r["scene_id"], r["gt_id"]))
    pairs.sort(key=lambda r: (r["scene_id"], r["pair"]))
    return objs, pairs


def _canonical_sha(payload: Any) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _key_obj(row: dict[str, Any]) -> tuple[str, str]:
    return (row["scene_id"], row["gt_id"])


def _key_pair(row: dict[str, Any]) -> tuple[str, tuple[str, str]]:
    return (row["scene_id"], tuple(row["pair"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p11-root", default=str(DEFAULT_P11))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    p11 = Path(args.p11_root)
    p1_res = _read(p11 / "p1" / "placement_residual_post.json")
    p3_res = _read(p11 / "p3" / "placement_residual_post.json")
    p0_measure = _read(p11 / "p0" / "measure_precision.json")
    p0_pairs = _read(p11 / "p0" / "pair_offset_baseline.json")
    p1_summary = _read(p11 / "p1" / "placement_summary.json")
    p2_summary = _read(p11 / "p2" / "appearance_closure_summary.json")
    p4_summary = _read(p11 / "p4" / "real_photos_v7_summary.json")
    p5_summary = _read(p11 / "p5" / "partnet_artic_summary.json")
    if not p1_res.get("scenes"):
        raise SystemExit(f"missing Phase 11 P1 residual: {p11}/p1/placement_residual_post.json")

    objs, pairs = _extract_ids(p1_res)
    p3_objs, p3_pairs = _extract_ids(p3_res)

    obj_keys = {_key_obj(r) for r in objs}
    p3_obj_keys = {_key_obj(r) for r in p3_objs}
    pair_keys = {_key_pair(r) for r in pairs}
    p3_pair_keys = {_key_pair(r) for r in p3_pairs}

    migration = {
        "from": "P11 P3 layout_optimize run (runs_p11/p3)",
        "to": "P12 frozen comparison set (P11 P1 = runs_p11/p1)",
        "p11_p3_objects": len(p3_objs),
        "p11_p3_pairs": len(p3_pairs),
        "p12_objects": len(objs),
        "p12_pairs": len(pairs),
        "lost_objects": [{"scene_id": s, "gt_id": g}
                         for s, g in sorted(p3_obj_keys - obj_keys)],
        "gained_objects": [{"scene_id": s, "gt_id": g}
                           for s, g in sorted(obj_keys - p3_obj_keys)],
        "lost_pairs": [{"scene_id": s, "pair": list(p)}
                       for s, p in sorted(p3_pair_keys - pair_keys)],
        "gained_pairs": [{"scene_id": s, "pair": list(p)}
                         for s, p in sorted(pair_keys - p3_pair_keys)],
        "note": ("P11 P3 (55 objects / 52 pairs; OCD 81.82 cm, adjacency median "
                 "1.229 m) is a NON-same-set reference only; it enters no "
                 "same-set comparison. Migration is counted against the frozen "
                 "P12 set and disclosed."),
    }

    # plan share (per-object |meas|/(|meas|+|asm|), scene mean, 9-scene mean)
    scene_means: list[float] = []
    for scene in p1_res.get("scenes") or []:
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
    share_plan = float(sum(scene_means) / len(scene_means)) if scene_means else None
    agg_delivered = (p1_res.get("aggregate") or {}).get("delivered") or {}

    payload = {
        "stage": "phase12_p0_matched_set_and_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline_source_commit": "f937b85",
        "baseline_runs_root": str(p11),
        "instrument": {"assignment_primary": "semantic_v2",
                       "alignment_primary": "umeyama"},
        "frozen_set": {
            "source": "runs_p11/p0 + runs_p11/p1/placement_residual_post.json",
            "source_file": str(p11 / "p1" / "placement_residual_post.json"),
            "objects_count": len(objs),
            "pairs_count": len(pairs),
            "gt_objects_full": int(sum(len(s.get("objects") or [])
                                       for s in p1_res.get("scenes") or [])),
            "gt_objects_full_expected": 90,
            "gt_pairs_full": int(p0_pairs.get("gt_pairs_total") or 0),
            "gt_pairs_full_expected": 134,
            "objects_sha256": _canonical_sha(objs),
            "pairs_sha256": _canonical_sha(pairs),
        },
        "objects": objs,
        "pairs": pairs,
        "migration_matrix_p11_p3_to_p12": migration,
        "baseline": {
            "obj_at_25": agg_delivered.get("obj_at_25"),
            "pair_at_10cm": agg_delivered.get("pair_at_10cm"),
            "ocd_cm": agg_delivered.get("ocd_cm"),
            "measurement_residual_share": share_plan,
            "measurement_residual_share_legacy_mean_norm": (
                (p1_res.get("aggregate") or {}).get("error_shares_by_mean_norm")
                or {}).get("measurement"),
            "adjacency_pair_offset_median_m": (
                p0_pairs.get("matched_pair_offset_error_median_m")),
            "scene_dinov3_clean": p2_summary.get("scene_dinov3"),
            "material_delta_e_synth": p2_summary.get("material_delta_e_synth"),
            "closed_coverage_fixed_denominator_percent": p2_summary.get(
                "closed_coverage_fixed_denominator_percent"),
            "structure_area_ratio": p2_summary.get("structure_area_ratio"),
            "ycb_c5_passed": p4_summary.get("ycb_c5_passed"),
            "ycb_executability_percent": p4_summary.get("executability_percent"),
            "material_delta_e_real": p4_summary.get("material_delta_e_real"),
            "plan_stability_pipeline_jaccard": p4_summary.get(
                "plan_stability_jaccard"),
            "plan_stability_bare_llm_jaccard_mean": p4_summary.get(
                "plan_stability_raw_llm_jaccard_ids_mean"),
            "plan_stability_bare_llm_jaccard_range": p4_summary.get(
                "plan_stability_raw_llm_jaccard_ids_range"),
            "range_iou_mean": p5_summary.get("range_iou_mean"),
        },
        "sources": {
            "p0_measure_precision": str(p11 / "p0" / "measure_precision.json"),
            "p0_pair_offset_baseline": str(p11 / "p0" / "pair_offset_baseline.json"),
            "p1_placement_summary": str(p11 / "p1" / "placement_summary.json"),
            "p2_appearance_closure_summary": str(
                p11 / "p2" / "appearance_closure_summary.json"),
            "p4_real_photos_v7_summary": str(
                p11 / "p4" / "real_photos_v7_summary.json"),
            "p5_partnet_artic_summary": str(
                p11 / "p5" / "partnet_artic_summary.json"),
            "p11_board_objects_total": p0_measure.get("matched_objects_total"),
            "p11_summary_ocd_cm": p1_summary.get("ocd_cm"),
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({
        "objects_count": len(objs), "pairs_count": len(pairs),
        "gt_objects_full": payload["frozen_set"]["gt_objects_full"],
        "gt_pairs_full": payload["frozen_set"]["gt_pairs_full"],
        "objects_sha256": payload["frozen_set"]["objects_sha256"],
        "pairs_sha256": payload["frozen_set"]["pairs_sha256"],
        "migration_lost_objects": len(migration["lost_objects"]),
        "migration_lost_pairs": len(migration["lost_pairs"]),
        "baseline": payload["baseline"],
    }, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
