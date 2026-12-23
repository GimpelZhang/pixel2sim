#!/usr/bin/env python3
"""Phase 8 P4/P7: three-column paper comparison table + v1 P-Pen delta row.

Reads `/mnt/E/pixel2sim/runs_p8/p3/<scene>/evaluation/arms_summary.json`
(plus per-arm metrics JSON for MLLM) and `configs/paper_table4.yaml`, then
aggregates the four arms with the protocol's per-family policies:

* Obj@25% / Pair@10cm: failed/missing scene = 0 (placement failure);
* OCD: failed/missing scene filled with the scene GT diagonal (cm);
* P-Pen (paper E.6 scene-level, pair-count percent): failed scene = 100%;
* Closed / Scene DINOv3 / MLLM: valid/delivered scenes equal weight;
* v1 P-Pen variant: failed scene = 100%, used only for the w/o both -> full
  delta comparison with v1 Table 5 (absolute values not comparable).

    python3 tools/phase8/paper_compare.py \
        --runs-root /mnt/E/pixel2sim/runs_p8/p3 \
        --out-doc docs/phase8/paper_table.md
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
ARMS = ("full", "w_o_fitting", "w_o_repair", "w_o_both")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _gt_scene_diagonal_cm(gt_path: Path) -> float:
    if not gt_path.exists():
        return 1000.0
    import numpy as np

    rows = _read_json(gt_path).get("objects") or []
    lo = np.min([r["bbox_min"] for r in rows], axis=0)
    hi = np.max([r["bbox_max"] for r in rows], axis=0)
    return float(np.linalg.norm(hi - lo) * 100.0)


def collect_scene(scene: str, runs_root: Path,
                  gt_root: Path) -> dict[str, Any]:
    scene_dir = runs_root / scene
    summary_path = scene_dir / "evaluation" / "arms_summary.json"
    diag_cm = _gt_scene_diagonal_cm(gt_root / scene / "gt_objects.json")
    data: dict[str, Any] = {"scene_id": scene, "gt_diagonal_cm": diag_cm,
                            "arms": {}}
    if not summary_path.exists():
        return data
    summary = _read_json(summary_path)
    for arm in ARMS:
        arm_summary = (summary.get("arms") or {}).get(arm) or {}
        metrics_path = arm_summary.get("metrics_path")
        metrics = _read_json(Path(metrics_path)) if metrics_path else {}
        placement = arm_summary.get("placement") or {}
        ppen = metrics.get("ppen_paper") or {}
        v1 = metrics.get("ppen_v1") or {}
        closed = arm_summary.get("closed_primary")
        dino = arm_summary.get("scene_dinov3")
        mllm = metrics.get("mllm") or {}
        if not mllm:
            arm_dir = scene_dir if arm == "full" else scene_dir / "derived" / arm
            judge_path = arm_dir / "evaluation" / "mllm" / "mllm_judge.json"
            if judge_path.exists():
                try:
                    mllm = _read_json(judge_path)
                except ValueError:
                    mllm = {}
        data["arms"][arm] = {
            "ok": bool(metrics) and not arm_summary.get("missing"),
            "obj_at_25": placement.get("obj_at_25"),
            "pair_at_10cm": placement.get("pair_at_10cm"),
            "ocd_cm": placement.get("ocd_cm"),
            "closed_primary": closed,
            "closed_coverage": arm_summary.get("closed_coverage"),
            "scene_dinov3": dino,
            "ppen_paper_percent": arm_summary.get("ppen_paper_percent"),
            "ppen_object_pair_percent": arm_summary.get("ppen_object_pair_percent"),
            "penetrating_objects_any": arm_summary.get("penetrating_objects_any"),
            "ppen_v1_percent": arm_summary.get("ppen_v1_percent"),
            "complete": mllm.get("complete"),
            "layout": mllm.get("layout"),
            "function": mllm.get("function"),
            "interaction_ok": arm_summary.get("interaction_ok"),
        }
    return data


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def aggregate_arm(scenes: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    rows = [(scene, (scene.get("arms") or {}).get(arm) or {}) for scene in scenes]
    out: dict[str, Any] = {"arm": arm, "n_scenes": len(rows)}
    for key, fill in (("obj_at_25", 0.0), ("pair_at_10cm", 0.0)):
        values = []
        for scene, row in rows:
            value = _finite(row.get(key)) if row.get("ok") else None
            values.append(fill if value is None else value)
        out[key] = statistics.mean(values)
    ocd_values = []
    for scene, row in rows:
        value = _finite(row.get("ocd_cm")) if row.get("ok") else None
        ocd_values.append(scene["gt_diagonal_cm"] if value is None else value)
    out["ocd_cm"] = statistics.mean(ocd_values)
    ppen_values = []
    for scene, row in rows:
        value = _finite(row.get("ppen_paper_percent")) if row.get("ok") else None
        ppen_values.append(100.0 if value is None else value)
    out["ppen_median"] = statistics.median(ppen_values)
    out["ppen_mean"] = statistics.mean(ppen_values)
    v1_values = []
    for scene, row in rows:
        value = _finite(row.get("ppen_v1_percent")) if row.get("ok") else None
        v1_values.append(100.0 if value is None else value)
    out["ppen_v1_mean"] = statistics.mean(v1_values)
    out["ppen_v1_median"] = statistics.median(v1_values)
    for key in ("closed_primary", "closed_coverage", "scene_dinov3",
                "complete", "layout", "function"):
        vals = []
        for scene, row in rows:
            value = _finite(row.get(key)) if row.get("ok") else None
            if value is not None:
                vals.append(value)
        out[key] = statistics.mean(vals) if vals else None
        out[f"{key}_n"] = len(vals)
    penetrating_counts = []
    for scene, row in rows:
        objs = row.get("penetrating_objects_any")
        if row.get("ok") and objs is not None:
            penetrating_counts.append(len(objs))
    out["scenes_with_le_1_penetrating_object"] = sum(
        1 for count in penetrating_counts if count <= 1)
    out["penetrating_object_counts"] = penetrating_counts
    out["delivered_scenes"] = sum(1 for _, row in rows if row.get("ok"))
    return out


def format_table(scenes: list[dict[str, Any]], paper: dict[str, Any],
                 out_doc: Path) -> str:
    agg = {arm: aggregate_arm(scenes, arm) for arm in ARMS}
    table = paper["table4_v2"]["rows"]
    lines: list[str] = [
        "# Phase 8 P4/P7：论文三列对照表与 F6/F7 终评",
        "",
        "- 论文值：arXiv:2610.27690 v2 Table 4（RoboCasa365 scenes 02–10）；"
        "引述三数（v1 Table 5）只作 delta 对照，绝对值不并排。",
        "- 我方口径：P1 指标栈（`docs/phase8/metrics_vs_paper.md`）；"
        "Obj/Pair/OCD 为 9 场景（失败场景 Obj=0/Pair=0/OCD=场景 GT 对角线填充）；"
        "P-Pen（论文 E.6 场景级对计数）失败插 100%；Closed/DINOv3/MLLM 有效场景等权。",
        "- 本表仅含 P3 四臂（不含背景层）；P7 final 的 F7 清洁口径为 appearance-only"
        "（无背景层；含回贴背景层的 0.945/4.67 为构造性视觉上限参考，不可并排、"
        "不进硬判据）；终判：F6 未达、F7 未达（见 `acceptance_report.md` §3）。",
        "",
        "## 1. 主实验/四臂对照（v2 Table 4 行映射）",
        "",
        "| 论文行 | 对应关系/标注 | 论文 Obj@25% | 论文 Pair@10cm | 论文 OCD cm | 论文 DINOv3 | 论文 Closed% | 我方臂 | 我方 Obj@25% | 我方 Pair@10cm | 我方 OCD cm | 我方 DINOv3 | 我方 Closed% |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    mapping = [
        ("neoworld3_full", "full", "可比行（协议对齐；残余偏离见 protocol.md）"),
        ("neoworld3_wo_fitting", "w_o_fitting", "可比行（构念对齐：跳 optimizer.fit 保留测量初值）"),
        ("neoworld3_wo_repair", "w_o_repair", "可比行（E.7：仅关导出期水密修复）"),
        ("codex_blendermcp", "w_o_both", "类比行/构念差异（论文外部 Codex+BlenderMCP vs 我方 w/o both；我方仍为分层协调器管线，非 Codex）"),
    ]
    for paper_key, arm, note in mapping:
        row = table[paper_key]
        mine = agg[arm]
        lines.append(
            f"| {paper_key} | {note} | {row['obj_at_25']:.3f} | "
            f"{row['pair_at_10cm']:.3f} | {row['ocd_cm']:.1f} | {row['dinov3']:.3f} | "
            f"{row['closed_percent']:.1f} | {arm} | {mine['obj_at_25']:.3f} | "
            f"{mine['pair_at_10cm']:.3f} | {mine['ocd_cm']:.1f} | "
            f"{_fmt(mine['scene_dinov3'])} | {_fmt(mine['closed_primary'], 1)} |")
    lines.append("")
    lines.append("### 未复现 / 参考行（论文值保留，不与我方数值并排）")
    lines.append("")
    lines.append("| 论文行 | 标注 | 论文 Obj@25% | 论文 Pair@10cm | 论文 OCD cm | 论文 DINOv3 | 论文 Closed% |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: |")
    for paper_key, note in (
            ("neoworld3_single_agent", "未复现行（我方无单场景 agent 臂；w/o both 不等同）"),
            ("codex_neomcp", "未复现行（外部 Codex+NeoMCP 基线未跑）"),
            ("codex", "未复现行（外部 Codex）"),
            ("direct_gpt", "未复现行（外部 Direct GPT）"),
            ("viga", "未复现行（外部 VIGA）")):
        row = table[paper_key]
        lines.append(
            f"| {paper_key} | {note} | {row['obj_at_25']:.3f} | "
            f"{row['pair_at_10cm']:.3f} | {row['ocd_cm']:.1f} | {row['dinov3']:.3f} | "
            f"{row['closed_percent']:.1f} |")
    lines += [
        "",
        "- E.6 对象级穿透（PartNet-Mobility-77）未复现：仅实现测量口径；本表场景级论文 P-Pen 为准。",
        "- MLLM 三分（gpt-6-luna 自评判分偏置披露）：" + _mllm_line(agg),
        "",
        "## 2. v1 Table 5 P-Pen 故事 delta 行（旧协议；绝对值不可比）",
        "",
        "| 来源 | 臂 | P-Pen% | delta | 标注 |",
        "| :--- | :--- | ---: | ---: | :--- |",
        f"| v1 Table 5 | NeoWorld-3 w/ BlenderMCP → full | 45.41 → 0.67 | −44.74 pp | 旧协议（known cameras/旧定义）；归因=整套 NeoMCP+NeoSDK vs BlenderMCP；绝对值不并排 |",
        f"| 我方 v1 口径 | w/o both → full | {agg['w_o_both']['ppen_v1_mean']:.2f} → {agg['full']['ppen_v1_mean']:.2f} | "
        f"{agg['full']['ppen_v1_mean'] - agg['w_o_both']['ppen_v1_mean']:+.2f} pp | v1 口径对象级部件自交（V>1e-12 m³）；delta 方向/幅度对照 |",
        "",
        "## 3. 四臂聚合字段（P3 配对基线；F6/F7 终判见 `final_gate.json` 与验收报告 §3）",
        "",
        "| 指标 | full | w/o fitting | w/o repair | w/o both | 论文参考 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
        f"| Obj@25% | {agg['full']['obj_at_25']:.3f} | {agg['w_o_fitting']['obj_at_25']:.3f} | {agg['w_o_repair']['obj_at_25']:.3f} | {agg['w_o_both']['obj_at_25']:.3f} | 0.685 |",
        f"| Pair@10cm | {agg['full']['pair_at_10cm']:.3f} | {agg['w_o_fitting']['pair_at_10cm']:.3f} | {agg['w_o_repair']['pair_at_10cm']:.3f} | {agg['w_o_both']['pair_at_10cm']:.3f} | 0.284 |",
        f"| OCD cm | {agg['full']['ocd_cm']:.1f} | {agg['w_o_fitting']['ocd_cm']:.1f} | {agg['w_o_repair']['ocd_cm']:.1f} | {agg['w_o_both']['ocd_cm']:.1f} | 15.6 |",
        f"| Scene DINOv3 | {_fmt(agg['full']['scene_dinov3'])} | {_fmt(agg['w_o_fitting']['scene_dinov3'])} | {_fmt(agg['w_o_repair']['scene_dinov3'])} | {_fmt(agg['w_o_both']['scene_dinov3'])} | 0.863 |",
        f"| Closed% (primary) | {_fmt(agg['full']['closed_primary'], 1)} | {_fmt(agg['w_o_fitting']['closed_primary'], 1)} | {_fmt(agg['w_o_repair']['closed_primary'], 1)} | {_fmt(agg['w_o_both']['closed_primary'], 1)} | 100.0 |",
        f"| P-Pen paper% median | {agg['full']['ppen_median']:.2f} | {agg['w_o_fitting']['ppen_median']:.2f} | {agg['w_o_repair']['ppen_median']:.2f} | {agg['w_o_both']['ppen_median']:.2f} | — |",
        f"| P-Pen v1% mean | {agg['full']['ppen_v1_mean']:.2f} | {agg['w_o_fitting']['ppen_v1_mean']:.2f} | {agg['w_o_repair']['ppen_v1_mean']:.2f} | {agg['w_o_both']['ppen_v1_mean']:.2f} | — |",
        f"| scenes ≤1 penetrating object | {agg['full']['scenes_with_le_1_penetrating_object']}/9 | {agg['w_o_fitting']['scenes_with_le_1_penetrating_object']}/9 | {agg['w_o_repair']['scenes_with_le_1_penetrating_object']}/9 | {agg['w_o_both']['scenes_with_le_1_penetrating_object']}/9 | — |",
        f"| delivered/valid scenes | {agg['full']['delivered_scenes']}/9 | {agg['w_o_fitting']['delivered_scenes']}/9 | {agg['w_o_repair']['delivered_scenes']}/9 | {agg['w_o_both']['delivered_scenes']}/9 | — |",
        "",
    ]
    text = "\n".join(lines)
    out_doc.parent.mkdir(parents=True, exist_ok=True)
    out_doc.write_text(text + "\n", encoding="utf-8")
    result = {"scenes": scenes, "aggregates": agg,
              "path": str(out_doc)}
    return result


def _fmt(value: Any, digits: int = 3) -> str:
    number = _finite(value)
    return "—" if number is None else f"{number:.{digits}f}"


def _mllm_line(agg: dict[str, dict[str, Any]]) -> str:
    parts = []
    for arm in ARMS:
        row = agg[arm]
        parts.append(
            f"{arm}: C={_fmt(row.get('complete'), 2)}/L={_fmt(row.get('layout'), 2)}/F={_fmt(row.get('function'), 2)}")
    return "; ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--paper-config", default=str(ROOT / "configs" / "paper_table4.yaml"))
    parser.add_argument("--out-doc", default=str(ROOT / "docs" / "phase8" / "paper_table.md"))
    parser.add_argument("--out-json", default="/mnt/E/pixel2sim/runs_p8/p4/paper_compare.json")
    args = parser.parse_args(argv)
    paper = yaml.safe_load(Path(args.paper_config).read_text(encoding="utf-8")) or {}
    scenes = [collect_scene(scene, Path(args.runs_root), Path(args.gt_root))
              for scene in SCENES]
    result = format_table(scenes, paper, Path(args.out_doc))
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print(f"WROTE {args.out_doc} and {out_json}")
    for arm in ARMS:
        row = result["aggregates"][arm]
        print(arm, {k: row.get(k) for k in (
            "obj_at_25", "pair_at_10cm", "ocd_cm", "scene_dinov3",
            "closed_primary", "ppen_median", "ppen_v1_mean", "delivered_scenes")})
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
