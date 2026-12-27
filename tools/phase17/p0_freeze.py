#!/usr/bin/env python3
"""Phase 17 P0: record the plan snapshot + 9-file frozen manifest.

Writes ``docs/phase17/p0_freeze.json`` with:
  * plan path / sha256 / mtime / size (opening snapshot);
  * hashes of the 9 frozen files: gate, protocol, final_gate, collect_gate_inputs,
    verify_freeze, audit (clean_render_audit.py), unit test, plan snapshot
    generator (p0_freeze.py), instrument hash file.

    python3 tools/phase17/p0_freeze.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = Path("/home/junchuan/robot/pixel2sim_phase17_plan.md")
INSTRUMENT_HASH = Path("/mnt/E/pixel2sim/runs_p17/p0/instrument_hash.json")
FROZEN_FILES = [
    "configs/gate_p17.yaml",                       # gate
    "docs/phase17/protocol.md",                    # protocol
    "tools/phase17/final_gate.py",                 # final evaluation
    "tools/phase17/collect_gate_inputs.py",        # collection
    "tools/phase17/verify_freeze.py",              # freeze verification
    "tools/phase17/clean_render_audit.py",         # audit (six-check)
    "tests/unit/metrics/test_phase17_gate.py",     # unit tests
    "tools/phase17/p0_freeze.py",                  # plan snapshot generator
    str(INSTRUMENT_HASH),                          # instrument hash record
]
CATEGORIES = {
    "configs/gate_p17.yaml": "gate",
    "docs/phase17/protocol.md": "protocol",
    "tools/phase17/final_gate.py": "final_gate",
    "tools/phase17/collect_gate_inputs.py": "collect_gate_inputs",
    "tools/phase17/verify_freeze.py": "verify_freeze",
    "tools/phase17/clean_render_audit.py": "audit",
    "tests/unit/metrics/test_phase17_gate.py": "unit_test",
    "tools/phase17/p0_freeze.py": "plan_snapshot",
    str(INSTRUMENT_HASH): "instrument_hash",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(key: str) -> Path:
    p = Path(key)
    return p if p.is_absolute() else ROOT / key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true",
                        help="overwrite an existing frozen manifest")
    args = parser.parse_args(argv)
    out = ROOT / "docs" / "phase17" / "p0_freeze.json"
    if out.exists() and not args.force:
        raise SystemExit(
            f"refusing to overwrite frozen manifest {out}; pass --force "
            "(and record an amendment reason) if re-freezing is intentional")
    plan_stat = PLAN.stat()
    payload = {
        "stage": "phase17_p0_freeze",
        "frozen_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan": "phase17_plan_v2",
        "plan_path": str(PLAN),
        "plan_sha256": sha(PLAN),
        "plan_mtime_ns": plan_stat.st_mtime_ns,
        "plan_mtime_iso": _dt.datetime.fromtimestamp(
            plan_stat.st_mtime).astimezone().isoformat(),
        "plan_size_bytes": plan_stat.st_size,
        "worker_started_at": "2026-12-27T10:59:30+08:00",
        "baseline_source_commit": "17cf7de",
        "matched_set_file": "/mnt/E/pixel2sim/runs_p17/p0/matched_set_frozen.json",
        "matched_set_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p17/p0/matched_set_frozen.json")),
        "gt_composites_file": "/mnt/E/pixel2sim/runs_p17/p0/gt_composites_frozen.json",
        "gt_composites_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p17/p0/gt_composites_frozen.json")),
        "files": {key: sha(_resolve(key)) for key in FROZEN_FILES},
        "attached_files": {
            "docs/phase17/bridge_table.md": sha(
                ROOT / "docs" / "phase17" / "bridge_table.md"),
            "/mnt/E/pixel2sim/runs_p17/p0/bridge_table.json": sha(Path(
                "/mnt/E/pixel2sim/runs_p17/p0/bridge_table.json")),
            "docs/phase17/specs.md": sha(
                ROOT / "docs" / "phase17" / "specs.md"),
            "/mnt/E/pixel2sim/runs_p17/p0/specs.json": sha(Path(
                "/mnt/E/pixel2sim/runs_p17/p0/specs.json")),
        },
        "frozen_categories": dict(CATEGORIES),
        "amendments": {},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({"plan_sha256": payload["plan_sha256"],
                      "files": len(payload["files"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
