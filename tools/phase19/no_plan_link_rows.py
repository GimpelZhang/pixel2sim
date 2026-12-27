#!/usr/bin/env python3
"""Phase 19 P0 appendix: no_plan_link rows (real planning/mapping gap).

Derived from runs_p19/p0/arm2_decomposition.json (read-only) and the off-arm
scene.xml body presence check for free-box rows.  Archive cross-reference per
p2s_design ruling 2026-12-27: 31/70 ARM2 failures have no raw
_plan_to_gt_mapping link (real structural/planning coverage gap, not clean
linkage bookkeeping); 3 additional no_plan_link rows pass ARM2 via merged
assignment and are listed separately.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
ARM2 = DATA_ROOT / "runs_p19" / "p0" / "arm2_decomposition.json"
OFF_ARM = DATA_ROOT / "runs_p17" / "p0" / "off_arm_repaired"
DEFAULT_OUT = DATA_ROOT / "runs_p19" / "p0" / "no_plan_link_rows.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    doc = json.loads(ARM2.read_text(encoding="utf-8"))
    rows = doc.get("rows") or []
    no_link = [r for r in rows if r.get("primary_bucket") == "no_plan_link"]
    fails = [r for r in no_link if not r.get("arm2_pass")]
    passing = [r for r in no_link if r.get("arm2_pass")]
    detail = []
    for r in sorted(fails, key=lambda x: (x["scene_id"], x["gt_id"])):
        scene_xml = OFF_ARM / r["scene_id"] / "scene" / "scene.xml"
        body_present = None
        if r.get("free") and scene_xml.exists():
            body_present = False
            try:
                text = scene_xml.read_text(encoding="utf-8", errors="ignore")
                body_present = f'name="{r["gt_id"]}__' in text or \
                    f"name='{r['gt_id']}__" in text or \
                    f'name="{r["gt_id"]}"' in text or \
                    f"name='{r['gt_id']}'" in text
            except OSError:
                body_present = False
        detail.append({
            "scene_id": r["scene_id"],
            "gt_id": r["gt_id"],
            "category": r.get("category"),
            "free": bool(r.get("free")),
            "arm1_good": bool(r.get("arm1_good")),
            "arm2_pass": False,
            "gt_visible_views": r.get("gt_visible_views"),
            "mapped_oids": r.get("mapped_oids") or [],
            "attributed_oid": r.get("attributed_oid"),
            "primary_bucket": "no_plan_link",
            "off_arm_scene_xml_body_present": body_present,
        })
    free_box_missing = [r for r in detail if r["free"]
                        and r["off_arm_scene_xml_body_present"] is False]
    structural = [r for r in detail if not r["free"]]
    payload = {
        "stage": "phase19_p0_no_plan_link_appendix",
        "definition": (
            "attributed_oid is None / mapped_oids == [] under raw "
            "_plan_to_gt_mapping(scene, plan_map, P13_CACHE) with no clean_chain "
            "flaw filtering: no plan object maps to this GT object"),
        "source": str(ARM2),
        "n_no_plan_link_all_90_rows": len(no_link),
        "n_no_plan_link_arm2_failures": len(fails),
        "n_no_plan_link_arm2_pass_merged_assignment": len(passing),
        "arm2_pass_no_plan_link_rows": [
            {"scene_id": r["scene_id"], "gt_id": r["gt_id"],
             "category": r.get("category")} for r in sorted(
                passing, key=lambda x: (x["scene_id"], x["gt_id"]))],
        "failure_classes": {
            "free_box_missing_off_arm_body": {
                "count": len(free_box_missing),
                "note": ("off arm scene.xml has no body for these free boxes "
                         "(pre-existing off-arm artifact property, not "
                         "introduced by Phase 19)"),
                "rows": [f"{r['scene_id']}::{r['gt_id']}"
                         for r in free_box_missing],
            },
            "structural_gt_subentities": {
                "count": len(structural),
                "note": ("GT cabinet/stack/counter/coffee_machine sub-entities "
                         "without a plan instance mapping; P14 split / P15 "
                         "fingerprint / P16 shape discovery levels already "
                         "falsified, Phase 19 does not attack them"),
                "rows": [f"{r['scene_id']}::{r['gt_id']}"
                         for r in structural],
            },
        },
        "rows_fail": detail,
        "residual_source_statement": (
            "P1+P2 residual main source = these 31 visible objects without "
            "instance coverage (29 structural GT sub-entities + 2 free boxes "
            "missing off-arm body); mask-lever failures = 39 "
            "(1 empty + 7 same_class_bleed + 9 cross_class_bleed + "
            "16 low_recall + 6 non_bleed_centroid_offset)."),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({k: payload[k] for k in (
        "n_no_plan_link_all_90_rows", "n_no_plan_link_arm2_failures",
        "n_no_plan_link_arm2_pass_merged_assignment")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
