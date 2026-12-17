#!/usr/bin/env python3
"""Phase 6 P2: real-domain object measurement evaluation (YCB-Video).

For the five YCB-Video scenes, compare the Phase 5 real-run measured boxes
(``before``) with the Phase 6 desktop measurement path (SAM-HQ + colour seed
+ fixture priors, ``after``) against GT world AABBs derived from the BOP
depth/masks and adapted calibrated cameras.

    tools/run.sh python tools/phase6/real_measure_eval.py \
        --out /mnt/E/pixel2sim/runs_p6/p2/real_measure \
        --doc docs/phase6/real_measure.md
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
ADAPTED = DATA_ROOT / "datasets" / "ycbv_adapted"
TEST_ROOT = DATA_ROOT / "datasets" / "ycbv" / "extracted" / "test"
PHASE5_RUN = DATA_ROOT / "runs_p5" / "real_photos" / "real_20261216"
SCENES = ["000050", "000055", "000049", "000057", "000051"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def gt_boxes(scene: str) -> dict[str, dict[str, Any]]:
    """GT world AABBs from BOP depth + visible masks + calibrated cameras."""
    from PIL import Image

    truth = json.loads((ADAPTED / f"{scene}_gt" / "truth.json").read_text(encoding="utf-8"))
    cameras = {v["name"]: v for v in
               json.loads((ADAPTED / scene / "cameras.json").read_text(encoding="utf-8"))["views"]}
    source_cam = json.loads((TEST_ROOT / scene / "scene_camera.json").read_text(encoding="utf-8"))
    source_gt = json.loads((TEST_ROOT / scene / "scene_gt.json").read_text(encoding="utf-8"))
    points: dict[str, list[np.ndarray]] = {}
    for truth_view in truth.get("views") or []:
        frame = str(truth_view.get("frame"))
        view = cameras.get(truth_view.get("view"))
        if view is None or frame not in source_cam:
            continue
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        rotation, translation = t[:3, :3], t[:3, 3]
        cam_entry = source_cam[frame]
        k = np.asarray(cam_entry["cam_K"], dtype=float).reshape(3, 3)
        depth_scale = float(cam_entry.get("depth_scale", 1.0)) * 0.001
        depth_path = TEST_ROOT / scene / "depth" / f"{int(frame):06d}.png"
        if not depth_path.exists():
            continue
        depth = np.asarray(Image.open(depth_path)).astype(float) * depth_scale
        items = source_gt.get(frame) or []
        id_to_index = {int(item["obj_id"]): index
                       for index, item in enumerate(items)}
        for obj in truth_view.get("objects") or []:
            index = id_to_index.get(int(obj["obj_id"]))
            if index is None:
                continue
            mask_path = (TEST_ROOT / scene / "mask_visib"
                         / f"{int(frame):06d}_{index:06d}.png")
            if not mask_path.exists():
                continue
            mask = np.asarray(Image.open(mask_path).convert("L")) > 127
            ys, xs = np.nonzero(mask)
            if len(xs) < 20:
                continue
            z = depth[ys, xs]
            keep = (z > 0.05) & (np.abs(z - np.median(z)) < 0.30)
            ys, xs, z = ys[keep], xs[keep], z[keep]
            if len(z) < 20:
                continue
            x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
            y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
            cam_points = np.stack([x, y, z], axis=1)
            world = (cam_points - translation) @ rotation
            points.setdefault(str(obj["name"]), []).append(world)
    out: dict[str, dict[str, Any]] = {}
    for name, chunks in points.items():
        cloud = np.concatenate(chunks, axis=0)
        lo = np.percentile(cloud, 2, axis=0)
        hi = np.percentile(cloud, 98, axis=0)
        out[name] = {"min": lo.tolist(), "max": hi.tolist(),
                     "size": (hi - lo).tolist(),
                     "center": ((lo + hi) / 2.0).tolist()}
    return out


def _read_box(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    bbox = payload.get("bbox") or {}
    if not (bbox.get("min") and bbox.get("max")):
        size = bbox.get("size")
        center = bbox.get("center")
        if size and center:
            bbox = {"min": [center[i] - size[i] / 2 for i in range(3)],
                    "max": [center[i] + size[i] / 2 for i in range(3)]}
        else:
            return None
    lo = np.asarray(bbox["min"], dtype=float)
    hi = np.asarray(bbox["max"], dtype=float)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "size": (hi - lo).tolist(), "center": ((lo + hi) / 2.0).tolist(),
            "method": (payload.get("source") or {}).get("method"),
            "untrusted": bool((payload.get("confidence") or {}).get("untrusted"))}


def _match_and_errors(predicted: dict[str, dict[str, Any]],
                      gts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    pairs = []
    for pred_id, box in predicted.items():
        for gt_name, gt in gts.items():
            dist = float(np.linalg.norm(np.asarray(box["center"])
                                        - np.asarray(gt["center"])))
            pairs.append((dist, pred_id, gt_name))
    pairs.sort()
    used_p, used_g = set(), set()
    rows = []
    for dist, pred_id, gt_name in pairs:
        if pred_id in used_p or gt_name in used_g:
            continue
        used_p.add(pred_id)
        used_g.add(gt_name)
        box = predicted[pred_id]
        gt = gts[gt_name]
        size = np.asarray(box["size"], dtype=float)
        gsize = np.asarray(gt["size"], dtype=float)
        size_err = float(np.max(np.abs(size - gsize) / np.maximum(gsize, 1e-6)))
        rows.append({"pred_id": pred_id, "gt_name": gt_name,
                     "position_error_m": dist, "size_error": size_err})
    return {
        "matched": len(rows),
        "predicted": len(predicted),
        "gt_objects": len(gts),
        "median_position_error_m": median([r["position_error_m"] for r in rows])
        if rows else None,
        "median_size_error": median([r["size_error"] for r in rows])
        if rows else None,
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p6" / "p2" / "real_measure"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase6" / "real_measure.md"))
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--skip-after", action="store_true")
    args = parser.parse_args(argv)
    from p2s.measurement.desktop_measure import measure_desktop_object

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    results = []
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        run_dir = PHASE5_RUN / scene
        if not run_dir.is_dir():
            results.append({"scene_id": scene, "error": "missing Phase 5 real run"})
            continue
        gts = gt_boxes(scene)
        before: dict[str, dict[str, Any]] = {}
        after: dict[str, dict[str, Any]] = {}
        after_errors = []
        for object_dir in sorted((run_dir / "objects").iterdir()):
            if not object_dir.is_dir():
                continue
            box = _read_box(object_dir / "facts.json")
            if box is not None:
                before[object_dir.name] = box
            if args.skip_after:
                continue
            target = out_root / scene / "objects" / object_dir.name
            if target.exists():
                shutil.rmtree(target)
            target.mkdir(parents=True, exist_ok=True)
            for name in ("cameras.json", "object.json"):
                source = object_dir / name
                if source.exists():
                    shutil.copy2(source, target / name)
            for sub in ("observations", "evidence/depth", "evidence/mask"):
                source = object_dir / sub
                if source.is_dir():
                    shutil.copytree(source, target / sub, dirs_exist_ok=True)
            try:
                measured = measure_desktop_object(
                    target, out_dir=out_root / scene / "samhq")
                after[object_dir.name] = _read_box(target / "facts.json")
            except Exception as exc:
                after_errors.append({"object": object_dir.name,
                                     "error": f"{type(exc).__name__}: {exc}"})
        before_eval = _match_and_errors(before, gts)
        after_eval = _match_and_errors(after, gts) if not args.skip_after else None
        results.append({
            "scene_id": scene, "gt_boxes": gts,
            "before": before_eval, "after": after_eval,
            "after_errors": after_errors})
        print(f"[real_measure] {scene}: before pos="
              f"{before_eval['median_position_error_m']} size="
              f"{before_eval['median_size_error']} | after="
              f"{(after_eval or {}).get('median_position_error_m')}/"
              f"{(after_eval or {}).get('median_size_error')}", flush=True)
    payload = {"schema_version": 1, "scenes": results}
    _write_json(out_root / "real_measure.json", payload)
    # compact doc table
    lines = ["# Phase 6 P2 · 真实域物体测量评估（YCB-Video）", "",
             "度量口径：BOP 帧内可见掩码 + 深度反投影到 adapted 世界系得到 GT 物体",
             "AABB；预测测量盒与 GT 实例按中心距离贪心一对一匹配，位置误差为欧氏中心距，",
             "尺寸误差为三边最大相对误差；4 个场景各 4 个对象，单场景样本较小仅作机制对照。", "",
             "| scene | 未匹配前位置/尺寸中位 | after 位置/尺寸中位 | before 匹配数 | after 匹配数 |",
             "| :--- | :---: | :---: | ---: | ---: |"]
    for row in results:
        if row.get("error"):
            lines.append(f"| {row['scene_id']} | — | — | — | — |")
            continue
        b = row["before"]
        a = row.get("after") or {}
        lines.append(
            f"| {row['scene_id']} | {b.get('median_position_error_m')} / "
            f"{b.get('median_size_error')} | "
            f"{a.get('median_position_error_m')} / {a.get('median_size_error')} | "
            f"{b.get('matched')}/{b.get('predicted')} | "
            f"{a.get('matched')}/{a.get('predicted')} |")
    lines += ["", "说明：Phase 6 desktop 路径 = SAM-HQ（整裁剪框提示）+ 颜色种子细化",
              "+ fixture_priors 先验约束；未达项如实记录，阈值不改。"]
    doc = Path(args.doc)
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
