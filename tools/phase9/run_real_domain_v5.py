#!/usr/bin/env python3
"""Phase 9 P6: real-photo domain closure v5 (YCB 5 scenes, F6).

Steps:
  1. run the tabletop pipeline (Phase 5 runner, which now embeds the Phase 9
     P1 measurement recheck/association and GPU-memory fix) on YCB-Video 5
     scenes under ``runs_p9/p6_work``;
  2. migrate the P4 parametric appearance/lights (clean, no observation-baked
     textures, no backdrop) to the real delivery runs -> ``runs_p9/p6/appearance``;
  3. unified C5 predicate (unchanged thresholds) + executability;
  4. four-dimension real-domain boundary evaluation (thresholds verbatim)
     on the appearance runs;
  5. write ``runs_p9/p6/real_photos_summary.json`` for the P8 gate.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase9/run_real_domain_v5.py \
        --stage all
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = ["000050", "000055", "000049", "000057", "000051"]


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["run", "appearance", "boundary", "all"])
    parser.add_argument("--run-id", default="ycb_v5")
    parser.add_argument("--work-root", default="/mnt/E/pixel2sim/runs_p9/p6_work")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p9/p6")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    work_root = Path(args.work_root)
    out_root = Path(args.out_root)
    run_root = work_root / args.run_id
    adapted = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")

    if args.stage in ("run", "all"):
        import tools.phase5.run_real_photos as rp

        rc = rp.main(["--out", str(work_root), "--run-id", args.run_id,
                      "--workers", str(args.workers), "--no-doc",
                      "--scenes", ",".join(scenes)])
        print(f"[p6] phase5 real runner rc={rc}", flush=True)

    appearance_root = out_root / "appearance"
    if args.stage in ("appearance", "all"):
        from p2s.appearance.fit_materials import fit_run

        for scene in scenes:
            src = run_root / scene
            if not (src / "scene" / "scene.xml").exists():
                print(f"[p6] {scene}: missing run, skip appearance", flush=True)
                continue
            started = time.monotonic()
            params = fit_run(src, adapted / scene / "cameras.json",
                             adapted / scene, appearance_root / scene)
            print(f"[p6] appearance {scene}: "
                  f"{len(params['materials'])} materials in "
                  f"{round(time.monotonic() - started, 1)}s", flush=True)

    summary_path = run_root / "real_photos_summary.json"
    payload = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    records = payload.get("scenes") or []
    planned = sum(int(r.get("planned_count") or 0) for r in records if not r.get("error"))
    exported = sum(len(r.get("exported_objects") or []) for r in records if not r.get("error"))
    executability = (100.0 * exported / planned) if planned else None
    c5_pass = sum(1 for r in records if r.get("c5_ok"))
    calls = sum(int(r.get("total_calls") or 0) for r in records
                if r.get("total_calls") is not None)
    for r in records:
        if not r.get("c5_ok") and not r.get("error"):
            pass
    boundary_path = out_root / "sim2real_boundary_v5.json"
    boundary: dict[str, Any] = {}
    if args.stage in ("boundary", "all"):
        import tools.phase7.sim2real_boundary_eval as sbe

        rc = sbe.main(["--ycb-run-root", str(appearance_root),
                       "--scenes", "ycbv:" + "+".join(scenes),
                       "--out", str(boundary_path)])
        print(f"[p6] boundary eval rc={rc}", flush=True)
    if boundary_path.exists():
        boundary = json.loads(boundary_path.read_text(encoding="utf-8"))
    dims = boundary.get("dimensions") or {}
    lighting_pass = bool((dims.get("lighting") or {}).get("passed"))
    summary = {
        "stage": "phase9_p6_real_domain_v5",
        "run_root": str(run_root),
        "appearance_root": str(appearance_root),
        "scenes": records,
        "scenes_count": len(records),
        "planned_objects": planned,
        "exported_objects": exported,
        "executability_percent": executability,
        "ycb_c5_passed": c5_pass,
        "ycb_c5_total": len(records),
        "total_calls": calls,
        "boundary": {
            "path": str(boundary_path) if boundary_path.exists() else None,
            "dimensions": dims,
            "lighting_boundary_passed": lighting_pass,
            "material_record_only": dims.get("material"),
            "scale": dims.get("scale"),
            "domain": dims.get("domain"),
            "overall_passed": boundary.get("passed"),
        },
        "F6_hard_pass": bool(
            len(records) == 5 and c5_pass >= 3 and lighting_pass
            and executability is not None and executability >= 85.0),
    }
    _write(out_root / "real_photos_summary.json", summary)
    print(f"[p6] c5={c5_pass}/{len(records)} exec={executability} "
          f"calls={calls} lighting={lighting_pass} "
          f"F6_hard={summary['F6_hard_pass']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
