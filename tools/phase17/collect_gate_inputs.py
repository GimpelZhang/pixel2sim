#!/usr/bin/env python3
"""Phase 17 P0/P5: assemble final_gate input values from task summaries.

Reads per-task summary artifacts under ``runs_p17`` and writes
``runs_p17/final_gate_inputs.json``; then evaluates the frozen gate config
via ``tools/phase17/final_gate.py`` to produce ``runs_p17/final_gate.json``.

Inputs:
  * ``runs_p17/p1/identity_binding_summary.json``      -> F1
  * ``runs_p17/p2a/local_pose_summary.json``           -> F2a
  * ``runs_p17/p2b/recorrespondence_summary.json``     -> F2b
  * ``runs_p17/p3b/blender_native_summary.json``       -> F3
  * ``runs_p17/p5/closeout_summary.json``              -> F4

    python3 tools/phase17/collect_gate_inputs.py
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

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p17")

SOURCES = {
    "F1": "p1/identity_binding_summary.json",
    "F2a": "p2a/local_pose_summary.json",
    "F2b": "p2b/recorrespondence_summary.json",
    "F3": "p3b/blender_native_summary.json",
    "F4": "p5/closeout_summary.json",
}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS) -> dict[str, Any]:
    return {key: _read(runs_root / rel) for key, rel in SOURCES.items()}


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
    from tools.phase17.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
