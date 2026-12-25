#!/usr/bin/env python3
"""Phase 13 P0: record the plan snapshot + 9-file frozen manifest.

Writes ``docs/phase13/p0_freeze.json`` with:
  * plan path / sha256 / mtime / size (opening snapshot; prevents executing a
    stale plan version);
  * hashes of the 9 frozen files: gate, protocol, final_gate, collect_gate_inputs,
    verify_freeze, audit (clean_render_audit.py), unit test, plan snapshot
    generator (p0_freeze.py), instrument hash file.

    python3 tools/phase13/p0_freeze.py
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = Path("/home/junchuan/robot/pixel2sim_phase13_plan.md")
INSTRUMENT_HASH = Path("/mnt/E/pixel2sim/runs_p13/p0/instrument_hash.json")
FROZEN_FILES = [
    "configs/gate_p13.yaml",                       # gate
    "docs/phase13/protocol.md",                    # protocol
    "tools/phase13/final_gate.py",                 # final evaluation
    "tools/phase13/collect_gate_inputs.py",        # collection
    "tools/phase13/verify_freeze.py",              # freeze verification
    "tools/phase9/clean_render_audit.py",          # audit (four-check upgrade)
    "tests/unit/metrics/test_phase13_gate.py",     # unit tests
    "tools/phase13/p0_freeze.py",                  # plan snapshot generator
    str(INSTRUMENT_HASH),                          # instrument hash record
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(key: str) -> Path:
    p = Path(key)
    return p if p.is_absolute() else ROOT / key


def main() -> int:
    plan_stat = PLAN.stat()
    payload = {
        "stage": "phase13_p0_freeze",
        "frozen_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan": "phase13_plan_v2",
        "plan_path": str(PLAN),
        "plan_sha256": sha(PLAN),
        "plan_mtime_ns": plan_stat.st_mtime_ns,
        "plan_mtime_iso": _dt.datetime.fromtimestamp(
            plan_stat.st_mtime).astimezone().isoformat(),
        "plan_size_bytes": plan_stat.st_size,
        "worker_started_at": "2026-12-25T18:04:56+08:00",
        "baseline_source_commit": "c220d29",
        "matched_set_file": "/mnt/E/pixel2sim/runs_p13/p0/matched_set_frozen.json",
        "matched_set_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p13/p0/matched_set_frozen.json")),
        "gt_composites_file": "/mnt/E/pixel2sim/runs_p13/p0/gt_composites_frozen.json",
        "gt_composites_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p13/p0/gt_composites_frozen.json")),
        "files": {key: sha(_resolve(key)) for key in FROZEN_FILES},
        "frozen_categories": {
            "configs/gate_p13.yaml": "gate",
            "docs/phase13/protocol.md": "protocol",
            "tools/phase13/final_gate.py": "final_gate",
            "tools/phase13/collect_gate_inputs.py": "collect_gate_inputs",
            "tools/phase13/verify_freeze.py": "verify_freeze",
            "tools/phase9/clean_render_audit.py": "audit",
            "tests/unit/metrics/test_phase13_gate.py": "unit_test",
            "tools/phase13/p0_freeze.py": "plan_snapshot",
            str(INSTRUMENT_HASH): "instrument_hash",
        },
        "amendments": {},
    }
    out = ROOT / "docs" / "phase13" / "p0_freeze.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({"plan_sha256": payload["plan_sha256"],
                      "files": len(payload["files"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
