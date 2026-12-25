#!/usr/bin/env python3
"""Phase 13 P0: freeze the P12 same-set lists, GT composite demands and instrument hash.

The Phase 13 plan (protocol v1) freezes:

* **same-set comparison column** = the Phase 12 frozen 57 objects / 58 pairs
  (``runs_p12/p0/matched_set_frozen.json``), reused verbatim with hash check;
  full column = 90 GT objects / 134 GT neighbor pairs;
* **coverage denominator** = GT composite-entity demand: per-scene GT object
  list (id, category, center, bbox, surface area) + GT structure area demand
  (floor top / wall inner faces / counter footprint), machine-readable;
* **instrument hash**: implementation sha256 of the frozen evaluation
  instrument (semantic_v2 assignment + Umeyama alignment + placement metrics);
* **baseline numbers** = Phase 12 terminal values (``runs_p12/final_gate.json``),
  the single frozen baseline of this phase.

    tools/run.sh python tools/phase13/p0_baseline.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np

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
YCB_SCENES = ["000050", "000055", "000049", "000057", "000051"]
DEFAULT_P12 = Path("/mnt/E/pixel2sim/runs_p12")
DEFAULT_GT_ROOT = Path("/mnt/E/pixel2sim/scenes_p8/_gt")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p13/p0")
INSTRUMENT_SOURCES = [
    "tools/phase8/gap_closure_eval.py",
    "tools/phase8/eval_camera_quality.py",
    "src/p2s/metrics/placement.py",
    "src/p2s/metrics/aggregation.py",
]
P12_MATCHED_FILE_SHA256 = "1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41"
P12_OBJECTS_SHA256 = "b7041019d60161670e98d33c0d9ce0eb88106fad4a8b5dbadbc94fb7827b99ff"
P12_PAIRS_SHA256 = "88494ff4452871a1afc08d47b1e0bb9f9281ea0f6930cdccc280c6f3561886e5"


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_sha(payload: Any) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _box_area(lo: np.ndarray, hi: np.ndarray) -> float:
    size = np.maximum(hi - lo, 0.0)
    return float(2.0 * (size[0] * size[1] + size[0] * size[2]
                        + size[1] * size[2]))


def freeze_gt_composites(gt_root: Path) -> dict[str, Any]:
    from tools.phase10.room_structure_eval import gt_structure_demand

    scenes: dict[str, Any] = {}
    total_obj_area = 0.0
    total_struct_area = 0.0
    n_objects = 0
    for scene in SCENES:
        gt_dir = gt_root / scene
        gt = _read(gt_dir / "gt_objects.json")
        rows = []
        for row in gt.get("objects") or []:
            lo = np.asarray(row["bbox_min"], dtype=float)
            hi = np.asarray(row["bbox_max"], dtype=float)
            area = _box_area(lo, hi)
            total_obj_area += area
            n_objects += 1
            rows.append({
                "gt_id": str(row["id"]),
                "category": row.get("category"),
                "free": bool(row.get("free")),
                "center": [float(v) for v in row["center"]],
                "bbox_min": [float(v) for v in row["bbox_min"]],
                "bbox_max": [float(v) for v in row["bbox_max"]],
                "diagonal_m": float(np.linalg.norm(hi - lo)),
                "box_surface_area_m2": area,
            })
        demand = gt_structure_demand(gt_dir)
        total_struct_area += float(demand["total_area"])
        scenes[scene] = {
            "objects": rows,
            "n_objects": len(rows),
            "object_surface_area_m2": float(sum(r["box_surface_area_m2"] for r in rows)),
            "structure": {
                "floor_area_m2": float(demand["floor_area"]),
                "wall_area_m2": float(demand["wall_area"]),
                "counter_area_m2": float(demand["counter_area"]),
                "total_area_m2": float(demand["total_area"]),
            },
        }
    payload = {
        "stage": "phase13_p0_gt_composites_frozen",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "gt_root": str(gt_root),
        "scenes": scenes,
        "totals": {
            "n_objects": n_objects,
            "object_surface_area_m2": total_obj_area,
            "structure_area_m2": total_struct_area,
            "coverage_denominator_m2": total_obj_area + total_struct_area,
        },
        "note": (
            "GT composite-entity coverage demand per scene: GT objects (from "
            "scenes_p8/_gt/<scene>/gt_objects.json) + GT structure demand "
            "(floor top + wall inner faces + counter footprint union, "
            "gt_structure_demand). Coverage = sum_e min(passing closed "
            "delivered area matched to element e, GT element demand) / "
            "sum_e GT element demand; delivered-area-weighted never gates."),
    }
    payload["payload_sha256"] = _canonical_sha({
        "scenes": payload["scenes"], "totals": payload["totals"]})
    return payload


def instrument_hash() -> dict[str, Any]:
    files = {}
    for rel in INSTRUMENT_SOURCES:
        path = ROOT / rel
        files[rel] = _sha_file(path) if path.exists() else None
    combined = hashlib.sha256(
        json.dumps({"assignment": "semantic_v2", "alignment": "umeyama",
                    "files": files}, sort_keys=True, separators=(",", ":"))
        .encode("utf-8")).hexdigest()
    return {
        "stage": "phase13_p0_instrument_hash",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "assignment_primary": "semantic_v2",
        "alignment_primary": "umeyama",
        "frozen": True,
        "modules": {
            "assignment": "tools/phase8/gap_closure_eval.py::assign_predictions_to_gt",
            "alignment": "tools/phase8/eval_camera_quality.py::umeyama_similarity",
            "metrics": "src/p2s/metrics/placement.py",
            "aggregation": "src/p2s/metrics/aggregation.py",
        },
        "files": files,
        "combined_sha256": combined,
        "note": ("Instrument zero-switch: semantic_v2 assignment + Umeyama "
                 "alignment enforced for all Phase 13 metrics; any change "
                 "requires dual-column recomputation under the instrument "
                 "correction protocol."),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p12-root", default=str(DEFAULT_P12))
    parser.add_argument("--gt-root", default=str(DEFAULT_GT_ROOT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    p12 = Path(args.p12_root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. same-set frozen list: reuse Phase 12's 57 objects / 58 pairs verbatim.
    src_matched = p12 / "p0" / "matched_set_frozen.json"
    dst_matched = out / "matched_set_frozen.json"
    if not src_matched.exists():
        raise SystemExit(f"missing Phase 12 matched set: {src_matched}")
    sha = _sha_file(src_matched)
    if sha != P12_MATCHED_FILE_SHA256:
        raise SystemExit(
            f"matched set file hash mismatch: {sha} != {P12_MATCHED_FILE_SHA256}")
    matched = _read(src_matched)
    frozen = matched.get("frozen_set") or {}
    if frozen.get("objects_sha256") != P12_OBJECTS_SHA256 or \
            frozen.get("pairs_sha256") != P12_PAIRS_SHA256:
        raise SystemExit("matched set canonical object/pair hash mismatch")
    if not dst_matched.exists() or _sha_file(dst_matched) != sha:
        shutil.copyfile(src_matched, dst_matched)

    # 2. GT composite coverage demand.
    composites = freeze_gt_composites(Path(args.gt_root))
    _write(out / "gt_composites_frozen.json", composites)

    # 3. instrument implementation hash.
    instrument = instrument_hash()
    _write(out / "instrument_hash.json", instrument)

    # 4. frozen baseline record (Phase 12 final gate values).
    fg = _read(p12 / "final_gate.json")
    f1v = (fg.get("F1") or {}).get("values") or {}
    f2v = (fg.get("F2") or {}).get("values") or {}
    f3v = (fg.get("F3") or {}).get("values") or {}
    f4v = (fg.get("F4") or {}).get("values") or {}
    same = _read(p12 / "p7" / "same_set_columns.json")
    p12_term = (same.get("p12_p2_f1_terminal") or {}).get("same_set") or {}
    baseline = {
        "stage": "phase13_p0_baseline_frozen",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline_source_commit": "c220d29",
        "baseline_runs_root": str(p12),
        "instrument": {"assignment_primary": "semantic_v2",
                       "alignment_primary": "umeyama"},
        "obj_at_25": f1v.get("obj_at_25"),
        "pair_at_10cm": f1v.get("pair_at_10cm"),
        "ocd_cm": f1v.get("ocd_cm"),
        "measurement_residual_share": f1v.get("measurement_residual_share"),
        "measurement_residual_share_legacy_mean_norm": f1v.get(
            "measurement_residual_share_legacy_mean_norm"),
        "adjacency_pair_offset_median_m": f3v.get(
            "adjacency_pair_offset_median_m"),
        "adjacency_baseline_m": 1.3714480416264085,
        "scene_dinov3": f2v.get("scene_dinov3"),
        "material_delta_e_synth": f2v.get("material_delta_e_synth"),
        "closed_coverage_fixed_denominator_percent": f2v.get(
            "closed_coverage_fixed_denominator_percent"),
        "parts_scenes_with_rsi": f2v.get("parts_scenes_with_rsi"),
        "ycb_c5_passed": f4v.get("ycb_c5_passed"),
        "ycb_c5_pre_obb_passed": 1,
        "lighting_boundary_all_scenes_passed": f4v.get(
            "lighting_boundary_all_scenes_passed"),
        "material_delta_e_real": f4v.get("material_delta_e_real"),
        "plan_stability_pipeline_jaccard": f4v.get("plan_stability_jaccard"),
        "plan_stability_bare_llm_jaccard_mean": 0.352,
        "plan_stability_bare_llm_jaccard_range": [0.25, 0.50],
        "executability_percent": f4v.get("executability_percent"),
        "same_set_frozen_column": {
            "objects_total": p12_term.get("objects_total"),
            "objects_matched": p12_term.get("objects_matched"),
            "objects_passed": p12_term.get("objects_passed"),
            "obj_at_25_frozen_set": p12_term.get("obj_at_25_frozen_set"),
            "ocd_cm_frozen_set": p12_term.get("ocd_cm_frozen_set"),
            "pairs_total": p12_term.get("pairs_total"),
            "pairs_matched": p12_term.get("pairs_matched"),
            "pairs_passed": p12_term.get("pairs_passed"),
            "pair_at_10cm_frozen_set": p12_term.get("pair_at_10cm_frozen_set"),
            "adjacency_pair_offset_median_m_frozen_set": p12_term.get(
                "adjacency_pair_offset_median_m_frozen_set"),
        },
        "full_gt_column": {"gt_objects_full": 90, "gt_pairs_full": 134},
    }
    _write(out / "baseline.json", baseline)

    payload = {
        "stage": "phase13_p0_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "matched_set_file": str(dst_matched),
        "matched_set_file_sha256": _sha_file(dst_matched),
        "matched_set_objects_count": len(matched.get("objects") or []),
        "matched_set_pairs_count": len(matched.get("pairs") or []),
        "matched_set_objects_sha256": frozen.get("objects_sha256"),
        "matched_set_pairs_sha256": frozen.get("pairs_sha256"),
        "gt_composites_file": str(out / "gt_composites_frozen.json"),
        "gt_composites_sha256": _sha_file(out / "gt_composites_frozen.json"),
        "gt_composites_payload_sha256": composites["payload_sha256"],
        "coverage_denominator_m2": composites["totals"]["coverage_denominator_m2"],
        "instrument_hash_file": str(out / "instrument_hash.json"),
        "instrument_hash_file_sha256": _sha_file(out / "instrument_hash.json"),
        "instrument_combined_sha256": instrument["combined_sha256"],
        "ycb_scenes": YCB_SCENES,
        "scenes": SCENES,
        "baseline_file": str(out / "baseline.json"),
    }
    _write(out / "p0_baseline.json", payload)
    print(json.dumps(payload, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
