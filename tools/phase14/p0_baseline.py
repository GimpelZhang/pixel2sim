#!/usr/bin/env python3
"""Phase 14 P0: freeze the Phase 13 terminal baseline, same-set list, GT
composite demand and instrument hash into ``/mnt/E/pixel2sim/runs_p14/p0``.

* **same-set comparison column** = the Phase 12/13 frozen 57 objects / 58 pairs
  reused verbatim with hash checks (file sha256 ``1db3d2a7...``);
* **coverage denominator** = GT composite-entity demand re-frozen from
  ``scenes_p8/_gt`` (post-P13 composite list; payload sha256 ``95a845db...``,
  identical to Phase 13);
* **instrument hash**: implementation sha256 of the frozen evaluation
  instrument (semantic_v2 assignment + Umeyama alignment + placement metrics),
  required to remain ``5d4983dc...`` (zero switch);
* **baseline numbers** = Phase 13 terminal values (``runs_p13/final_gate.json``
  + task summaries), the single frozen baseline of this phase.

    tools/run.sh python tools/phase14/p0_baseline.py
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

DEFAULT_P13 = Path("/mnt/E/pixel2sim/runs_p13")
DEFAULT_GT_ROOT = Path("/mnt/E/pixel2sim/scenes_p8/_gt")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p14/p0")
P12_MATCHED_FILE_SHA256 = "1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41"
P12_OBJECTS_SHA256 = "b7041019d60161670e98d33c0d9ce0eb88106fad4a8b5dbadbc94fb7827b99ff"
P12_PAIRS_SHA256 = "88494ff4452871a1afc08d47b1e0bb9f9281ea0f6930cdccc280c6f3561886e5"
GT_COMPOSITES_PAYLOAD_SHA256 = "95a845dbae27427478fd2c2d140293616e96cc465a3ae9caa8f91aa8e558fa72"
INSTRUMENT_COMBINED_SHA256 = "5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181"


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
    parser.add_argument("--p13-root", default=str(DEFAULT_P13))
    parser.add_argument("--gt-root", default=str(DEFAULT_GT_ROOT))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from tools.phase13.p0_baseline import (freeze_gt_composites,
                                           instrument_hash)

    p13 = Path(args.p13_root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. same-set frozen list (reused verbatim from P13).
    src_matched = p13 / "p0" / "matched_set_frozen.json"
    if not src_matched.exists():
        raise SystemExit(f"missing P13 matched set: {src_matched}")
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

    # 2. GT composite coverage demand: reuse the post-P13 frozen composite
    # list verbatim (file + payload hash verified), and independently
    # re-derive from scenes_p8/_gt to confirm the composite list is unchanged
    # (numeric sums compared with tolerance; tiny float summation-order
    # differences are not treated as a list update).
    src_comp = p13 / "p0" / "gt_composites_frozen.json"
    if not src_comp.exists():
        raise SystemExit(f"missing P13 GT composites: {src_comp}")
    composites = _read(src_comp)
    if composites.get("payload_sha256") != GT_COMPOSITES_PAYLOAD_SHA256:
        raise SystemExit("P13 GT composites payload hash mismatch")
    check = freeze_gt_composites(Path(args.gt_root))
    def _close_max(a: Any, b: Any) -> float:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(float(a) - float(b))
        if isinstance(a, list) and isinstance(b, list):
            return max([_close_max(x, y) for x, y in zip(a, b)] or [0.0])
        if isinstance(a, dict) and isinstance(b, dict):
            return max([_close_max(a.get(k), b.get(k)) for k in set(a) | set(b)]
                       or [0.0])
        return 0.0 if a == b else float("inf")
    max_delta = _close_max(composites.get("scenes"), check.get("scenes"))
    max_delta = max(max_delta, _close_max(composites.get("totals"),
                                          check.get("totals")))
    if max_delta > 1e-6:
        raise SystemExit(f"post-P13 composite list changed vs re-derivation: "
                         f"max_delta={max_delta}")
    # write verbatim so the frozen file sha256 is preserved (recheck recorded
    # in p0_baseline.json, not inside the frozen payload).
    shutil.copyfile(src_comp, out / "gt_composites_frozen.json")
    composite_file_sha = _sha_file(out / "gt_composites_frozen.json")
    if composite_file_sha != _sha_file(src_comp):
        raise SystemExit("GT composite copy hash mismatch")

    # 3. instrument implementation hash (zero switch).
    instrument = instrument_hash()
    instrument["stage"] = "phase14_p0_instrument_hash"
    if instrument["combined_sha256"] != INSTRUMENT_COMBINED_SHA256:
        raise SystemExit(
            "instrument hash changed vs frozen P13 instrument: "
            f"{instrument['combined_sha256']}")
    _write(out / "instrument_hash.json", instrument)

    # 4. baseline record = Phase 13 terminal values.
    fg = _read(p13 / "final_gate.json")
    f1v = (fg.get("F1") or {}).get("values") or {}
    f2v = (fg.get("F2") or {}).get("values") or {}
    f3v = (fg.get("F3") or {}).get("values") or {}
    p1 = _read(p13 / "p1" / "entity_summary.json")
    p2 = _read(p13 / "p2" / "texture_prior_summary.json")
    p3 = _read(p13 / "p3" / "real_v9_summary.json")
    p4 = _read(p13 / "p4" / "ceiling_arm_summary.json")
    baseline = {
        "stage": "phase14_p0_baseline_frozen",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline_source_commit": "3e722ed",
        "baseline_runs_root": str(p13),
        "instrument": {"assignment_primary": "semantic_v2",
                       "alignment_primary": "umeyama"},
        "obj_at_25": f1v.get("obj_at_25_full", p1.get("obj_at_25_full")),
        "obj_at_25_same_set": f1v.get("obj_at_25_same_set",
                                      p1.get("obj_at_25_same_set")),
        "pair_at_10cm": f1v.get("pair_at_10cm_full",
                                p1.get("pair_at_10cm_full")),
        "pair_at_10cm_same_set": f1v.get("pair_at_10cm_same_set",
                                         p1.get("pair_at_10cm_same_set")),
        "ocd_cm": f1v.get("ocd_cm_full", p1.get("ocd_cm_full")),
        "ocd_cm_same_set": f1v.get("ocd_cm_same_set", p1.get("ocd_cm_same_set")),
        "measurement_residual_share": f1v.get(
            "measurement_residual_share", p1.get("measurement_residual_share")),
        "adjacency_pair_offset_median_m": f1v.get(
            "adjacency_pair_offset_median_m",
            p1.get("adjacency_pair_offset_median_m")),
        "adjacency_pair_offset_baseline_m": 1.3714480416264085,
        "scene_dinov3": f2v.get("scene_dinov3", p2.get("scene_dinov3")),
        "material_delta_e_synth": f2v.get("material_delta_e_synth",
                                          p2.get("material_delta_e_synth")),
        "lighting_boundary_all_scenes_passed": bool(
            f2v.get("lighting_boundary_all_scenes_passed")),
        "closed_coverage_fixed_denominator_percent": f1v.get(
            "closed_coverage_fixed_denominator_percent",
            p1.get("closed_coverage_fixed_denominator_percent")),
        "closed_coverage_p12_arm_percent": 47.58085726890216,
        "parts_scenes_with_rsi": f2v.get("parts_scenes_with_rsi",
                                         p2.get("parts_scenes_with_rsi")),
        "ycb_c5_passed": f3v.get("ycb_c5_passed", p3.get("ycb_c5_passed")),
        "lighting_boundary_all_scenes_passed_real": bool(
            f3v.get("lighting_boundary_all_scenes_passed")),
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
        "oracle_perception_obj_upper_bound_gain": 0.0444,
        "oracle_perception_obj_upper_bound": 0.37777777777777777,
        "p13_final_verdicts": {
            k: bool((fg.get(k) or {}).get("passed"))
            for k in ("F1", "F2", "F3", "F4", "F5")},
        "same_set_frozen_column": {
            "objects_total": len(matched.get("objects") or []),
            "pairs_total": len(matched.get("pairs") or []),
        },
        "full_gt_column": {"gt_objects_full": 90, "gt_pairs_full": 134},
    }
    _write(out / "baseline.json", baseline)

    payload = {
        "stage": "phase14_p0_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "matched_set_file": str(dst_matched),
        "matched_set_file_sha256": _sha_file(dst_matched),
        "matched_set_objects_count": len(matched.get("objects") or []),
        "matched_set_pairs_count": len(matched.get("pairs") or []),
        "matched_set_objects_sha256": frozen.get("objects_sha256"),
        "matched_set_pairs_sha256": frozen.get("pairs_sha256"),
        "gt_composites_file": str(out / "gt_composites_frozen.json"),
        "gt_composites_sha256": composite_file_sha,
        "gt_composites_source_file_sha256": _sha_file(src_comp),
        "gt_composites_recheck_max_abs_delta": max_delta,
        "gt_composites_recheck_payload_sha256_float_order": check.get(
            "payload_sha256"),
        "gt_composites_unchanged_within_tolerance": True,
        "gt_composites_recheck_note": (
            "post-P13 composite list reused verbatim; independent "
            "re-derivation from scenes_p8/_gt matches within float summation "
            "order (max abs delta " + str(max_delta) + ")"),
        "gt_composites_payload_sha256": composites["payload_sha256"],
        "coverage_denominator_m2": composites["totals"]["coverage_denominator_m2"],
        "instrument_hash_file": str(out / "instrument_hash.json"),
        "instrument_hash_file_sha256": _sha_file(out / "instrument_hash.json"),
        "instrument_combined_sha256": instrument["combined_sha256"],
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
