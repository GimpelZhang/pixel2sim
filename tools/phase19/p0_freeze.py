#!/usr/bin/env python3
"""Phase 19 P0: plan snapshot + 9-file frozen manifest + evidence provenance."""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = Path("/home/junchuan/robot/pixel2sim_phase19_plan.md")
INSTRUMENT_HASH = Path("/mnt/E/pixel2sim/runs_p19/p0/instrument_hash.json")
P18_EVIDENCE = [
    "runs_p18/p0/gap_budget.json",
    "runs_p18/p0/mask_clean_probe.json",
    "runs_p18/p0/arm2_identity_check.json",
    "runs_p18/p0/attribution_disambiguation.json",
    "runs_p18/p0/extent_attribution.json",
    "runs_p18/p0/oracle_arm_audit.json",
]
P18_SCRIPTS = [
    "tools/phase18/gap_budget.py",
    "tools/phase18/mask_clean_probe.py",
    "tools/phase18/arm2_identity_check.py",
]
P19_EVIDENCE = [
    "runs_p19/p0/clean_chain.json",
    "runs_p19/p0/arm2_decomposition.json",
    "runs_p19/p0/bleed_pairs.json",
    "runs_p19/p0/prompt_audit.json",
    "runs_p19/p0/prompt_sensitivity.json",
    "runs_p19/p0/cleaning_baselines.json",
    "runs_p19/p0/zero_visible_point_objects.json",
    "runs_p19/p0/specs.json",
    "runs_p19/p0/bridge_table.json",
    "runs_p19/p0/baseline.json",
    "runs_p19/p0/off_arm_reproduction.json",
    "runs_p19/p0/cp0_decision.json",
    "runs_p19/p0/no_plan_link_rows.json",
    "runs_p19/p0/p0_baseline.json",
]
FROZEN_FILES = [
    "configs/gate_p19.yaml",
    "docs/phase19/protocol.md",
    "tools/phase19/final_gate.py",
    "tools/phase19/collect_gate_inputs.py",
    "tools/phase19/verify_freeze.py",
    "tools/phase19/clean_render_audit.py",
    "tests/unit/metrics/test_phase19_gate.py",
    "tools/phase19/p0_freeze.py",
    str(INSTRUMENT_HASH),
]
CATEGORIES = {
    "configs/gate_p19.yaml": "gate",
    "docs/phase19/protocol.md": "protocol",
    "tools/phase19/final_gate.py": "final_gate",
    "tools/phase19/collect_gate_inputs.py": "collect_gate_inputs",
    "tools/phase19/verify_freeze.py": "verify_freeze",
    "tools/phase19/clean_render_audit.py": "audit",
    "tests/unit/metrics/test_phase19_gate.py": "unit_test",
    "tools/phase19/p0_freeze.py": "plan_snapshot",
    str(INSTRUMENT_HASH): "instrument_hash",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def attached_keys() -> list[str]:
    keys = [
        "docs/phase19/bridge_table.md",
        "docs/phase19/specs.md",
        "runs_p19/p0/bridge_table.json",
        "runs_p19/p0/specs.json",
        *P19_EVIDENCE,
        *P18_EVIDENCE,
        *P18_SCRIPTS,
    ]
    return list(dict.fromkeys(keys))


def _resolve(key: str) -> Path:
    p = Path(key)
    if p.is_absolute():
        return p
    repo = ROOT / key
    if repo.exists():
        return repo
    data = Path("/mnt/E/pixel2sim") / key
    if data.exists():
        return data
    return repo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    out = ROOT / "docs" / "phase19" / "p0_freeze.json"
    if out.exists() and not args.force:
        raise SystemExit(
            f"refusing to overwrite frozen manifest {out}; pass --force "
            "(and record an amendment reason) if re-freezing is intentional")
    plan_stat = PLAN.stat()
    p18_rec = Path("/mnt/E/pixel2sim/runs_p18/p5/phase19_recommendations.json")
    attached_keys_list = attached_keys()
    payload = {
        "stage": "phase19_p0_freeze",
        "frozen_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan": "phase19_plan_v2",
        "plan_path": str(PLAN),
        "plan_sha256": sha(PLAN),
        "plan_mtime_ns": plan_stat.st_mtime_ns,
        "plan_mtime_iso": _dt.datetime.fromtimestamp(
            plan_stat.st_mtime).astimezone().isoformat(),
        "plan_size_bytes": plan_stat.st_size,
        "worker_started_at": "2026-12-27T21:34:18+08:00",
        "baseline_source_commit": "7c7fc8b",
        "matched_set_file": "/mnt/E/pixel2sim/runs_p19/p0/matched_set_frozen.json",
        "matched_set_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p19/p0/matched_set_frozen.json")),
        "gt_composites_file":
            "/mnt/E/pixel2sim/runs_p19/p0/gt_composites_frozen.json",
        "gt_composites_file_sha256": sha(Path(
            "/mnt/E/pixel2sim/runs_p19/p0/gt_composites_frozen.json")),
        "files": {key: sha(_resolve(key)) for key in FROZEN_FILES},
        "attached_files": {key: sha(_resolve(key))
                           for key in attached_keys_list},
        "frozen_categories": dict(CATEGORIES),
        "evidence_provenance": {
            "p18_scripts": {key: sha(_resolve(key)) for key in P18_SCRIPTS},
            "p18_evidence_jsons": {key: sha(_resolve(key))
                                   for key in P18_EVIDENCE},
            "p19_p0_evidence_jsons": {key: sha(_resolve(key))
                                      for key in P19_EVIDENCE},
            "p18_scripts_commit": "520885d",
            "note": ("three P18 post-closeout diagnostic scripts committed "
                     "first on phase19 before any citation as frozen anchor; "
                     "sha256 of all evidence JSONs frozen here"),
        },
        "archive_override": {
            "recorded_at": "2026-12-27",
            "user_instruction": (
                "执行~/robot/pixel2sim_phase19_plan.md, 需要决策的地方全都按"
                "Plan建议的来。"),
            "plan_recorded_directive": (
                "用户 2026-12-27 明示指令（「缩小差距，新底座可接受」并要求"
                "编写本计划）"),
            "p18_record_not_rewritten": True,
            "p18_recommendations_path": str(p18_rec),
            "p18_recommendations_sha256": sha(p18_rec),
            "p18_archive_trigger_met": bool(
                (json.loads(p18_rec.read_text(encoding="utf-8")).get("archive")
                 or {}).get("trigger_met")),
        },
        "amendments": {},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({"plan_sha256": payload["plan_sha256"],
                      "files": len(payload["files"]),
                      "attached_files": len(payload["attached_files"])},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
