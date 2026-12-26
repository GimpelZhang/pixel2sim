#!/usr/bin/env python3
"""Phase 15 P0: freeze the Phase 14 terminal baseline and P0 artifacts.

Writes ``/mnt/E/pixel2sim/runs_p15/p0``:

* ``matched_set_frozen.json`` — Phase 12/13/14 same-set comparison column
  (57 objects / 58 pairs), reused verbatim with hash checks;
* ``gt_composites_frozen.json`` — GT composite-entity coverage demand,
  reused verbatim (payload sha256 ``95a845db...``; 2041.21 m^2);
* ``instrument_hash.json`` — frozen instrument implementation hash, required
  to remain ``5d4983dc...`` (zero switch; semantic_v2 evaluator frozen);
* ``gt_unmatched_audit_baseline.json`` — 90-object GT unmatched decomposition
  of the P14 terminal delivered arm (30 passed / 30 exchange / 26 center /
  2 unmeasured / 2 unplanned);
* ``baseline.json`` — Phase 14 terminal values (commit ``ec265c0``), the
  single frozen baseline of this phase.

    tools/run.sh python tools/phase15/p0_baseline.py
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

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_P14 = Path("/mnt/E/pixel2sim/runs_p14")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p15/p0")
P12_MATCHED_FILE_SHA256 = "1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41"
P12_OBJECTS_SHA256 = "b7041019d60161670e98d33c0d9ce0eb88106fad4a8b5dbadbc94fb7827b99ff"
P12_PAIRS_SHA256 = "88494ff4452871a1afc08d47b1e0bb9f9281ea0f6930cdccc280c6f3561886e5"
GT_COMPOSITES_PAYLOAD_SHA256 = "95a845dbae27427478fd2c2d140293616e96cc465a3ae9caa8f91aa8e558fa72"
INSTRUMENT_COMBINED_SHA256 = "5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181"
P14_DELIVERED_RUN = DEFAULT_P14 / "p1" / "arms" / "combination"
BASELINE_SOURCE_COMMIT = "ec265c0"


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p14-root", default=str(DEFAULT_P14))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from tools.phase13.p0_baseline import instrument_hash

    p14 = Path(args.p14_root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. same-set frozen list (reused verbatim from P14/P13/P12).
    src_matched = p14 / "p0" / "matched_set_frozen.json"
    if not src_matched.exists():
        raise SystemExit(f"missing P14 matched set: {src_matched}")
    sha = _sha_file(src_matched)
    if sha != P12_MATCHED_FILE_SHA256:
        raise SystemExit(f"matched set hash mismatch: {sha}")
    matched = _read(src_matched)
    frozen = matched.get("frozen_set") or {}
    if frozen.get("objects_sha256") != P12_OBJECTS_SHA256 or \
            frozen.get("pairs_sha256") != P12_PAIRS_SHA256:
        raise SystemExit("matched set canonical object/pair hash mismatch")
    dst_matched = out / "matched_set_frozen.json"
    shutil.copyfile(src_matched, dst_matched)

    # 2. GT composite coverage demand (reused verbatim, payload hash checked).
    src_comp = p14 / "p0" / "gt_composites_frozen.json"
    if not src_comp.exists():
        raise SystemExit(f"missing P14 GT composites: {src_comp}")
    composites = _read(src_comp)
    if composites.get("payload_sha256") != GT_COMPOSITES_PAYLOAD_SHA256:
        raise SystemExit("GT composites payload hash mismatch")
    dst_comp = out / "gt_composites_frozen.json"
    shutil.copyfile(src_comp, dst_comp)
    if _sha_file(dst_comp) != _sha_file(src_comp):
        raise SystemExit("GT composite copy hash mismatch")

    # 3. instrument implementation hash (zero switch).
    instrument = instrument_hash()
    instrument["stage"] = "phase15_p0_instrument_hash"
    if instrument["combined_sha256"] != INSTRUMENT_COMBINED_SHA256:
        raise SystemExit(
            "instrument hash changed vs frozen P14 instrument: "
            f"{instrument['combined_sha256']}")
    _write(out / "instrument_hash.json", instrument)

    # 4. P14 terminal baseline record.
    fg = _read(p14 / "final_gate.json")
    f1v = (fg.get("F1") or {}).get("values") or {}
    f2v = (fg.get("F2") or {}).get("values") or {}
    f3v = (fg.get("F3") or {}).get("values") or {}
    f4v = (fg.get("F4") or {}).get("values") or {}
    p1 = _read(p14 / "p1" / "entity_summary.json")
    p2 = _read(p14 / "p2" / "texture_prior_summary.json")
    p3 = _read(p14 / "p3" / "real_v10_summary.json")
    p4 = _read(p14 / "p4" / "method_arm_summary.json")
    baseline = {
        "stage": "phase15_p0_baseline_frozen",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "baseline_runs_root": str(p14),
        "instrument": {"assignment_primary": "semantic_v2",
                       "alignment_primary": "umeyama"},
        "obj_at_25_full": f1v.get("obj_at_25_full", p1.get("obj_at_25_full")),
        "obj_at_25_same_set": f1v.get("obj_at_25_same_set",
                                      p1.get("obj_at_25_same_set")),
        "obj_at_25_passed_full": 30,
        "gt_objects_total": 90,
        "pair_at_10cm_full": f1v.get("pair_at_10cm_full",
                                     p1.get("pair_at_10cm_full")),
        "pair_at_10cm_same_set": f1v.get("pair_at_10cm_same_set",
                                         p1.get("pair_at_10cm_same_set")),
        "ocd_cm_full": f1v.get("ocd_cm_full", p1.get("ocd_cm_full")),
        "ocd_cm_same_set": p1.get("ocd_cm_same_set"),
        "measurement_residual_share": f1v.get(
            "measurement_residual_share", p1.get("measurement_residual_share")),
        "adjacency_pair_offset_median_m": f1v.get(
            "adjacency_pair_offset_median_m",
            p1.get("adjacency_pair_offset_median_m")),
        "adjacency_pair_offset_baseline_m": 1.3714480416264085,
        "wrong_assignment_total": int(
            p1.get("gt_unmatched_cause_counts", {}).get("wrong_assignment", 56)),
        "wrong_assignment_exchange": int(
            (p1.get("gt_unmatched_status_counts") or {}).get(
                "wrong_assignment_consumed", 30)),
        "wrong_assignment_center": int(
            (p1.get("gt_unmatched_status_counts") or {}).get(
                "wrong_assignment_center", 26)),
        "gt_unmatched_status_counts": p1.get("gt_unmatched_status_counts"),
        "gt_unmatched_cause_counts": p1.get("gt_unmatched_cause_counts"),
        "closed_coverage_fixed_denominator_percent": f1v.get(
            "closed_coverage_fixed_denominator_percent",
            p1.get("closed_coverage_fixed_denominator_percent")),
        "closed_coverage_p12_arm_percent": 47.58085726890216,
        "scene_dinov3": f2v.get("scene_dinov3", p2.get("scene_dinov3")),
        "delivered_arm_f2": p2.get("delivered_arm"),
        "material_delta_e_synth": f2v.get(
            "material_delta_e_synth", p2.get("material_delta_e_synth")),
        "lighting_scenes_passed": f2v.get("lighting_scenes_passed",
                                          p2.get("lighting_scenes_passed")),
        "texture_prior_holdout_residual": {
            c: ((e.get("holdout") or {}).get("residual_median"))
            for c, e in (((p2.get("texture_prior_library") or {}).get(
                "categories")) or {}).items()},
        "ycb_c5_passed": f3v.get("ycb_c5_passed", p3.get("ycb_c5_passed")),
        "lighting_boundary_all_scenes_passed_real": bool(
            f3v.get("lighting_boundary_all_scenes_passed",
                    p3.get("lighting_boundary_all_scenes_passed"))),
        "material_delta_e_real": f3v.get("material_delta_e_real",
                                         p3.get("material_delta_e_real")),
        "plan_stability_pipeline_jaccard": f3v.get(
            "plan_stability_jaccard", p3.get("plan_stability_jaccard")),
        "plan_stability_cold_start_jaccard": p3.get(
            "cold_start_jaccard_mean"),
        "plan_stability_bare_llm_jaccard_mean": 0.352,
        "plan_stability_bare_llm_jaccard_range": [0.25, 0.50],
        "executability_percent": f3v.get("executability_percent",
                                         p3.get("executability_percent")),
        "method_arm_net_gain_full_obj_at_25": f4v.get(
            "net_gain_full_obj_at_25", p4.get("net_gain_full_obj_at_25")),
        "oracle_perception_obj_upper_bound_gain": 0.0444,
        "p14_final_verdicts": {
            k: bool((fg.get(k) or {}).get("passed"))
            for k in ("F1", "F2", "F3", "F4", "F5")},
        "same_set_frozen_column": {
            "objects_total": len(matched.get("objects") or []),
            "pairs_total": len(matched.get("pairs") or []),
        },
        "full_gt_column": {"gt_objects_full": 90, "gt_pairs_full": 134},
    }
    _write(out / "baseline.json", baseline)

    # 5. GT unmatched decomposition baseline of the P14 delivered arm (90 GT).
    from tools.phase14.gt_unmatched_audit import audit_run
    audit = audit_run(P14_DELIVERED_RUN,
                      out=out / "gt_unmatched_audit_baseline.json")
    if audit.get("n_gt_objects") != 90:
        raise SystemExit(f"GT audit covers {audit.get('n_gt_objects')} != 90")

    payload = {
        "stage": "phase15_p0_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "matched_set_file": str(dst_matched),
        "matched_set_file_sha256": _sha_file(dst_matched),
        "matched_set_objects_count": len(matched.get("objects") or []),
        "matched_set_pairs_count": len(matched.get("pairs") or []),
        "matched_set_objects_sha256": frozen.get("objects_sha256"),
        "matched_set_pairs_sha256": frozen.get("pairs_sha256"),
        "gt_composites_file": str(dst_comp),
        "gt_composites_sha256": _sha_file(dst_comp),
        "gt_composites_payload_sha256": composites.get("payload_sha256"),
        "coverage_denominator_m2": composites["totals"]["coverage_denominator_m2"],
        "instrument_hash_file": str(out / "instrument_hash.json"),
        "instrument_hash_file_sha256": _sha_file(out / "instrument_hash.json"),
        "instrument_combined_sha256": instrument["combined_sha256"],
        "gt_unmatched_audit_baseline_file": str(
            out / "gt_unmatched_audit_baseline.json"),
        "gt_unmatched_audit_status_counts": audit.get("status_counts"),
        "gt_unmatched_audit_cause_counts": audit.get("cause_counts"),
        "ycb_scenes": ["000050", "000055", "000049", "000057", "000051"],
        "scenes": [
            "robocasa_layout02_style01", "robocasa_layout03_style01",
            "robocasa_layout04_style03", "robocasa_layout05_style05",
            "robocasa_layout06_style01", "robocasa_layout07_style07",
            "robocasa_layout08_style01", "robocasa_layout09_style09",
            "robocasa_layout10_style01"],
        "baseline_file": str(out / "baseline.json"),
    }
    _write(out / "p0_baseline.json", payload)
    print(json.dumps(payload, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
