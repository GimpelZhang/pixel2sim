#!/usr/bin/env python3
"""Phase 18 P0: plan snapshot + 9-file frozen manifest."""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = Path("/home/junchuan/robot/pixel2sim_phase18_plan.md")
INSTRUMENT_HASH = Path("/mnt/E/pixel2sim/runs_p18/p0/instrument_hash.json")
FROZEN_FILES = [
    "configs/gate_p18.yaml",
    "docs/phase18/protocol.md",
    "tools/phase18/final_gate.py",
    "tools/phase18/collect_gate_inputs.py",
    "tools/phase18/verify_freeze.py",
    "tools/phase18/clean_render_audit.py",
    "tests/unit/metrics/test_phase18_gate.py",
    "tools/phase18/p0_freeze.py",
    str(INSTRUMENT_HASH),
]
CATEGORIES = {
    "configs/gate_p18.yaml": "gate",
    "docs/phase18/protocol.md": "protocol",
    "tools/phase18/final_gate.py": "final_gate",
    "tools/phase18/collect_gate_inputs.py": "collect_gate_inputs",
    "tools/phase18/verify_freeze.py": "verify_freeze",
    "tools/phase18/clean_render_audit.py": "audit",
    "tests/unit/metrics/test_phase18_gate.py": "unit_test",
    "tools/phase18/p0_freeze.py": "plan_snapshot",
    str(INSTRUMENT_HASH): "instrument_hash",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(key: str) -> Path:
    p = Path(key)
    return p if p.is_absolute() else ROOT / key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    out = ROOT / "docs" / "phase18" / "p0_freeze.json"
    if out.exists() and not args.force:
        raise SystemExit(
            f"refusing to overwrite frozen manifest {out}; pass --force "
            "(and record an amendment reason) if re-freezing is intentional")
    plan_stat = PLAN.stat()
    payload = {
        "stage": "phase18_p0_freeze",
        "frozen_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan": "phase18_plan_v2",
        "plan_path": str(PLAN),
        "plan_sha256": sha(PLAN),
        "plan_mtime_ns": plan_stat.st_mtime_ns,
        "plan_mtime_iso": _dt.datetime.fromtimestamp(
            plan_stat.st_mtime).astimezone().isoformat(),
        "plan_size_bytes": plan_stat.st_size,
        "worker_started_at": "2026-12-27T15:33:24+08:00",
        "baseline_source_commit": "635156c",
        "matched_set_file": "/mnt/E/pixel2sim/runs_p18/p0/matched_set_frozen.json",
        "matched_set_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p18/p0/matched_set_frozen.json")),
        "gt_composites_file": "/mnt/E/pixel2sim/runs_p18/p0/gt_composites_frozen.json",
        "gt_composites_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p18/p0/gt_composites_frozen.json")),
        "files": {key: sha(_resolve(key)) for key in FROZEN_FILES},
        "attached_files": {
            "docs/phase18/bridge_table.md": sha(
                ROOT / "docs" / "phase18" / "bridge_table.md"),
            "/mnt/E/pixel2sim/runs_p18/p0/bridge_table.json": sha(Path(
                "/mnt/E/pixel2sim/runs_p18/p0/bridge_table.json")),
            "docs/phase18/specs.md": sha(
                ROOT / "docs" / "phase18" / "specs.md"),
            "/mnt/E/pixel2sim/runs_p18/p0/specs.json": sha(Path(
                "/mnt/E/pixel2sim/runs_p18/p0/specs.json")),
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
