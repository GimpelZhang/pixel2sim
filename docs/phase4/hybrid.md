# Phase 4 P9 · 混合资产加速（D10）

混合模式：计划器实体由宿主按 `configs/quality.yaml` 的 `hybrid` 规则标注
`asset_source=dataset|rebuild`；dataset 实体经 NeoWorld-10K 检索（类目匹配）、
`import-neoworld` 导入、按测量盒统一缩放并摆位，**零 Agent 调用**；
counter/sink/faucet/自由件与无匹配类目一律 rebuild，且计入分母。

| scene | 背景占比 | 调用 基线 | 调用 混合 | 墙钟 s 基线 | 墙钟 s 混合 | DINOv3 基线 | DINOv3 混合 | P-Pen% 混合 | 最大穿透 m | 交互 | 门禁 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| robocasa_layout02_style01 | 0.7000 | 229 | 70 | 2994.1 | 2140.4 | 0.4303 | 0.4710 | 0.0000 | 0.0000 | 是 | 通过 |
| robocasa_layout04_style03 | 0.6000 | 225 | 93 | 3269.9 | 2035.6 | 0.5316 | 0.5357 | 0.0000 | 0.0000 | 是 | 通过 |
| robocasa_layout05_style05 | 0.8000 | 150 | 42 | 2532.0 | 1276.4 | 0.4952 | 0.4706 | 0.0000 | 0.0000 | 是 | 通过 |
| robocasa_layout07_style07 | 0.8000 | 225 | 49 | 2844.1 | 1216.0 | 0.4853 | 0.4042 | 0.0000 | 0.0000 | 是 | 通过 |
| robocasa_layout09_style09 | 0.7000 | 224 | 71 | 3363.3 | 1474.5 | 0.5138 | 0.5593 | 0.0000 | 0.0000 | 是 | 通过 |

模型调用合计：基线 1053 → 混合 325。
软目标：背景物占比 ≥50%、调用数下降 ≥30%（未达如实记录）；
硬门禁：D6 指标不劣于基线，C5 门禁（P-Pen<3%、最大穿透 ≤5 cm、交互）维持。

**口径与修复说明**：
- 复评使用 `scenes_p3/<scene>/plan.json` 作为 plan override（不调用规划模型），
  宿主按 `configs/quality.yaml` 规则标注 `asset_source`。
- 运行中发现的放置问题由确定性脚本 `tools/phase4/repair_hybrid_placements.py` 修复：
  背景 dataset 实体按类目上限裁剪测量盒并改用测量盒 box 碰撞体；
  自由件测量超出 0.35 m 时用颜色种子重测重建（零 Agent 调用）。
- 上述复评的 5 个场景 plan.json 条目 `region` 为空，对象观测为全图而非区域裁剪，
  导致背景测量盒偏小/重复与重建质量下降；layout05/layout07 的场景 DINOv3 相似度
  低于基线，D6 硬门禁在这两场景未满足（其余 3 场景持平或上升）。C5 门禁 5/5 维持。
- layout05 的协调器进程在导出前被中断，其调用数由回执轨迹重建（缺少 integrate/export/
  finish 约 4 次协调器调用，属低估）。
