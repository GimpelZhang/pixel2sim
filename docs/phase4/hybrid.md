# Phase 4 P9 · 混合资产加速（D10）

混合模式：计划器实体由宿主按 `configs/quality.yaml` 的 `hybrid` 规则标注
`asset_source=dataset|rebuild`；dataset 实体经 NeoWorld-10K 检索（类目匹配）、
`import-neoworld` 导入、按测量盒统一缩放并摆位，**零 Agent 调用**；
counter/sink/faucet/自由件与无匹配类目一律 rebuild，且计入分母。

| scene | 背景占比 | 调用 基线 | 调用 混合 | 墙钟 s 基线 | 墙钟 s 混合 | DINOv3 基线 | DINOv3 混合 | P-Pen% 混合 | checked/total 对 | 最大穿透 m | 交互 | C5 门禁 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| robocasa_layout02_style01 | 0.7000 | 229 | 70 | 2994.1 | 2140.4 | 0.4303 | 0.4678 | 0.0000 | 21/66 | 0.0000 | 是 | 通过 |
| robocasa_layout04_style03 | 0.6000 | 225 | 93 | 3269.9 | 2035.6 | 0.5316 | 0.5381 | 0.0000 | 13/28 | 0.0000 | 是 | 通过 |
| robocasa_layout05_style05 | 0.5000 | 150 | 115 | 2532.0 | 1841.0 | 0.4952 | 0.5058 | 0.0000 | 17/45 | 0.0000 | 是 | 通过 |
| robocasa_layout07_style07 | 0.5000 | 225 | 115 | 2844.1 | 2665.9 | 0.4853 | 0.5422 | 0.0000 | 19/55 | 0.0000 | 是 | 通过 |
| robocasa_layout09_style09 | 0.7000 | 224 | 71 | 3363.3 | 1474.5 | 0.5138 | 0.5597 | 0.0000 | 15/36 | 0.0000 | 是 | 通过 |

模型调用合计：基线 1053 → 混合 464。
**硬门禁总判定：通过**（C5：P-Pen<3% 且 checked>0 且最大穿透 ≤5 cm 且交互通过；D6：场景 DINOv3 不劣于基线）。
软目标：背景物占比 ≥50%、调用数下降 ≥30%（未达如实记录）；
硬门禁：D6 指标不劣于基线，C5 门禁（P-Pen<3%、最大穿透 ≤5 cm、交互）维持。

**口径与修复说明**：
- 最终合集 `hybrid_final`：layout02/04/09 来自 `hybrid_20261215_1050`
  （plan override 为 `scenes_p3/<scene>/plan.json`）；layout05/07 来自
  `hybrid_20261215_region`（plan override 为 Phase 3 交付 plan，带 region）。
  初轮 05/07 因 `scenes_p3` plan.json 的 region 为空、观测未裁剪导致背景测量盒
  失真与场景 DINOv3 下降；按用户决定用带 region 的交付 plan 补跑后两场景 DINOv3
  均不再低于基线。
- 确定性修复脚本 `tools/phase4/repair_hybrid_placements.py`：背景 dataset 实体按
  类目上限裁剪测量盒并用测量盒 box 碰撞体；自由件测量超出 0.35 m 时用颜色种子
  重测重建（零 Agent 调用）；placement 修复后 C5 门禁 5/5 维持。
- 总账：背景物占比 50–70%（≥50% 软目标达成）；模型调用 1053→464（−55.9%，≥30%
  软目标达成）；DINOv3 场景相似度 5/5 持平或上升；P-Pen 0%、最大穿透 0 m、交互 5/5。

**复核修订（2026-12-15）**：
- 复核发现初版汇报读取了协调器旧的 `summary.json`：layout02 曾记录修复前的 11.3 cm 穿透，
  layout07 曾因自由件测量失败被排除导致 `checked_pairs=0`（36 对全豁免）。
- 根因与修复：① 背景 dataset 测量盒上限过宽（柜体 1.5 m 高、门板 0.75 m 厚），已在
  `cap_measured_box` 收紧为柜体/抽屉 ≤0.9 m 高、门板 ≤0.10 m 厚，并用测量盒 box 碰撞体；
  ② region 裁剪后的视图可能不含自由件，已在 `_prepare_object` 对自由件保留全分辨率视图，
  并在 `repair_hybrid_placements.py` 用全分辨率场景输入 + 颜色种子重测缺失/超 0.35 m 的自由件。
- 修复后逐场景原始数字见上表：5 场景 `checked_pairs` 分别 21/13/17/19/15（>0）、
  P-Pen 0%、`max_penetration_m` 0 m、交互通过；协调器 `summary.json` 已同步为修复后的
  `scene_report`（保留 `scene_report_before_repair` 字段备查），场景 `scene_report.json`
  与复核读数一致。
