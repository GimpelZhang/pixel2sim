#!/usr/bin/env python3
"""Phase 6 P5: one-command RSI CI (generate + gate + D1 regression + decision).

    tools/run.sh python tools/phase6/rsi_ci.py run --round 1 \
        --out /mnt/E/pixel2sim/runs_p6/p5/rsi_ci

Each round:
  1. generate candidates from ``configs/rsi_auto.yaml`` (the only template
     source); candidates are evidence-gated (>=3 objects and >=3 occurrences);
  2. run the dual-end equivalence gate (native scalar vs torch tensor, value,
     input immutability, gradient vs finite difference);
  3. run the D1 regression (four layers) unless ``--regression-summary`` is
     supplied (or ``--skip-regression`` for a gate-only dry run);
  4. admit (gate-and-hold): accepted candidates stay in ``pending_cp3.json``;
     nothing is written into ``src/p2s/dsl/helpers.py`` before CP3 approval.

Decision records are written as ``round_<N>_decision.json`` and appended to
``rsi_ci_history.jsonl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")


def _load_rsi_auto():
    path = ROOT / "tools" / "phase5" / "rsi_auto.py"
    spec = importlib.util.spec_from_file_location("rsi_auto", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def build_decision(round_index: int, config_path: Path, config: dict[str, Any],
                   generate_index: dict[str, Any], gate_report: dict[str, Any],
                   admission: dict[str, Any], regression: dict[str, Any]
                   ) -> dict[str, Any]:
    evidence_templates = [item for item in generate_index.get("templates") or []
                          if item.get("meets_threshold")]
    return {
        "schema_version": 1,
        "round": int(round_index),
        "created_at": _dt.datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "config": str(config_path),
        "template_library_size": len(config.get("generation", {}).get(
            "templates") or []),
        "candidates_before_gate": {
            "count": len(evidence_templates),
            "names": [item.get("name") for item in evidence_templates],
            "evidence": evidence_templates,
            "threshold_requirement": ">=3 objects and >=3 occurrences",
            "threshold_ok": len(evidence_templates) >= 3,
        },
        "gate": {
            "accepted": gate_report.get("accepted") or [],
            "rejected": gate_report.get("rejected") or [],
            "results": gate_report.get("results") or [],
        },
        "regression": regression,
        "admission": admission,
        "applied_to_helpers": False,
        "note": ("gate-and-hold: accepted candidates are pending CP3; helpers.py "
                 "is only updated after user final review"),
    }


def run_ci(round_index: int, out_root: Path, config_path: Path, *,
           regression_summary: Path | None = None,
           skip_regression: bool = False,
           regression_out_root: Path | None = None,
           timeout_s: float = 7200.0) -> dict[str, Any]:
    rsi_auto = _load_rsi_auto()
    config = rsi_auto._load_config(config_path)
    round_dir = out_root / f"round{round_index}"
    round_dir.mkdir(parents=True, exist_ok=True)
    generate_index = rsi_auto.generate(config, round_dir)
    gate_report = rsi_auto.gate(config, round_dir)
    regression: dict[str, Any] = {"status": "skipped", "ok": None,
                                  "summary": None}
    summary_path = regression_summary
    if not skip_regression and summary_path is None:
        reg_out = (regression_out_root
                   if regression_out_root is not None
                   else round_dir / "regression" / "run1")
        reg_out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, str(ROOT / "tests" / "regression" / "run_all.py"),
               "run", "--out", str(reg_out)]
        print(f"[rsi_ci] round {round_index}: running D1 regression "
              f"-> {reg_out}", flush=True)
        try:
            proc = subprocess.run(cmd, cwd=str(ROOT), timeout=timeout_s)
            rc = int(proc.returncode)
        except Exception as exc:
            rc = -1
            print(f"[rsi_ci] regression error: {type(exc).__name__}: {exc}",
                  flush=True)
        summary_path = reg_out / "summary.json"
        regression = {"status": "ran", "returncode": rc,
                      "summary": str(summary_path),
                      "ok": None}
    if summary_path is not None and Path(summary_path).exists():
        summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
        regression = {
            "status": "ran",
            "returncode": regression.get("returncode", 0),
            "summary": str(summary_path),
            "ok": bool(summary.get("ok")),
            "duration_s": summary.get("duration_s"),
        }
    admission = rsi_auto.admit(config, round_dir, summary_path
                               if Path(summary_path or "").exists() else None)
    decision = build_decision(round_index, config_path, config,
                              generate_index, gate_report, admission, regression)
    _write_json(round_dir / f"round_{round_index}_decision.json", decision)
    history = out_root / "rsi_ci_history.jsonl"
    with history.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(decision, ensure_ascii=False) + "\n")
    summary = {
        "round": round_index,
        "candidates_before_gate": decision["candidates_before_gate"]["count"],
        "threshold_ok": decision["candidates_before_gate"]["threshold_ok"],
        "gate_accepted": decision["gate"]["accepted"],
        "gate_rejected": decision["gate"]["rejected"],
        "regression_ok": regression.get("ok"),
        "admission_decision": admission.get("decision"),
        "pending_cp3": admission.get("pending_cp3"),
        "decision_file": str(round_dir / f"round_{round_index}_decision.json"),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--round", type=int, required=True)
    run_parser.add_argument("--config", default=str(ROOT / "configs" / "rsi_auto.yaml"))
    run_parser.add_argument("--out",
                            default=str(DATA_ROOT / "runs_p6" / "p5" / "rsi_ci"))
    run_parser.add_argument("--regression-summary", default=None)
    run_parser.add_argument("--skip-regression", action="store_true")
    run_parser.add_argument("--regression-out", default=None)
    run_parser.add_argument("--timeout", type=float, default=7200.0)
    args = parser.parse_args(argv)
    summary = run_ci(
        args.round, Path(args.out), Path(args.config),
        regression_summary=(Path(args.regression_summary)
                            if args.regression_summary else None),
        skip_regression=bool(args.skip_regression),
        regression_out_root=(Path(args.regression_out)
                             if args.regression_out else None),
        timeout_s=args.timeout)
    ok = (summary["threshold_ok"] and summary["regression_ok"] is not False
          and summary["admission_decision"] != "rejected_regression")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
