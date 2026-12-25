#!/usr/bin/env python3
"""Phase 12 P7: closeout summary + F6 completion checks.

    python3 tools/phase12/verify_freeze.py
    python3 tools/phase12/closeout.py --user-approved --merged-to-main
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
                        default="/mnt/E/pixel2sim/regression_p12/final/comparison.json")
    parser.add_argument("--freeze-verify",
                        default=str(ROOT / "docs" / "phase12" / "freeze_verify.json"))
    parser.add_argument("--out",
                        default="/mnt/E/pixel2sim/runs_p12/p7/closeout_summary.json")
    parser.add_argument("--user-approved", action="store_true")
    parser.add_argument("--merged-to-main", action="store_true")
    parser.add_argument("--merge-commit", default=None)
    args = parser.parse_args(argv)
    d1 = _read(Path(args.final_d1))
    freeze = _read(Path(args.freeze_verify))
    p3 = _read(Path("/mnt/E/pixel2sim/runs_p12/p3/parts_textures_summary.json"))
    audit = p3.get("clean_render_audit") or {}
    docs = ROOT / "docs" / "phase12"
    closeout_text = ""
    if (docs / "closeout_assessment.md").exists():
        closeout_text = (docs / "closeout_assessment.md").read_text(
            encoding="utf-8", errors="ignore")
    summary = {
        "stage": "phase12_p7_closeout",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "triple_column_table_recorded": (docs / "acceptance_report.md").exists(),
        "debt_reconciliation_table_recorded": (
            docs / "debt_reconciliation.md").exists(),
        "closeout_assessment_recorded": (docs / "closeout_assessment.md").exists(),
        "phase13_recommendation_recorded": bool(
            "phase 13" in closeout_text.lower()
            or "phase 13" in closeout_text or "Phase 13" in closeout_text),
        "acceptance_report_recorded": (docs / "acceptance_report.md").exists(),
        "phase13_handoff_recorded": (docs / "phase13_handoff.md").exists(),
        "final_d1_run1_run2_compare_ok": bool(d1.get("ok") is True),
        "final_d1_path": args.final_d1,
        "final_clean_render_audit": bool(
            audit.get("geometry_clean") is True
            and audit.get("texture_clean") is True
            and (audit.get("texture_source_assertions") or {}).get(
                "no_image_file_assets") is True
            and (audit.get("texture_source_assertions") or {}).get(
                "no_observation_hashes") is True
            and (audit.get("texture_source_assertions") or {}).get(
                "procedural_param_source_recorded") is True),
        "frozen_scripts_hash_verified": bool(freeze.get("ok") is True),
        "frozen_files_checked": freeze.get("n_files"),
        "frozen_amendments": freeze.get("n_amended"),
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
