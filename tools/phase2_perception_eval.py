#!/usr/bin/env python3
"""P5/B4 evaluation: SAM 3 mask IoU and MoGe depth relative error.

    tools/run.sh python tools/phase2_perception_eval.py
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np


def _load_mask(path: Path) -> np.ndarray:
    if path.suffix == ".npy":
        return np.load(path).astype(bool)
    from PIL import Image
    return np.asarray(Image.open(path).convert("L")) > 127


def evaluate_object(directory: Path, evidence: Path | None = None) -> dict:
    evidence = evidence if evidence is not None else directory / "evidence"
    gt = directory / "gt"
    if not (evidence / "mask").is_dir() or not (gt / "mask").is_dir():
        return {}
    views = sorted(p.stem for p in (gt / "mask").glob("*.png"))
    mask_ious, depth_errors, pre_scale_errors, text_ious = [], [], [], []
    for view in views:
        pred = _load_mask(evidence / "mask" / f"{view}.npy")
        target = _load_mask(gt / "mask" / f"{view}.png")
        union = np.logical_or(pred, target).sum()
        mask_ious.append(1.0 if union == 0 else
                         float(np.logical_and(pred, target).sum()) / float(union))
        text_path = evidence / "mask_text" / f"{view}.npy"
        if text_path.exists():
            text_pred = _load_mask(text_path)
            t_union = np.logical_or(text_pred, target).sum()
            text_ious.append(1.0 if t_union == 0 else
                             float(np.logical_and(text_pred, target).sum()) / float(t_union))
        pred_d = np.load(evidence / "depth" / f"{view}.npy").astype(float)
        gt_d = np.load(gt / "depth" / f"{view}.npy").astype(float)
        valid = target & np.isfinite(gt_d) & (gt_d > 0) & (pred_d > 0)
        if valid.any():
            rel = np.abs(pred_d[valid] - gt_d[valid]) / gt_d[valid]
            depth_errors.append(float(np.median(rel)))
        raw_path = evidence / "depth_raw" / f"{view}.npy"
        if raw_path.exists():
            raw_d = np.load(raw_path).astype(float)
            raw_valid = target & np.isfinite(gt_d) & (gt_d > 0) & (raw_d > 0)
            if raw_valid.any():
                ratio = float(np.median(raw_d[raw_valid] / gt_d[raw_valid]))
                if ratio > 0:
                    pre_scale_errors.append(abs(float(np.log(ratio))))
    return {"object": directory.name,
            "mask_iou": float(np.mean(mask_ious)) if mask_ious else 0.0,
            "depth_median_rel_error": float(np.median(depth_errors))
            if depth_errors else 1.0,
            "pre_scale_log_error": float(np.median(pre_scale_errors))
            if pre_scale_errors else 1.0,
            "text_mask_iou": float(np.mean(text_ious)) if text_ious else None,
            "views": len(views)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--out", default="docs/phase2/perception_eval.md")
    parser.add_argument("--objects", nargs="*", default=None)
    parser.add_argument("--evidence-root", default=None,
                        help="evaluate <root>/<object_id> evidence dirs")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2"
    selection = root / "selection.jsonl"
    rows = [json.loads(line) for line in selection.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if args.objects:
        wanted = set(args.objects)
        rows = [row for row in rows if row["object_id"] in wanted]
    results = []
    for row in rows:
        evidence = (Path(args.evidence_root) / row["object_id"]
                    if args.evidence_root else None)
        result = evaluate_object(root / row["object_id"], evidence)
        if result:
            results.append(result)
            print(json.dumps(result), flush=True)
    mask_ok = sum(1 for r in results if r["mask_iou"] >= 0.90)
    depth_ok = sum(1 for r in results if r["depth_median_rel_error"] <= 0.10)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Phase 2 · 感知前端评估（B4）", "",
             f"物体数：{len(results)}",
             f"SAM 3 掩码 IoU ≥ 0.90：**{mask_ok}/{len(results)}**（门槛 ≥ 27/30）",
             f"MoGe-3 对齐后深度形状误差中位数 ≤ 10%：**{depth_ok}/{len(results)}**（门槛 ≥ 27/30）",
             "",
             "| object | mask IoU | text-only IoU | pre-alignment scale log error | post-alignment depth error |",
             "| :--- | ---: | ---: | ---: | ---: |"]
    for r in results:
        text = ("—" if r.get("text_mask_iou") is None
                else f"{r['text_mask_iou']:.4f}")
        lines.append(f"| {r['object']} | {r['mask_iou']:.4f} | {text} | "
                     f"{r['pre_scale_log_error']:.4f} | "
                     f"{r['depth_median_rel_error']:.4f} |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    payload = json.dumps({"mask_ok": mask_ok, "depth_ok": depth_ok,
                          "objects": results}, indent=2) + "\n"
    (root / "perception_eval.json").write_text(payload, encoding="utf-8")
    runs = Path("runs/phase2/perception_eval.json")
    runs.parent.mkdir(parents=True, exist_ok=True)
    runs.write_text(payload, encoding="utf-8")
    print(f"wrote {out} and {root/'perception_eval.json'}")
    return 0 if mask_ok >= 27 and depth_ok >= 27 else 1


if __name__ == "__main__":
    raise SystemExit(main())
