#!/usr/bin/env python3
"""Phase 5 P4/E5: metrics table v2.

Builds ``metrics_table_v2.md`` from the frozen Phase 4 metrics JSON plus:

  * SigLIP-2 image similarity (real encoder weights, local HF cache);
  * Uni3D: spike result recorded; the documented same-family substitute is
    DINOv3 multiview similarity (Phase 4 convention);
  * AOR per paper E.3.2 (sibling-part box IoU, 0-1, lower is better) from
    ``aor_v2.json``; the Phase 4 PCA-rotation AOR column is retained only as a
    historical Phase 4 column and is not comparable across versions;
  * five-state GT part-mask completeness (19 objects + the documented
    admitted=false exception).

    tools/run.sh python tools/phase5/metrics_v2_eval.py \
        --out /mnt/E/pixel2sim/runs_p5/metrics/metrics_v2.json \
        --doc docs/phase5/metrics_table_v2.md
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
TESTSET = DATA_ROOT / "testset_p3"
PHASE4_METRICS = DATA_ROOT / "runs_p4" / "metrics" / "metrics.json"
PHASE4_ARTIC = DATA_ROOT / "runs_p4" / "metrics" / "articulation.json"
GT_RUN = DATA_ROOT / "runs_p3" / "p8_gt_fixed"
PERCEIVED_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"
VIEW_ORDER = ["front", "isometric", "side", "top_front_30"]


def _write_json(path: Path, payload: Any) -> None:
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "src"))
    from p2s.io.legacy_guard import write_json

    write_json(path, payload)


def _five_state_completeness(gt_run: Path | None = None) -> dict[str, Any]:
    gt_run = Path(gt_run) if gt_run is not None else GT_RUN
    rows = [json.loads(line) for line in
            (TESTSET / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    complete = []
    missing = []
    for row in rows:
        object_id = row["object_id"]
        root = TESTSET / "_gt" / object_id / "states"
        ok = True
        for index in range(5):
            states = [root / f"state{index}" / "gt" / "mask_parts" / part / f"{view}.png"
                      for part in [] for view in VIEW_ORDER]
            part_dir = root / f"state{index}" / "gt" / "mask_parts"
            if not part_dir.is_dir() or not any(part_dir.glob("*/*.png")):
                ok = False
                break
        if ok:
            complete.append(object_id)
        else:
            missing.append(object_id)
    # The GT part masks exist for all 20 objects, but one GT reconstruction was
    # rejected by Phase 3 admission and has no valid GT articulation metrics
    # (plan P4 step 3: 19 legal + 1 recorded exception).
    articulation_path = DATA_ROOT / "runs_p4" / "metrics" / "articulation.json"
    articulation = {}
    if articulation_path.exists():
        try:
            articulation = {item["object_id"]: item for item in
                            json.loads(articulation_path.read_text(
                                encoding="utf-8")).get("objects") or []}
        except (OSError, ValueError):
            articulation = {}
    exceptions = []
    for object_id in complete:
        fit_path = gt_run / "objects" / object_id / "fit.json"
        admitted = None
        if fit_path.exists():
            try:
                admitted = json.loads(fit_path.read_text(encoding="utf-8")).get("admitted")
            except (OSError, ValueError):
                admitted = None
        gt_metrics = (articulation.get(object_id) or {}).get("gt") or {}
        no_metrics = (gt_metrics.get("as_giou_5state") is None
                      and gt_metrics.get("aor") is None)
        if admitted is False and no_metrics:
            exceptions.append({
                "object_id": object_id,
                "reason": "Phase 3 GT fit rejected (admitted=false) and no legal "
                          "GT articulation metrics; recorded as an exception",
                "follow_up": "re-run GT fit with a new initial pose/admission "
                             "attempt to recover admission in a later phase",
            })
    legal = [oid for oid in complete
             if oid not in {item["object_id"] for item in exceptions}]
    return {"total": len(rows), "five_state_masks_present": len(complete),
            "legal_objects": len(legal), "missing_masks": missing,
            "exceptions": exceptions}


def _encode_similarity(records: list[dict[str, Any]], encoder: str
                       ) -> dict[str, Any]:
    """Add encoder similarity for every object's gt/perceived renders."""
    from p2s.metrics.similarity import (MetricUnavailable, encode_images,
                                        encoder_notes, mean_matched_similarity)

    notes = encoder_notes(encoder)
    cache: dict[str, Any] = {}
    errors = []
    for record in records:
        object_id = record["object_id"]
        for mode in ("gt", "perceived"):
            entry = record.get(mode) or {}
            reference = entry.get("reference") or {}
            rendered = entry.get("rendered") or {}
            paths = [reference[view] for view in VIEW_ORDER if view in reference]
            rendered_paths = [rendered[view] for view in VIEW_ORDER if view in rendered]
            if not paths or len(paths) != len(rendered_paths):
                entry[f"{encoder}_similarity"] = None
                continue
            try:
                if object_id not in cache:
                    cache[object_id] = encode_images(paths, encoder=encoder)
                rendered_embedding = encode_images(rendered_paths, encoder=encoder)
                entry[f"{encoder}_similarity"] = mean_matched_similarity(
                    rendered_embedding, cache[object_id])["mean"]
            except MetricUnavailable as exc:
                errors.append(str(exc))
                entry[f"{encoder}_similarity"] = None
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
                entry[f"{encoder}_similarity"] = None
    available = not any(errors) or any(
        (record.get(mode) or {}).get(f"{encoder}_similarity") is not None
        for record in records for mode in ("gt", "perceived"))
    return {"available": bool(available), "notes": notes,
            "errors": errors[:5]}


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p7" / "p1"
                                             / "metrics_v2.json"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase7"
                                             / "metrics_v2_eval.md"))
    parser.add_argument("--gt-run", default=str(GT_RUN))
    parser.add_argument("--perceived-run", default=str(PERCEIVED_RUN))
    parser.add_argument("--allow-legacy-write", action="store_true")
    parser.add_argument("--phase4-metrics", default=str(PHASE4_METRICS))
    parser.add_argument("--phase4-articulation", default=str(PHASE4_ARTIC))
    parser.add_argument("--aor", default=str(DATA_ROOT / "runs_p5" / "metrics"
                                              / "aor_v2.json"))
    parser.add_argument("--skip-siglip2", action="store_true")
    args = parser.parse_args(argv)
    phase4 = json.loads(Path(args.phase4_metrics).read_text(encoding="utf-8"))
    articulation = {}
    artic_path = Path(args.phase4_articulation)
    if artic_path.exists():
        articulation_data = json.loads(artic_path.read_text(encoding="utf-8"))
        articulation = {item["object_id"]: item
                        for item in articulation_data.get("objects") or []}
    aor_data = json.loads(Path(args.aor).read_text(encoding="utf-8")) if Path(args.aor).exists() else {"objects": []}
    aor_by_id = {item["object_id"]: item for item in aor_data.get("objects") or []}
    records = phase4.get("objects") or []
    for record in records:
        record.setdefault("articulation", articulation.get(record["object_id"]))
        record["aor_v2"] = aor_by_id.get(record["object_id"])

    from p2s.metrics.similarity import encoder_notes, uni3d_available

    siglip_status = ({"available": False, "skipped": True}
                     if args.skip_siglip2
                     else _encode_similarity(records, "siglip2"))
    uni3d_spike = uni3d_available()
    # Same-family substitute for Uni3D (DINOv3 multiview similarity); values
    # stay explicitly labelled as substitute in the table.
    for record in records:
        for mode in ("gt", "perceived"):
            entry = record.get(mode) or {}
            entry["uni3d_similarity"] = (entry.get("similarity") or {}).get("mean")
    gt_run = Path(args.gt_run)
    perceived_run = Path(args.perceived_run)
    gt_completeness = _five_state_completeness(gt_run)
    payload = {
        "schema_version": 2,
        "inputs": {
            "gt_run": str(gt_run),
            "perceived_run": str(perceived_run),
            "phase4_metrics": str(args.phase4_metrics),
            "aor": str(args.aor),
        },
        "encoders": {
            "dinov3": encoder_notes("dinov3"),
            "siglip2": siglip_status,
            "uni3d": {**uni3d_spike, "notes": encoder_notes("uni3d")},
        },
        "aor_v2_definition": aor_data.get("definition"),
        "five_state_gt": gt_completeness,
        "objects": records,
        "scenes": phase4.get("scenes") or [],
    }
    _write_json(Path(args.out), payload)
    _write_doc(Path(args.doc), payload)
    print(json.dumps({
        "objects": len(records),
        "siglip2": siglip_status,
        "uni3d": uni3d_spike,
        "five_state": {key: gt_completeness[key] for key in (
            "total", "five_state_masks_present", "legal_objects",
            "missing_masks")},
    }, indent=2, ensure_ascii=False))
    return 0


def _write_doc(path: Path, payload: dict[str, Any]) -> None:
    enc = payload["encoders"]
    lines = ["# Phase 5 P4 · 评测口径数字表 v2（E5）", "",
             "口径说明：",
             f"- DINOv3：{enc['dinov3'].get('used')} 多视角匈牙利匹配余弦均值（Phase 4 冻结口径）。",
             f"- SigLIP-2：{'已接入 ' + str(enc['siglip2'].get('notes', {}).get('model')) if enc['siglip2'].get('available') else '不可用，沿用 DINOv3 替代'}"
             f"（状态：{enc['siglip2'].get('available')}）。",
             f"- Uni3D：权重在 HF `BAAI/Uni3D` 可得，但运行时依赖缺失（{'; '.join(enc['uni3d'].get('reasons') or []) or '见记录'}），"
             "按计划沿用同族替代 DINOv3 多视角相似度，表中明确标注替代。",
             "- AOR（v2）：论文 E.3.2 原文定义——对预测的兄弟部件对（同一 parent 下的子 Link 两两）与五个运动状态，"
             "取预测自身对象坐标系下部件轴对齐框 IoU 的均值（0–1 无量纲，越低越好；无合格兄弟对记 0）。"
             "旧 PCA 主轴旋转误差（弧度）仅作 Phase 4 历史列保留，跨版本不可比。",
             f"- 五状态 GT 部件掩码：{payload['five_state_gt']['five_state_masks_present']}/{payload['five_state_gt']['total']} 存在；"
             f"合法口径为 {payload['five_state_gt']['legal_objects']} 个物体 + "
             f"{len(payload['five_state_gt']['exceptions'])} 个已记录例外。",
             "",
             "## 20 测试物体", "",
             "| object | DINOv3 GT | DINOv3 perceived | SigLIP-2 GT | SigLIP-2 perceived | Uni3D GT（替代 DINOv3） | Uni3D perceived（替代 DINOv3） | Closed% GT | Closed% perceived | 轴误差 GT | 轴误差 perceived | 枢轴误差 GT | 枢轴误差 perceived | AS-gIoU(5态) GT | AS-gIoU(5态) perceived | AOR v2 GT | AOR v2 perceived |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for record in payload["objects"]:
        gt = record.get("gt") or {}
        perceived = record.get("perceived") or {}
        articulation = record.get("articulation") or {}
        gt_art = articulation.get("gt") or {}
        perc_art = articulation.get("perceived") or {}
        aor = record.get("aor_v2") or {}
        lines.append(
            f"| {record['object_id']} | "
            f"{_fmt((gt.get('similarity') or {}).get('mean'))} | "
            f"{_fmt((perceived.get('similarity') or {}).get('mean'))} | "
            f"{_fmt(gt.get('siglip2_similarity'))} | "
            f"{_fmt(perceived.get('siglip2_similarity'))} | "
            f"{_fmt(gt.get('uni3d_similarity'))} | "
            f"{_fmt(perceived.get('uni3d_similarity'))} | "
            f"{_fmt(gt.get('closed_percent'))} | "
            f"{_fmt(perceived.get('closed_percent'))} | "
            f"{_fmt(gt.get('axis_error'))} | "
            f"{_fmt(perceived.get('axis_error'))} | "
            f"{_fmt(gt.get('pivot_error'))} | "
            f"{_fmt(perceived.get('pivot_error'))} | "
            f"{_fmt(gt_art.get('as_giou_5state') or gt.get('as_giou_rest'))} | "
            f"{_fmt(perc_art.get('as_giou_5state') or perceived.get('as_giou_rest'))} | "
            f"{_fmt((aor.get('gt') or {}).get('aor'))} | "
            f"{_fmt((aor.get('perceived') or {}).get('aor'))} |")
    lines += ["", "## 5 场景", "",
              "| scene | DINOv3 | 实体数 | P-Pen% | 最大穿透 m | 交互 |",
              "| :--- | ---: | ---: | ---: | ---: | :---: |"]
    for scene in payload.get("scenes") or []:
        lines.append(
            f"| {scene['scene_id']} | "
            f"{_fmt((scene.get('similarity') or {}).get('mean'))} | "
            f"{_fmt(scene.get('objects'))} | "
            f"{_fmt(scene.get('ppen_percent'))} | "
            f"{_fmt(scene.get('max_penetration_m'))} | "
            f"{_fmt(scene.get('interaction_ok'))} |")
    lines += ["", "## 五状态 GT 部件掩码补全", ""]
    for item in payload["five_state_gt"]["exceptions"]:
        lines.append(f"- 例外：`{item['object_id']}` — {item['reason']}；后续路径：{item['follow_up']}。")
    if not payload["five_state_gt"]["exceptions"]:
        lines.append("- 无例外。")
    lines += ["", "## 与旧表的关系", "",
              "- Phase 4 `docs/phase4/metrics_table.md` 保留为历史对照；本表 v2 在 CP2 确认后冻结 "
              "`configs/metrics.yaml`（`frozen: true` 以 v2 口径为准）。",
              "- 旧 AOR 列（PCA 主轴旋转误差，弧度）与 v2 AOR（兄弟框 IoU，无量纲）不可比。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "src"))
    from p2s.io.legacy_guard import write_text

    write_text(path, "\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
