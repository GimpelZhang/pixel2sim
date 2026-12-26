#!/usr/bin/env python3
"""Phase 15 P6: closeout summary + F4 completion checks / archive checklist.

    python3 tools/phase15/verify_freeze.py
    python3 tools/phase15/closeout.py --user-approved --merged-to-main --merge-commit <sha>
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

RUNS = Path("/mnt/E/pixel2sim/runs_p15")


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
                        default="/mnt/E/pixel2sim/regression_p15/final/comparison.json")
    parser.add_argument("--freeze-verify",
                        default=str(ROOT / "docs" / "phase15" / "freeze_verify.json"))
    parser.add_argument("--config", default=str(ROOT / "configs" / "gate_p15.yaml"))
    parser.add_argument("--out",
                        default=str(RUNS / "p5" / "closeout_summary.json"))
    parser.add_argument("--user-approved", action="store_true")
    parser.add_argument("--merged-to-main", action="store_true")
    parser.add_argument("--merge-commit", default=None)
    args = parser.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    d1 = _read(Path(args.final_d1))
    freeze = _read(Path(args.freeze_verify))
    f1 = (_read(RUNS / "p3" / "assignment_summary.json")
          or _read(RUNS / "p1" / "assignment_summary.json"))
    probe = _read(RUNS / "p4" / "joint_probe_summary.json")
    v11 = _read(RUNS / "p5" / "real_v11_summary.json")
    docs = ROOT / "docs" / "phase15"
    closeout_text = ""
    if (docs / "closeout_assessment.md").exists():
        closeout_text = (docs / "closeout_assessment.md").read_text(
            encoding="utf-8", errors="ignore")

    obj = f1.get("obj_at_25_full")
    dino = probe.get("scene_dinov3") or f1.get("delivered_arm_dinov3")
    if obj is not None and dino is not None:
        tier = "achieved" if (float(obj) >= 0.42 and float(dino) >= 0.65) else "not_achieved"
    else:
        tier = None
    branch = probe.get("decision_tree_branch")
    floor = probe.get("delta_e_floor_finalized_m")
    if branch == "floor_established":
        fifth_consistent = bool(
            floor is not None and abs(float(floor) - 24.3) <= 0.2
            and "24.3" in closeout_text and "第五" in closeout_text)
    elif branch == "pass":
        fifth_consistent = bool("第五" in closeout_text and "改写" in closeout_text)
    elif branch == "new_paradigm":
        fifth_consistent = bool("Phase 16" in closeout_text)
    else:
        fifth_consistent = False

    from tools.phase15.final_gate import evaluate_archive_checklist
    checklist = evaluate_archive_checklist(cfg)
    audit = probe.get("clean_render_audit") or {}
    summary = {
        "stage": "phase15_p6_closeout",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "final_d1_run1_run2_compare_ok": bool(d1.get("ok") is True),
        "final_d1_path": args.final_d1,
        "clean_render_audit_five_check_passed": bool(
            audit.get("five_check_passed") is True),
        "clean_five_check_pass_scenes": audit.get("pass_scenes"),
        "frozen_files_hash_verified": bool(freeze.get("ok") is True),
        "frozen_files_checked": freeze.get("n_files"),
        "frozen_amendments": freeze.get("n_amended"),
        "consistency_checklist_recorded": (
            docs / "plan_conformance_checklist.md").exists(),
        "closeout_assessment_v5_recorded": (docs / "closeout_assessment.md").exists(),
        "acceptance_report_recorded": (docs / "acceptance_report.md").exists(),
        "phase16_handoff_recorded": (docs / "phase16_handoff.md").exists(),
        "closeout_paper_tier": tier,
        "fifth_ceiling_entry_consistent": fifth_consistent,
        "archive_checklist_passed": checklist["passed"],
        "archive_checklist_all_passed": checklist["passed"],
        "archive_checklist_failed": checklist["failed"],
        "archive_checklist_n_items": checklist["n_items"],
        "f2_decision_tree_branch": branch,
        "f3_material_delta_e_real": v11.get("material_delta_e_real"),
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
