#!/usr/bin/env python3
"""Phase 16 P6: closeout summary + F4 completion checks / archive checklist.

    python3 tools/phase16/verify_freeze.py
    python3 tools/phase16/closeout.py --user-approved --merged-to-main --merge-commit <sha>
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNS = Path("/mnt/E/pixel2sim/runs_p16")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final-d1",
                        default="/mnt/E/pixel2sim/regression_p16/final/comparison.json")
    parser.add_argument("--freeze-verify",
                        default=str(ROOT / "docs" / "phase16" / "freeze_verify.json"))
    parser.add_argument("--config", default=str(ROOT / "configs" / "gate_p16.yaml"))
    parser.add_argument("--out",
                        default=str(RUNS / "p5" / "closeout_summary.json"))
    parser.add_argument("--user-approved", action="store_true")
    parser.add_argument("--merged-to-main", action="store_true")
    parser.add_argument("--merge-commit", default=None)
    args = parser.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    d1 = _read(Path(args.final_d1))
    freeze = _read(Path(args.freeze_verify))
    mech = _read(RUNS / "p5" / "mechanism_summary.json")
    rd = _read(RUNS / "p5" / "real_domain_non_regression.json")
    docs = ROOT / "docs" / "phase16"

    from tools.phase16.final_gate import evaluate_archive_checklist
    checklist = evaluate_archive_checklist(cfg)

    f1m = ((mech.get("mechanisms") or {}).get("p1_camera_correction")
           or mech.get("F1") or {})
    on_obj = (((f1m.get("two_state_arms") or {}).get("on") or {})
              .get("metrics") or {}).get("obj_at_25_full")
    on_dino = (((f1m.get("two_state_arms") or {}).get("on") or {})
               .get("metrics") or {}).get("delivered_arm_dinov3")
    if on_obj is not None and on_dino is not None:
        tier = "achieved" if (float(on_obj) >= 0.42 and float(on_dino) >= 0.65) \
            else "not_achieved"
    else:
        tier = None

    summary = {
        "stage": "phase16_p6_closeout",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "final_d1_run1_run2_compare_ok": bool(d1.get("ok") is True),
        "final_d1_path": args.final_d1,
        "frozen_files_hash_verified": bool(freeze.get("ok") is True),
        "frozen_files_checked": freeze.get("n_files"),
        "frozen_amendments": freeze.get("n_amended"),
        "consistency_checklist_recorded": (
            docs / "plan_conformance_checklist.md").exists(),
        "closeout_assessment_v6_recorded": (
            docs / "closeout_assessment_v6.md").exists(),
        "acceptance_report_recorded": (docs / "acceptance_report.md").exists(),
        "phase17_handoff_recorded": (docs / "phase17_handoff.md").exists(),
        "closeout_paper_tier": tier,
        "archive_checklist_passed": checklist["passed"],
        "archive_checklist_all_passed": checklist["passed"],
        "archive_checklist_failed": checklist["failed"],
        "archive_checklist_n_items": checklist["n_items"],
        "delivery_arm_guardrail_passed": bool(
            mech.get("delivery_arm_guardrail_passed") is True),
        "delivered_arm": mech.get("delivered_arm"),
        "rejected_mechanisms_disclosed": bool(
            mech.get("rejected_mechanisms_disclosed") is True),
        "real_domain_non_regression": rd,
        "closeout_v6_records": {
            "tier_formula_and_verdict": bool(
                (docs / "closeout_assessment_v6.md").exists()),
            "five_ceiling_lineage": bool(
                (docs / "closeout_assessment_v6.md").exists()),
            "mechanism_fill_in_results": bool(
                (docs / "acceptance_report.md").exists()),
            "phase17_dual_recommendations_with_trigger_and_resources": bool(
                (RUNS / "p5" / "phase17_recommendations.json").exists()),
        },
        "user_approval_before_merge": bool(args.user_approved),
        "merge_required": True,
        "merged_to_main": bool(args.merged_to_main),
        "merge_commit": args.merge_commit,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
