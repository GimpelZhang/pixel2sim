#!/usr/bin/env python3
"""Phase 10 P5: real-photo domain closure v6 + HB contrast (F5).

Stages:
  * ``run``        - YCB 5-scene tabletop pipeline (Phase 5 runner, includes
                     Phase 9 measurement/association/recheck + expanded P3
                     fixture priors) -> ``runs_p10/p5_work/ycb_v6``;
  * ``appearance`` - Phase 10 material work package: per-geom mask-median
                     parametric material fitting (``fit_materials_v2``) on the
                     real delivery runs -> ``runs_p10/p5/appearance_v2``;
  * ``boundary``   - real-domain boundary four dimensions on appearance runs;
  * ``hb``         - HB (HomebrewedDB) 5-scene contrast run (CP0 mandatory,
                     no gate) -> ``runs_p10/p5_work/hb_v1`` + appearance +
                     boundary;
  * ``all``        - run + appearance + boundary + summary (no HB).

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase10/real_photos_v6_run.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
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

YCB_SCENES = ["000050", "000055", "000049", "000057", "000051"]
HB_SCENES = ["000001", "000003", "000004", "000007", "000008"]


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _run_phase5(run_root_parent: Path, run_id: str, scenes: list[str],
                scene_root: Path | None, workers: int) -> int:
    import tools.phase5.run_real_photos as rp

    argv = ["--out", str(run_root_parent), "--run-id", run_id,
            "--workers", str(workers), "--no-doc", "--scenes", ",".join(scenes)]
    if scene_root is not None:
        argv += ["--scene-root", str(scene_root)]
    t0 = time.monotonic()
    rc = rp.main(argv)
    print(f"[p5] phase5 real runner {run_id} rc={rc} wall={time.monotonic()-t0:.0f}s",
          flush=True)
    return rc


def _appearance(run_root: Path, adapted: Path, scenes: list[str],
                out_root: Path) -> None:
    from p2s.appearance.fit_materials_v2 import fit_run_v2

    for scene in scenes:
        src = run_root / scene
        if not (src / "scene" / "scene.xml").exists():
            print(f"[p5] appearance {scene}: missing run, skip", flush=True)
            continue
        started = time.monotonic()
        params = fit_run_v2(src, adapted / scene / "cameras.json",
                            adapted / scene, out_root / scene)
        print(f"[p5] appearance_v2 {scene}: {len(params['materials'])} geoms "
              f"iters={len(params['fitting_history'])} "
              f"wall={round(time.monotonic()-started,1)}s", flush=True)


def _c5_summary(run_root: Path) -> dict[str, Any]:
    payload = _read(run_root / "real_photos_summary.json")
    records = payload.get("scenes") or []
    planned = sum(int(r.get("planned_count") or 0) for r in records if not r.get("error"))
    exported = sum(len(r.get("exported_objects") or []) for r in records if not r.get("error"))
    c5 = sum(1 for r in records if r.get("c5_ok"))
    calls = sum(int(r.get("total_calls") or 0) for r in records
                if r.get("total_calls") is not None)
    return {
        "summary_path": str(run_root / "real_photos_summary.json"),
        "scenes": records,
        "scenes_count": len(records),
        "planned_objects": planned,
        "exported_objects": exported,
        "executability_percent": (100.0 * exported / planned) if planned else None,
        "c5_passed": c5,
        "c5_total": len(records),
        "total_calls": calls,
        "c5_flags": [bool(r.get("c5_ok")) for r in records],
        "ppen_percent": [r.get("ppen_percent") for r in records],
        "max_penetration_m": [r.get("max_penetration_m") for r in records],
    }


def _boundary(run_root: Path, out_path: Path, scenes: list[str],
              dataset: str) -> dict[str, Any]:
    import tools.phase7.sim2real_boundary_eval as sbe

    if dataset == "ycbv":
        argv = ["--ycb-run-root", str(run_root),
                "--scenes", "ycbv:" + ",".join(scenes), "--out", str(out_path)]
    else:
        argv = ["--homebrewed", "--hb-run-root", str(run_root),
                "--out", str(out_path)]
    try:
        sbe.main(argv)
    except SystemExit as exc:
        print(f"[p5] boundary eval exited {exc}", flush=True)
    return _read(out_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["run", "appearance", "boundary", "hb", "summary", "all"])
    parser.add_argument("--work-root", default="/mnt/E/pixel2sim/runs_p10/p5_work")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p10/p5")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--run-id", default="ycb_v6")
    parser.add_argument("--hb-run-id", default="hb_v1")
    args = parser.parse_args(argv)
    work_root, out_root = Path(args.work_root), Path(args.out_root)
    ycb_root = work_root / args.run_id
    hb_root = work_root / args.hb_run_id
    adapted_ycb = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")
    adapted_hb = Path("/mnt/E/pixel2sim/datasets/homebrewed_adapted")
    appearance_root = out_root / "appearance_v2"
    appearance_hb_root = out_root / "appearance_v2_hb"
    boundary_path = out_root / "sim2real_boundary_v6.json"
    boundary_hb_path = out_root / "sim2real_boundary_hb.json"

    if args.stage in ("run", "all"):
        _run_phase5(work_root, args.run_id, YCB_SCENES, None, args.workers)
    if args.stage in ("appearance", "all"):
        _appearance(ycb_root, adapted_ycb, YCB_SCENES, appearance_root)
    if args.stage in ("boundary", "all"):
        _boundary(appearance_root, boundary_path, YCB_SCENES, "ycbv")
    if args.stage == "hb":
        _run_phase5(work_root, args.hb_run_id, HB_SCENES, adapted_hb, args.workers)
        _appearance(hb_root, adapted_hb, HB_SCENES, appearance_hb_root)
        _boundary(appearance_hb_root, boundary_hb_path, HB_SCENES, "hb")

    if args.stage in ("summary", "all"):
        ycb = _c5_summary(ycb_root)
        boundary = _read(boundary_path)
        dims = boundary.get("dimensions") or {}
        lighting = dims.get("lighting") or {}
        material = dims.get("material") or {}
        hb = _c5_summary(hb_root) if (hb_root / "real_photos_summary.json").exists() else None
        hb_boundary = _read(boundary_hb_path)
        summary = {
            "stage": "phase10_p5_real_photos_v6",
            "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "run_root": str(ycb_root),
            "appearance_root": str(appearance_root),
            "scenes": ycb["scenes"],
            "scenes_count": ycb["scenes_count"],
            "planned_objects": ycb["planned_objects"],
            "exported_objects": ycb["exported_objects"],
            "executability_percent": ycb["executability_percent"],
            "ycb_c5_passed": ycb["c5_passed"],
            "ycb_c5_total": ycb["c5_total"],
            "total_calls": ycb["total_calls"],
            "boundary": {
                "path": str(boundary_path) if boundary_path.exists() else None,
                "dimensions": dims,
                "lighting_boundary_passed": bool(lighting.get("passed")),
                "lighting_value": lighting.get("value"),
                "lighting_hist_intersection": lighting.get("hist_intersection"),
                "material_delta_e": material.get("value"),
                "material_boundary_passed": bool(material.get("passed")),
                "scale": dims.get("scale"),
                "domain": dims.get("domain"),
            },
            "material_delta_e": material.get("value"),
            "lighting_boundary_passed": bool(lighting.get("passed")),
            "hb_contrast_completed": bool(hb is not None),
            "hb_contrast": {
                "run_root": str(hb_root),
                "c5_passed": hb.get("c5_passed") if hb else None,
                "c5_total": hb.get("c5_total") if hb else None,
                "executability_percent": hb.get("executability_percent") if hb else None,
                "total_calls": hb.get("total_calls") if hb else None,
                "boundary_path": str(boundary_hb_path) if boundary_hb_path.exists() else None,
                "boundary_dimensions": hb_boundary.get("dimensions"),
                "gate": None,
            } if hb is not None else {"completed": False},
        }
        out_path = out_root / "real_photos_summary.json"
        _write(out_path, summary)
        print(json.dumps({k: summary[k] for k in (
            "ycb_c5_passed", "executability_percent", "material_delta_e",
            "lighting_boundary_passed", "hb_contrast_completed", "total_calls")},
            indent=1, default=float))
        print(f"[p5] WROTE {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
