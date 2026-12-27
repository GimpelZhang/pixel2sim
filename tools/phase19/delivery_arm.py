#!/usr/bin/env python3
"""Phase 19 P4: delivery-arm combination, real-domain non-regression, docs.

Combines adopted segments per the unified adoption semantics:
  adopted = guardrail_all5_pass AND obj_delta > 0 (plus mechanism gates).

Real-domain decision formula (frozen):
  delivery_arm_changed = (any segment adopted) AND
                         (facts/scene product hash != off arm)
Only when changed must the real domain be rerun; otherwise v11 results are
carried (C5 4/5, lighting 5/5, dE 37.6273, non-regression passed).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    DATA_ROOT, OFF_ARM, RUNS_P19, SCENES, now, read_json, write_json,
)

P1_ARM = RUNS_P19 / "p1" / "arms" / "p1_prompt_regen"
P2_ARM = RUNS_P19 / "p2" / "arms" / "p2_evidence_adaptive"
P3_ARM = RUNS_P19 / "p3" / "arms" / "full_stack"
P4_OUT = RUNS_P19 / "p4"
REAL_DOMAIN_CARRIED = {
    "ycb_c5_passed": 4, "ycb_c5_total": 5,
    "lighting_scenes_passed": 9, "lighting_total_scenes": 9,
    "real_lighting_value": 0.07600044300325771,
    "material_delta_e_real": 37.62726844777205,
}


def product_hash(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    scenes = list(scenes or SCENES)
    h = hashlib.sha256()
    per_scene: dict[str, str] = {}
    for scene in scenes:
        sh = hashlib.sha256()
        files = []
        scene_xml = root / scene / "scene" / "scene.xml"
        if scene_xml.exists():
            files.append(scene_xml)
        objs = root / scene / "objects"
        if objs.is_dir():
            for od in sorted(p for p in objs.iterdir() if p.is_dir()):
                fp = od / "facts.json"
                if fp.exists():
                    files.append(fp)
        for fp in sorted(files, key=lambda p: str(p.relative_to(root))):
            rel = str(fp.relative_to(root))
            sh.update(rel.encode("utf-8"))
            sh.update(b"\0")
            sh.update(fp.read_bytes())
            sh.update(b"\n")
        per_scene[scene] = sh.hexdigest()
        h.update(scene.encode("utf-8"))
        h.update(per_scene[scene].encode("utf-8"))
    return {"combined_sha256": h.hexdigest(), "per_scene": per_scene}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.parse_args(argv)
    p1 = read_json(RUNS_P19 / "p1" / "prompt_regen_summary.json")
    p2 = read_json(RUNS_P19 / "p2" / "evidence_adaptive_summary.json")
    p3 = read_json(RUNS_P19 / "p3" / "residual_completion_summary.json")
    seg_adopted = {
        "P1": bool(p1.get("adopted")),
        "P2": bool(p2.get("adopted")),
        "P3": bool(p3.get("adopted")),
    }
    adopted = [k for k, v in seg_adopted.items() if v]
    arm_map = {"P1": P1_ARM, "P2": P2_ARM, "P3": P3_ARM}
    delivery_arm: Path | None = None
    combination_note = ""
    if adopted == ["P1"]:
        delivery_arm = P1_ARM
    elif adopted == ["P1", "P2"]:
        delivery_arm = P2_ARM
    elif adopted == ["P1", "P2", "P3"]:
        delivery_arm = P3_ARM
    elif not adopted:
        delivery_arm = None
        combination_note = "no mechanism adopted -> delivery arm = off arm"
    else:
        combination_note = (
            f"non-prefix adopted combination {adopted}: requires design "
            "ruling on rollback combination (P18 §6); manifest left explicit")
    off_hash = product_hash(OFF_ARM)
    if delivery_arm is not None:
        del_hash = product_hash(delivery_arm)
        products_differ = del_hash["combined_sha256"] != off_hash["combined_sha256"]
    else:
        del_hash = off_hash
        products_differ = False
    delivery_arm_changed = bool(adopted and products_differ)
    manifest = {
        "stage": "phase19_p4_delivery_arm_manifest",
        "generated_at": now(),
        "segment_adopted": seg_adopted,
        "adopted_segments": adopted,
        "delivery_arm": (str(delivery_arm) if delivery_arm is not None
                         else str(OFF_ARM)),
        "delivery_arm_is_off_arm": delivery_arm is None,
        "combination_note": combination_note,
        "off_arm_product_hash": off_hash,
        "delivery_arm_product_hash": del_hash,
        "products_differ_from_off": bool(products_differ),
        "delivery_arm_changed": delivery_arm_changed,
        "real_domain_change_rule": (
            "delivery_arm_changed = (any segment adopted) AND "
            "(facts/scene product hash != off arm)"),
        "neutral_not_adopted": [
            k for k, doc in (("P1", p1), ("P2", p2), ("P3", p3))
            if doc.get("delivery_arm_inclusion") == "neutral_not_adopted"],
    }
    write_json(P4_OUT / "delivery_arm_manifest.json", manifest)

    if not delivery_arm_changed:
        real = {
            "stage": "phase19_p4_real_domain_non_regression",
            "generated_at": now(),
            "delivery_arm_changed": False,
            "carried_from": "runs_p15/real_v11 (v11 carried from P16-P18)",
            **REAL_DOMAIN_CARRIED,
            "passed": True,
            "note": ("delivery arm unchanged or products equal to off arm -> "
                     "v11 real-domain results carried without rerun"),
        }
    else:
        real = {
            "stage": "phase19_p4_real_domain_non_regression",
            "generated_at": now(),
            "delivery_arm_changed": True,
            "rerun_required": True,
            "passed": False,
            "note": ("delivery arm changed: real-domain rerun required before "
                     "F4 can pass (run the Phase 5 real runner v12 chain)"),
        }
    write_json(P4_OUT / "real_domain_non_regression.json", real)
    print(json.dumps({
        "adopted_segments": adopted,
        "delivery_arm": manifest["delivery_arm"],
        "delivery_arm_changed": delivery_arm_changed,
        "real_domain_passed": real["passed"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
