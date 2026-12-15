#!/usr/bin/env python3
"""Phase 4 P2 evaluation: depth alignment and measurement confidence.

For the 30 Phase 2 benchmark objects (GT masks/depth + stored raw MoGe depth):

  * baseline alignment: Phase 2/3 pairwise per-view scale only;
  * Phase 4 alignment: per-view scale + offset, annealed truncation, depth
    discontinuities excluded (paper A.5);
  * carving with the Phase 4 three-way vote and slice survival (paper A.2.1),
    reporting the untrusted fraction and the confidence block written to facts.

    tools/run.sh python tools/phase4/measure_depth_eval.py \
        --out /mnt/E/pixel2sim/regression_p4/p2_measure_depth.json \
        --doc docs/phase4/measure_depth.md
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))


def _load_mask(path: Path) -> np.ndarray:
    if path.suffix == ".npy":
        return np.load(path).astype(bool)
    from PIL import Image
    return np.asarray(Image.open(path).convert("L")) > 127


def _median_depth_error(pred: np.ndarray, gt: np.ndarray,
                        mask: np.ndarray) -> float | None:
    valid = mask & np.isfinite(gt) & (gt > 0) & np.isfinite(pred) & (pred > 0)
    if not valid.any():
        return None
    rel = np.abs(pred[valid] - gt[valid]) / gt[valid]
    return float(np.median(rel))


def evaluate_object(directory: Path) -> dict | None:
    evidence = directory / "evidence"
    gt = directory / "gt"
    cameras_path = directory / "cameras.json"
    if not (evidence / "mask").is_dir() or not (gt / "mask").is_dir():
        return None
    if not cameras_path.exists():
        return None
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    masks = {p.stem: np.load(p).astype(bool)
             for p in sorted((evidence / "mask").glob("*.npy"))}
    raw = {p.stem: np.load(p).astype(np.float32)
           for p in sorted((evidence / "depth_raw").glob("*.npy"))}
    if not masks or not raw:
        return None

    from p2s.eval_benchmark.p2.cameras import root_inverse
    from p2s.measurement.carving import carve_bbox
    from p2s.measurement.facts import make_facts
    from p2s.perception.align import (align_scales, align_scales_offsets,
                                      apply_depth_alignment,
                                      visual_hull_scales)

    bbox_min = bbox_max = None
    articulation_path = directory / "articulation.json"
    if articulation_path.exists():
        articulation = json.loads(articulation_path.read_text(encoding="utf-8"))
        bbox = articulation.get("bbox_object")
        if bbox and bbox.get("min") and bbox.get("max"):
            lo = np.asarray(bbox["min"], dtype=float)
            hi = np.asarray(bbox["max"], dtype=float)
            corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                                for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            m_inv = root_inverse(articulation)
            corners = corners @ m_inv[:3, :3].T + m_inv[:3, 3]
            bbox_min = corners.min(axis=0)
            bbox_max = corners.max(axis=0)

    if bbox_min is not None:
        baseline = visual_hull_scales(raw, cameras["views"], masks,
                                      bbox_min, bbox_max)
    else:
        baseline = align_scales(raw, cameras["views"], masks)
    baseline_depths = apply_depth_alignment(
        raw, {"scales": baseline.get("scales") or {}, "offsets": {}})
    improved = align_scales_offsets(raw, cameras["views"], masks,
                                    bbox_min=bbox_min, bbox_max=bbox_max)
    improved_depths = apply_depth_alignment(raw, improved)

    old_errors, new_errors, pre_scale = [], [], []
    for view in cameras["views"]:
        name = view["name"]
        gt_mask = gt / "mask" / f"{name}.png"
        gt_depth = gt / "depth" / f"{name}.npy"
        if not gt_mask.exists() or not gt_depth.exists():
            continue
        mask = _load_mask(gt_mask)
        depth_gt = np.load(gt_depth).astype(float)
        old = _median_depth_error(baseline_depths[name], depth_gt, mask)
        new = _median_depth_error(improved_depths[name], depth_gt, mask)
        if old is not None:
            old_errors.append(old)
        if new is not None:
            new_errors.append(new)
        raw_valid = mask & np.isfinite(depth_gt) & (depth_gt > 0) & (raw[name] > 0)
        if raw_valid.any():
            ratio = float(np.median(raw[name][raw_valid] / depth_gt[raw_valid]))
            if ratio > 0:
                pre_scale.append(abs(float(np.log(ratio))))

    carved = carve_bbox(masks, improved_depths, cameras)
    untrusted = bool(carved.get("untrusted"))
    loss = float(carved.get("measurement_loss_fraction") or 0.0)
    confidence = {
        "kind": "untrusted" if untrusted else ("high" if loss < 0.15 else "medium"),
        "untrusted": untrusted,
        "loss_fraction": loss,
        "views_contributing": len(carved.get("views_contributing") or []),
        "n_views": int(carved.get("n_views") or 0),
        "method": (carved.get("source") or {}).get("method"),
    }
    facts = make_facts(directory.name, bbox=carved["bbox"],
                       source={"kind": "observed", "method": "phase4_depth_eval"},
                       views=carved.get("views_used") or [],
                       confidence=confidence)
    assert facts["confidence"] is not None and facts["source"]["kind"] == "observed"

    return {
        "object": directory.name,
        "mask_iou_available": True,
        "pre_scale_log_error": float(np.median(pre_scale)) if pre_scale else None,
        "baseline_depth_error": float(np.median(old_errors)) if old_errors else None,
        "improved_depth_error": float(np.median(new_errors)) if new_errors else None,
        "alignment_method": improved.get("method"),
        "alignment_init": improved.get("init"),
        "baseline_method": baseline.get("method"),
        "bbox_from_articulation": bbox_min is not None,
        "scales": improved.get("scales"),
        "offsets": improved.get("offsets"),
        "alignment_views": improved.get("views"),
        "carving": {
            "untrusted": untrusted,
            "loss_fraction": loss,
            "removed_fraction": carved.get("removed_fraction"),
            "views_contributing": len(carved.get("views_contributing") or []),
            "n_views": carved.get("n_views"),
            "bbox_size": carved["bbox"]["size"],
            "fallback_to_raw": carved.get("fallback_to_raw"),
        },
        "facts_confidence": facts["confidence"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(DATA_ROOT / "benchmark_p2"))
    parser.add_argument("--out", default=str(DATA_ROOT / "regression_p4" / "p2_measure_depth.json"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase4" / "measure_depth.md"))
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)
    root = Path(args.root)
    rows = [json.loads(line) for line in
            (root / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if args.limit:
        rows = rows[:args.limit]
    results = []
    for row in rows:
        result = evaluate_object(root / row["object_id"])
        if result is None:
            print(f"[measure_depth] skip {row['object_id']}: missing evidence/gt")
            continue
        results.append(result)
        print(f"[measure_depth] {row['object_id']}: pre={result['pre_scale_log_error']:.3f} "
              f"baseline={result['baseline_depth_error']:.4f} "
              f"improved={result['improved_depth_error']:.4f} "
              f"untrusted={result['carving']['untrusted']}", flush=True)
    old_ok = sum(1 for r in results
                 if r["baseline_depth_error"] is not None
                 and r["baseline_depth_error"] <= 0.10)
    new_ok = sum(1 for r in results
                 if r["improved_depth_error"] is not None
                 and r["improved_depth_error"] <= 0.10)
    old_mean = float(np.mean([r["baseline_depth_error"] for r in results
                              if r["baseline_depth_error"] is not None]))
    new_mean = float(np.mean([r["improved_depth_error"] for r in results
                              if r["improved_depth_error"] is not None]))
    untrusted = sum(1 for r in results if r["carving"]["untrusted"])
    payload = {
        "n": len(results),
        "baseline_depth_ok": old_ok,
        "improved_depth_ok": new_ok,
        "baseline_depth_mean": old_mean,
        "improved_depth_mean": new_mean,
        "untrusted": untrusted,
        "facts_confidence_present": all(
            (r.get("facts_confidence") or {}).get("kind") for r in results),
        "objects": results,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    doc = Path(args.doc)
    doc.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Phase 4 P2 · 测量与深度细化（前后对比）", "",
        f"物体数：{len(results)}",
        f"深度形状误差 ≤10%：基线 **{old_ok}/{len(results)}** → 改后 **{new_ok}/{len(results)}**",
        f"深度误差均值：基线 {old_mean:.4f} → 改后 {new_mean:.4f}",
        f"测量 untrusted：{untrusted}/{len(results)}；facts 来源/置信："
        f"{'全部存在' if payload['facts_confidence_present'] else '存在缺失'}",
        "",
        "| object | 对齐前尺度 log 误差 | 基线深度误差 | 改后深度误差 | untrusted | loss |",
        "| :--- | ---: | ---: | ---: | :---: | ---: |",
    ]
    for r in results:
        pre = ("—" if r["pre_scale_log_error"] is None
               else f"{r['pre_scale_log_error']:.4f}")
        base = ("—" if r["baseline_depth_error"] is None
                else f"{r['baseline_depth_error']:.4f}")
        new = ("—" if r["improved_depth_error"] is None
               else f"{r['improved_depth_error']:.4f}")
        lines.append(f"| {r['object']} | {pre} | {base} | {new} | "
                     f"{'是' if r['carving']['untrusted'] else '否'} | "
                     f"{r['carving']['loss_fraction']:.3f} |")
    lines += ["", "## 口径", "",
              "- 基线：Phase 2/3 的逐视角尺度对齐（`align_scales`，固定 10% 截断）。",
              "- 改后：逐视角尺度+偏移；截断 τ 0.3→0.02 m 退火；断层像素与掩码边界不参与。",
              "- 雕刻：论文 A.2.1 三向投票（赞成/反对/弃权）、≥2 反对且多数移除、",
              "  最佳切片存活 ≥35%、丢失 >40% 标记 untrusted；置信块写入 facts。",
              "- 深度误差：GT 掩码内相对误差的逐视角中位数，再取物体中位数（与 B4 同口径）。"]
    doc.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in payload.items() if k != "objects"},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
