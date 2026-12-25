#!/usr/bin/env python3
"""Phase 13 P5: closeout summary + F5 completion checks.

    python3 tools/phase13/verify_freeze.py
    python3 tools/phase13/closeout.py --user-approved --merged-to-main --merge-commit <sha>
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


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
                        default="/mnt/E/pixel2sim/regression_p13/final/comparison.json")
    parser.add_argument("--freeze-verify",
                        default=str(ROOT / "docs" / "phase13" / "freeze_verify.json"))
    parser.add_argument("--out",
                        default="/mnt/E/pixel2sim/runs_p13/p5/closeout_summary.json")
    parser.add_argument("--user-approved", action="store_true")
    parser.add_argument("--merged-to-main", action="store_true")
    parser.add_argument("--merge-commit", default=None)
    args = parser.parse_args(argv)
    d1 = _read(Path(args.final_d1))
    freeze = _read(Path(args.freeze_verify))
    p2 = _read(Path("/mnt/E/pixel2sim/runs_p13/p2/texture_prior_summary.json"))
    p1 = _read(Path("/mnt/E/pixel2sim/runs_p13/p1/entity_summary.json"))
    p2_audit = p2.get("clean_render_audit") or {}
    docs = ROOT / "docs" / "phase13"
    closeout_text = ""
    if (docs / "closeout_assessment.md").exists():
        closeout_text = (docs / "closeout_assessment.md").read_text(
            encoding="utf-8", errors="ignore")
    obj = p1.get("obj_at_25_full")
    if obj is None:
        obj = p1.get("obj_at_25_same_set")
    dino = p2.get("scene_dinov3")
    if obj is not None and dino is not None:
        tier = "achieved" if (float(obj) >= 0.42 and float(dino) >= 0.65) else "not_achieved"
    else:
        tier = None
    summary = {
        "stage": "phase13_p5_closeout",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "triple_column_final_table_recorded": (docs / "acceptance_report.md").exists(),
        "closeout_assessment_v3_recorded": (docs / "closeout_assessment.md").exists(),
        "phase14_recommendation_recorded": bool(
            "Phase 14" in closeout_text or "phase 14" in closeout_text.lower()),
        "acceptance_report_recorded": (docs / "acceptance_report.md").exists(),
        "phase14_handoff_recorded": (docs / "phase14_handoff.md").exists(),
        "final_d1_run1_run2_compare_ok": bool(d1.get("ok") is True),
        "final_d1_path": args.final_d1,
        "clean_render_audit_four_check_passed": bool(
            p2_audit.get("geometry_clean") is True
            and p2_audit.get("texture_clean") is True
            and p2_audit.get("four_check_passed") is True),
        "frozen_files_hash_verified": bool(freeze.get("ok") is True),
        "frozen_files_checked": freeze.get("n_files"),
        "frozen_amendments": freeze.get("n_amended"),
        "consistency_checklist_recorded": (
            docs / "plan_conformance_checklist.md").exists(),
        "closeout_paper_tier": tier,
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
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
