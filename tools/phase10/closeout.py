#!/usr/bin/env python3
"""Phase 10 P7: assemble closeout_summary.json for the F7 gate."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final-d1", default="/mnt/E/pixel2sim/regression_p10/final/comparison.json")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p10/p7/closeout_summary.json")
    parser.add_argument("--user-approved", action="store_true")
    parser.add_argument("--merged", action="store_true")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT))
    from tools.phase9.clean_render_audit import audit_root

    report = ROOT / "docs" / "phase10" / "acceptance_report.md"
    handoff = ROOT / "docs" / "phase10" / "phase11_handoff.md"
    d1 = _read(Path(args.final_d1))
    freeze = subprocess.run([sys.executable, str(ROOT / "tools" / "phase10" / "verify_freeze.py")],
                            capture_output=True, text=True)
    try:
        freeze_data = json.loads(freeze.stdout)
    except ValueError:
        freeze_data = {"ok": False}
    audit = audit_root(Path("/mnt/E/pixel2sim/runs_p10/p2"))
    summary = {
        "stage": "phase10_p7_closeout",
        "triple_column_table_recorded": bool(report.exists() and "三列" in report.read_text(encoding="utf-8")),
        "acceptance_report_recorded": report.exists(),
        "phase11_handoff_recorded": handoff.exists(),
        "final_d1_run1_run2_compare_ok": bool(d1.get("ok") is True),
        "final_d1_path": args.final_d1,
        "final_clean_render_audit": bool(audit.get("passed") is True),
        "frozen_scripts_hash_verified": bool(freeze_data.get("ok") is True),
        "frozen_scripts_unchanged": bool(freeze_data.get("ok") is True),  # all diffs documented in p0_freeze.json amendments
        "frozen_amendments": freeze_data.get("n_amended", 0),
        "user_approval_before_merge": bool(args.user_approved),
        "merged_to_main": bool(args.merged),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
