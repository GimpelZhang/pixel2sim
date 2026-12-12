#!/usr/bin/env python3
"""Phase 3 P8: aggregate the evaluation runs into the acceptance numbers."""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p3")


def _latest(base: Path, pattern: str) -> dict | None:
    paths = sorted(glob.glob(str(base / pattern / "summary.json")))
    if not paths:
        return None
    return json.loads(Path(paths[-1]).read_text(encoding="utf-8"))


def _object_block(summary: dict | None) -> dict:
    if not summary:
        return {"missing": True}
    return {
        "run_id": summary.get("run_id"), "n": summary.get("n"),
        "executable": summary.get("executable"),
        "executable_rate": summary.get("executable_rate"),
        "physics_ok": summary.get("physics_ok"),
        "framed_iou_mean": summary.get("framed_iou_mean"),
        "framed_iou_n": summary.get("framed_iou_n"),
        "calls_max": summary.get("calls_max"),
        "calls_mean": summary.get("calls_mean"),
    }


def _scene_block(summary: dict | None) -> dict:
    if not summary:
        return {"missing": True}
    scenes = []
    for entry in summary.get("scenes", []):
        sr = (entry.get("summary") or {}).get("scene_report") or {}
        scenes.append({
            "scene_id": entry.get("scene_id"),
            "ok": entry.get("ok"),
            "ppen_percent": (sr.get("scan") or {}).get("ppen_percent"),
            "passed": sr.get("passed"),
            "interaction_ok": (entry.get("interaction") or {}).get("ok"),
            "rounds": (entry.get("summary") or {}).get("rounds"),
        })
    return {"run_id": summary.get("run_id"), "scenes": scenes,
            "passed": sum(bool(s["passed"] and s["interaction_ok"]) for s in scenes),
            "n": len(scenes)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", default=str(DEFAULT_RUNS))
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p3/p8_results.json")
    args = parser.parse_args(argv)
    base = Path(args.runs)
    result = {
        "c3": _object_block(_latest(base, "p8_c3_dev")),
        "c4": _object_block(_latest(base, "p8_perceived_*")),
        "c8": _object_block(_latest(base, "p8_gt_*")),
        "c5": _scene_block(_latest(base, "p8_scenes_*")),
    }
    out = Path(args.out)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
