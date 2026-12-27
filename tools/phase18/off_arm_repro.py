#!/usr/bin/env python3
"""Phase 18 P0: fresh off-arm reproduction check (det_guard path).

Re-measures the repaired off arm (runs_p17/p0/off_arm_repaired) with Phase 18
caches under runs_p18 (never writes runs_p17).  Hard rule: all 9 non-DINO
metrics exactly reproduce (delta=0); DINOv3 reproduces 0.6613691568 within
B8 tolerance 1e-3 and passes the absolute floor 0.6584620916108925.

    tools/run.sh python tools/phase18/off_arm_repro.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P18 = DATA_ROOT / "runs_p18"
DEFAULT_OUT = RUNS_P18 / "p0" / "off_arm_reproduction.json"


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--tolerance", type=float, default=1.0e-3)
    args = parser.parse_args(argv)
    import tools.phase17.mechanism_eval as me
    from tools.phase17.symlink_guard import find_symlinks

    # redirect all caches/writes into runs_p18 (keep runs_p17 read-only)
    me.RUNS_P17 = RUNS_P18
    (RUNS_P18 / "alignment_cache").mkdir(parents=True, exist_ok=True)
    (RUNS_P18 / "dinov3_cache").mkdir(parents=True, exist_ok=True)
    (RUNS_P18 / "p0" / "dinov3_out_repro").mkdir(parents=True, exist_ok=True)
    tag = "p18_off_arm_repro"
    ev = me.eval_arm_root(me.OFF_ARM, tag, mechanism=None, measure_dinov3=True,
                          dinov3_out_root=RUNS_P18 / "p0" / "dinov3_out_repro")
    metrics = ev["metrics"]
    geom_checks = {}
    failed = []
    for key in me.NON_DINO_METRICS:
        got = metrics.get(key)
        want = me.BASELINE.get(key)
        delta = (float(got) - float(want)
                 if got is not None and want is not None else None)
        ok = bool(delta is not None and abs(delta) <= 1e-12)
        geom_checks[key] = {"got": got, "terminal": want, "delta": delta,
                            "exact_zero": ok}
        if not ok:
            failed.append(key)
    dino = metrics.get("delivered_arm_dinov3")
    dino_delta = (float(dino) - me.DINO_REPRO_BASELINE
                  if dino is not None else None)
    dino_ok = bool(dino is not None
                   and abs(float(dino) - me.DINO_REPRO_BASELINE)
                   <= args.tolerance)
    floor_ok = bool(dino is not None
                    and float(dino) >= me.ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    symlinks = find_symlinks(me.OFF_ARM)
    payload = {
        "stage": "phase18_p0_off_arm_reproduction_check",
        "generated_at": _now(),
        "off_arm": str(me.OFF_ARM),
        "tolerance_b8": float(args.tolerance),
        "passed": bool(not failed and dino_ok and floor_ok
                       and not symlinks),
        "geometry_all_exact_zero": not failed,
        "geometry_failed_metrics": failed,
        "geometry_checks": geom_checks,
        "off_arm_symlink_count": len(symlinks),
        "off_arm_symlink_free": not symlinks,
        "dinov3": {
            "measured": dino,
            "expected_reproduction": me.DINO_REPRO_BASELINE,
            "delta": dino_delta,
            "tolerance_b8": float(args.tolerance),
            "reproduction_ok": dino_ok,
            "hard_floor": me.ABSOLUTE_FLOOR_DINOV3,
            "floor_passed": floor_ok,
        },
        "two_state_baseline": dict(me.TWO_STATE_BASELINE),
        "metrics": metrics,
        "per_scene_dinov3": (ev.get("dinov3") or {}).get("per_scene"),
        "alignment_cameras": {
            "sources": ev.get("alignment_camera_sources"),
            "caches": str(RUNS_P18 / "alignment_cache" / tag)},
        "cache_root": str(RUNS_P18),
        "runs_p17_untouched": True,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({
        "passed": payload["passed"],
        "geometry_failed": failed,
        "dinov3": payload["dinov3"],
    }, indent=1))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
