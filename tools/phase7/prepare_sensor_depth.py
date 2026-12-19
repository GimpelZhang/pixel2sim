#!/usr/bin/env python3
"""Phase 7 P2: extract the metric sensor-depth channel for real-photo inputs.

Writes ``<adapted_scene>/sensor_depth/<view>.npy`` + ``sensor_depth_meta.json``
for YCB-Video and HomebrewedDB adapted scenes.  The MoGe ``depth/`` column is
left untouched.  Consistency checks (resolution / alignment / valid pixel
rate) are recorded in the meta and the summary report.

    tools/run.sh python tools/phase7/prepare_sensor_depth.py \
        --out /mnt/E/pixel2sim/runs_p7/p2/sensor_depth_prepare.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
YCB_SCENES = ["000050", "000055", "000049", "000057", "000051"]
HB_SCENES = ["000001", "000003", "000004", "000007", "000008"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=str(DATA_ROOT))
    parser.add_argument("--scenes", default=None,
                        help="comma-separated override for both datasets")
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p2"
                                    / "sensor_depth_prepare.json"))
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import write_json
    from p2s.perception.sensor_depth import (write_homebrewed_sensor_depth,
                                             write_ycb_sensor_depth)

    data = Path(args.data_root)
    ycb_scenes = ([s.strip() for s in args.scenes.split(",")]
                  if args.scenes else YCB_SCENES)
    hb_scenes = ([s.strip() for s in args.scenes.split(",")]
                 if args.scenes else HB_SCENES)
    results = {"ycbv": [], "homebrewed": []}
    for scene in ycb_scenes:
        adapted = data / "datasets" / "ycbv_adapted" / scene
        if not (adapted / "cameras.json").exists():
            results["ycbv"].append({"scene_id": scene, "error": "missing adapted cameras"})
            continue
        meta = write_ycb_sensor_depth(
            scene, data / "datasets" / "ycbv" / "extracted" / "test", adapted)
        results["ycbv"].append(meta)
        print(f"[sensor_depth] ycb {scene}: views={len(meta.get('views') or [])} "
              f"ok={meta['consistency']['ok']}", flush=True)
    for scene in hb_scenes:
        adapted = data / "datasets" / "homebrewed_adapted" / scene
        if not (adapted / "cameras.json").exists():
            results["homebrewed"].append({"scene_id": scene,
                                          "error": "missing adapted cameras"})
            continue
        meta = write_homebrewed_sensor_depth(
            scene, data / "datasets" / "homebrewed", adapted)
        results["homebrewed"].append(meta)
        print(f"[sensor_depth] hb {scene}: views={len(meta.get('views') or [])} "
              f"ok={meta['consistency']['ok']}", flush=True)
    ok = all(item.get("consistency", {}).get("ok")
             for group in results.values() for item in group
             if "error" not in item)
    payload = {"schema_version": 1, "data_root": str(data),
               "results": results, "ok": bool(ok)}
    write_json(Path(args.out), payload)
    print(json.dumps({"ok": ok, "out": args.out}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
