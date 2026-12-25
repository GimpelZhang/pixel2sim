#!/usr/bin/env python3
"""Phase 12 P0: record the plan snapshot + frozen-file hashes.

Writes ``docs/phase12/p0_freeze.json`` with:
  * plan path / sha256 / mtime / size (the opening snapshot; prevents executing
    a stale plan version);
  * hashes of the P0 frozen files (gate config, protocol, checklist, gate
    scripts, gate unit tests).

    python3 tools/phase12/p0_freeze.py
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = Path("/home/junchuan/robot/pixel2sim_phase12_plan.md")
FROZEN_FILES = [
    "configs/gate_p12.yaml",
    "docs/phase12/protocol.md",
    "docs/phase12/plan_conformance_checklist.md",
    "tools/phase12/final_gate.py",
    "tools/phase12/collect_gate_inputs.py",
    "tools/phase12/verify_freeze.py",
    "tools/phase12/p0_baseline.py",
    "tools/phase12/p0_freeze.py",
    "tests/unit/metrics/test_phase12_gate.py",
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    plan_stat = PLAN.stat()
    payload = {
        "stage": "phase12_p0_freeze",
        "frozen_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan": "phase12_plan_v2",
        "plan_path": str(PLAN),
        "plan_sha256": sha(PLAN),
        "plan_mtime_ns": plan_stat.st_mtime_ns,
        "plan_mtime_iso": _dt.datetime.fromtimestamp(
            plan_stat.st_mtime).astimezone().isoformat(),
        "plan_size_bytes": plan_stat.st_size,
        "worker_started_at": "2026-12-25T10:50:30+08:00",
        "baseline_source_commit": "f937b85",
        "matched_set_file": "/mnt/E/pixel2sim/runs_p12/p0/matched_set_frozen.json",
        "matched_set_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p12/p0/matched_set_frozen.json")),
        "files": {rel: sha(ROOT / rel) for rel in FROZEN_FILES},
        "amendments": {},
    }
    out = ROOT / "docs" / "phase12" / "p0_freeze.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({"plan_sha256": payload["plan_sha256"],
                      "files": len(payload["files"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
