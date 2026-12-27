#!/usr/bin/env python3
"""Phase 16 P0/P6: assemble final_gate input values from task summaries.

Reads per-task summary artifacts under ``runs_p16`` and writes
``runs_p16/final_gate_inputs.json``; then evaluates the frozen gate config
via ``tools/phase16/final_gate.py`` to produce ``runs_p16/final_gate.json``.

Inputs:
  * ``runs_p16/p1/camera_correction_summary.json`` -> F1
  * ``runs_p16/p2/fit_chain_summary.json``        -> F2
  * ``runs_p16/p4/measurement_modes_summary.json`` (or ``p3/issue_discovery_summary.json``) -> F3
  * ``runs_p16/p5/closeout_summary.json``          -> F4

    python3 tools/phase16/collect_gate_inputs.py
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

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p16")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS) -> dict[str, Any]:
    f1 = _read(runs_root / "p1" / "camera_correction_summary.json")
    f2 = _read(runs_root / "p2" / "fit_chain_summary.json")
    # F3 combines the issue-discovery (P3) and measurement-mode (P4) summaries.
    f3_p3 = _read(runs_root / "p3" / "issue_discovery_summary.json")
    f3_p4 = _read(runs_root / "p4" / "measurement_modes_summary.json")
    if f3_p3 or f3_p4:
        f3 = dict(f3_p3 or {})
        f3.update({k: v for k, v in (f3_p4 or {}).items()
                   if k not in ("mechanisms", "two_state_arms")})
        mechanisms = {}
        if isinstance(f3_p3.get("mechanisms"), dict):
            mechanisms.update(f3_p3["mechanisms"])
        if isinstance(f3_p4.get("mechanisms"), dict):
            mechanisms.update(f3_p4["mechanisms"])
        if mechanisms:
            f3["mechanisms"] = mechanisms
        if f3_p3.get("mechanisms") and f3_p3.get("two_state_arms"):
            f3["two_state_arms"] = f3_p3["two_state_arms"]
        elif f3_p4.get("two_state_arms"):
            f3["two_state_arms"] = f3_p4["two_state_arms"]
        elif f3_p3.get("two_state_arms"):
            f3["two_state_arms"] = f3_p3["two_state_arms"]
    else:
        f3 = {}
    f4 = _read(runs_root / "p5" / "closeout_summary.json")
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default=str(DEFAULT_RUNS))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    runs_root = Path(args.runs_root)
    inputs = collect(runs_root)
    out = Path(args.out) if args.out else runs_root / "final_gate_inputs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inputs, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    from tools.phase16.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
