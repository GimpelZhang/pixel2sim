#!/usr/bin/env python3
"""Phase 4 P1/D2: B6 test_gt before/after comparison.

Runs the fixed B6 protocol (30 benchmark programs x 5 seeds, GT evidence,
frozen optimizer config) with the Phase 4 fit mechanisms (per-view direction
gating + parsimony from configs/quality.yaml), optionally in parallel across
seeds, and compares against the Phase 2 baseline summary
(``runs/phase2/test_gt/summary.json``: 5/30 programs, 66/150 seeds).

    tools/run.sh python tools/phase4/fit_trust_eval.py \
        --out /mnt/E/pixel2sim/runs_p4/test_gt --workers 3 \
        --doc docs/phase4/fit_trust.md
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
BASELINE_SUMMARY = ROOT / "runs" / "phase2" / "test_gt" / "summary.json"
SEEDS = [0, 1, 2, 3, 4]
CONFIG = "configs/optimizer.frozen.yaml"


def _run_seed(seed: int, out_root: Path) -> dict[str, Any]:
    out = out_root / f"seed{seed}"
    if (out / "summary.json").exists():
        return {"seed": seed, "skipped": True, "out": str(out)}
    cmd = [sys.executable, "-m", "p2s.cli", "benchmark", "run",
           "--set", "test", "--evidence", "gt", "--seeds", str(seed),
           "--out", str(out), "--config", CONFIG,
           "--max-seconds", "30"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return {"seed": seed, "returncode": proc.returncode,
            "tail": ((proc.stdout or "") + (proc.stderr or ""))[-1000:],
            "out": str(out)}


def _load_seed_summaries(out_root: Path) -> dict[int, dict[str, Any]]:
    out = {}
    for seed in SEEDS:
        path = out_root / f"seed{seed}" / "summary.json"
        if path.exists():
            out[seed] = json.loads(path.read_text(encoding="utf-8"))
    return out


def _aggregate(summaries: dict[int, dict[str, Any]]) -> dict[str, Any]:
    programs: dict[str, list[dict[str, Any]]] = {}
    for seed, summary in summaries.items():
        for program in summary.get("programs") or []:
            for item in program.get("seeds") or []:
                entry = dict(item)
                entry["seed"] = seed
                programs.setdefault(program["program"], []).append(entry)
    rows = []
    for name, items in sorted(programs.items()):
        items = sorted(items, key=lambda item: item["seed"])
        iou_all = all(item["framed_iou"] >= 0.75 for item in items)
        max_duration = max(item["duration_s"] for item in items)
        recovered_count = sum(bool(item["param_recovery"]["recovered"])
                              for item in items)
        passed = iou_all and max_duration <= 30.0 and recovered_count >= 4
        rows.append({"program": name, "seeds": len(items),
                     "framed": [item["framed_iou"] for item in items],
                     "recovered_seeds": recovered_count,
                     "iou_all": iou_all,
                     "max_duration_s": max_duration,
                     "passed": passed})
    counts = sum(row["seeds"] for row in rows)
    durations = sorted(
        item["duration_s"] for summary in summaries.values()
        for program in summary.get("programs") or []
        for item in program.get("seeds") or [])
    median_duration = (durations[len(durations) // 2] if durations else None)
    return {
        "programs": len(rows),
        "programs_passed": sum(row["passed"] for row in rows),
        "iou_passed": sum(row["iou_all"] for row in rows),
        "recovered_programs": sum(row["recovered_seeds"] >= 4 for row in rows),
        "seeds_recovered": sum(row["recovered_seeds"] for row in rows),
        "seeds_total": counts,
        "median_duration_s": median_duration,
        "rows": rows,
    }


def _baseline_metrics() -> dict[str, Any]:
    if not BASELINE_SUMMARY.exists():
        return {}
    summary = json.loads(BASELINE_SUMMARY.read_text(encoding="utf-8"))
    programs = summary.get("programs") or []
    framed = sorted(item["framed_iou"] for program in programs
                    for item in program.get("seeds") or [])
    durations = sorted(item["duration_s"] for program in programs
                       for item in program.get("seeds") or [])
    return {
        "programs": len(programs),
        "programs_passed": sum(1 for program in programs if program.get("passed")),
        "iou_passed": sum(1 for program in programs if program.get("iou_all")),
        "seeds_recovered": sum(int(program.get("param_recovered") or 0)
                               for program in programs),
        "seeds_total": sum(len(program.get("seeds") or []) for program in programs),
        "framed_mean": sum(framed) / len(framed) if framed else None,
        "median_duration_s": (durations[len(durations) // 2] if durations else None),
    }


def _write_doc(path: Path, baseline: dict[str, Any],
               after: dict[str, Any]) -> None:
    baseline_seed_rate = (baseline.get("seeds_recovered", 0)
                          / baseline.get("seeds_total", 1)
                          if baseline.get("seeds_total") else 0.0)
    after_seed_rate = (after["seeds_recovered"] / after["seeds_total"]
                       if after["seeds_total"] else 0.0)
    after_framed = [value for row in after["rows"] for value in row["framed"]]
    lines = [
        "# Phase 4 P1 · 拟合可信度（D2）", "",
        "协议：B6 test_gt（30 基准程序 × 5 种子、GT 证据、`configs/optimizer.frozen.yaml`）；",
        "改后启用 `configs/quality.yaml` 的逐视图方向门控与 parsimony（阈值 0.002，CP1 冻结）。",
        "",
        "| 指标 | 基线（Phase 2 B6） | 改后（P1） |",
        "| :--- | ---: | ---: |",
        f"| 程序级达标 | {baseline.get('programs_passed')}/30 | "
        f"{after['programs_passed']}/{after['programs']} |",
        f"| Framed 达标程序 | {baseline.get('iou_passed')}/30 | "
        f"{after['iou_passed']}/{after['programs']} |",
        f"| 程序级参数找回（≥4/5 种子） | {baseline.get('programs_passed')}/30 | "
        f"{after['recovered_programs']}/{after['programs']} |",
        f"| 逐 seed 找回 | {baseline.get('seeds_recovered')}/"
        f"{baseline.get('seeds_total', 150)} | "
        f"{after['seeds_recovered']}/{after['seeds_total']} |",
        f"| 逐 seed 找回率 | {baseline_seed_rate:.3f} | {after_seed_rate:.3f} |",
        f"| Framed 均值 | {baseline.get('framed_mean', float('nan')):.4f} | "
        f"{(sum(after_framed) / len(after_framed)) if after_framed else float('nan'):.4f} |",
        "",
        "软目标：程序级 +2（7/30）或逐 seed 相对 +15%；Framed 不下降。",
        "软目标未达时如实记录，不改判定门槛。",
        "",
        "结论：见上行数字；本表同时保留逐程序结果以便复核"
        f"（数据：`{DATA_ROOT}/runs_p4/test_gt/aggregate.json`）。",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p4" / "test_gt"))
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase4" / "fit_trust.md"))
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(_run_seed, seed, out_root) for seed in SEEDS]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            print(f"[fit-trust] seed {result['seed']} rc={result.get('returncode')} "
                  f"{result.get('tail', '')[-200:]}", flush=True)
    summaries = _load_seed_summaries(out_root)
    after = _aggregate(summaries)
    baseline = _baseline_metrics()
    payload = {"baseline": baseline, "after": after}
    (out_root / "aggregate.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_doc(Path(args.doc), baseline, after)
    print(json.dumps({key: value for key, value in after.items() if key != "rows"},
                     indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
