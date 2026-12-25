#!/usr/bin/env python3
"""Phase 12 P4: re-evaluate the chosen layout-v2 run and refresh the summary.

Evaluates ``runs_p12/p4`` with the frozen instrument (semantic_v2 + Umeyama),
computes the same-set (frozen 58 pairs) adjacency offset median and updates
``layout_v2_summary.json`` metrics without re-running the relaxation arms.

    python3 tools/phase12/layout_v2_eval.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_RUN = Path("/mnt/E/pixel2sim/runs_p12/p4")
DEFAULT_FROZEN = Path("/mnt/E/pixel2sim/runs_p12/p0/matched_set_frozen.json")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default=str(DEFAULT_RUN))
    parser.add_argument("--frozen-set", default=str(DEFAULT_FROZEN))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    from tools.phase12.run_layout_v2 import _eval, _frozen_pair_median

    run_root = Path(args.run_root)
    res = _eval(run_root)
    frozen = _read(Path(args.frozen_set))
    adj = _frozen_pair_median(res["residual"], frozen.get("pairs") or [])
    out_path = Path(args.out) if args.out else run_root / "layout_v2_summary.json"
    payload = _read(out_path)
    payload.update({
        "obj_at_25": res["obj_at_25"],
        "pair_at_10cm": res["pair_at_10cm"],
        "ocd_cm": res["ocd_cm"],
        "matched_objects_total": res["matched_objects_total"],
        "adjacency_pair_offset_median_m": adj["adjacency_pair_offset_median_m"],
        "adjacency_matched_frozen_pairs": adj["matched_frozen_pairs"],
        "adjacency_frozen_pairs_total": adj["frozen_pairs_total"],
        "adjacency_missing_frozen_pairs": adj["missing_frozen_pairs"],
        "matched_pairs": res["matched_pairs"],
        "passed_pairs": res["passed_pairs"],
    })
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out_path}")
    print(json.dumps({k: payload.get(k) for k in (
        "obj_at_25", "pair_at_10cm", "ocd_cm",
        "adjacency_pair_offset_median_m", "adjacency_matched_frozen_pairs")},
        indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
