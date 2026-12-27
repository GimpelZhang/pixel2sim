#!/usr/bin/env python3
"""Phase 18 P5: collect per-task summaries into final_gate_inputs.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS = DATA_ROOT / "runs_p18"
DEFAULT_OUT = RUNS / "final_gate_inputs.json"


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    f1 = _read(RUNS / "p1" / "geometry_reconstruction_summary.json")
    f2 = _read(RUNS / "p2" / "facts_from_geometry_summary.json")
    f3 = _read(RUNS / "p3" / "program_from_geometry_summary.json")
    f4 = {
        "delivery_arm_manifest": _read(RUNS / "p4" /
                                       "delivery_arm_manifest.json"),
        "real_domain_non_regression": _read(
            RUNS / "p5" / "real_domain_non_regression.json"),
        "closeout": _read(RUNS / "p5" / "closeout_summary.json"),
    }
    payload = {
        "stage": "phase18_final_gate_inputs",
        "F1": f1,
        "F2": f2,
        "F3": f3,
        "F4": f4,
        "sources": {
            "F1": str(RUNS / "p1" / "geometry_reconstruction_summary.json"),
            "F2": str(RUNS / "p2" / "facts_from_geometry_summary.json"),
            "F3": str(RUNS / "p3" / "program_from_geometry_summary.json"),
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=str) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
