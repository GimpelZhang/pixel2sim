# Phase 7 P1 · fixture 保真重试（F1 软目标）

## 1. 改动（`src/p2s/measurement/scene_fixtures.py`）

沿用 Phase 6 P1 fixed 流程（自由物锚点逐视角公制深度标定 → 竖直面 runs →
支撑谷底切分 → wall 过滤 → 按 base/island/upper 分类择优 → `fixture_priors.yaml`
补全）并实现交接 §2.1 的两项改进：

1. **run 合并**：`_extract_runs` 不再按连通域切碎平面，而是把同一
   (axis, sign, band) 平面合并成一个完整墙段 run（t 方向 1%–99% 分位），
   剖面 bin 细化为 0.03 m；
2. **支撑谷底宽度分辨率提升**：`_split_runs` 在平滑剖面（核 `[1,2,3,2,1]/9`）上
   于低支撑空隙（`< max(2, 0.18·median)`）与显著局部谷底
   （`≤ 0.35·min(左右峰)`）处切分，并丢弃切分 bin 保留 1 bin 间隙；
   相邻类目平铺宽度先验由固定 0.85 m 调整为 1.0 m（`TILE_WIDTH_M`）。

## 2. 结果（CP2 口径，IoU≥0.3 贪心一对一）

| 运行 | 输入 | 匹配/预测 | 覆盖率（硬 ≥30%） | 尺寸误差中位（硬 ≤0.25） | 证据 |
| :--- | :--- | ---: | ---: | ---: | :--- |
| Phase 6 P1 fixed | 新 | 13/40 | 32.5% | 0.2269 | `runs_p6/p1/eval_fixed.json` |
| **Phase 7 重试** | 新（`scenes_p3`） | **15/40** | **37.5%** | **0.0840** | `runs_p7/p1/recalib/fixture_fidelity.json` |

逐场景（Phase 7）：

| scene | matched/pred | coverage | 匹配对尺寸误差中位 |
| :--- | ---: | ---: | ---: |
| robocasa_layout02_style01 | 3/8 | 0.375 | 0.257 |
| robocasa_layout04_style03 | 3/8 | 0.375 | 0.009 |
| robocasa_layout05_style05 | 3/8 | 0.375 | 0.059 |
| robocasa_layout07_style07 | 3/8 | 0.375 | 0.066 |
| robocasa_layout09_style09 | 3/8 | 0.375 | 0.174 |

## 3. 判定（如实记录）

- 覆盖率 **37.5% ≥30%（硬通过）**；尺寸误差中位 **0.0840 ≤0.25（硬通过）**。
- 软目标覆盖率 **≥60%（24/40）未达**：当前 15/40；剩余缺口主要来自上层柜
  （layout05 4 个 prior_fallback 未测）、多墙面上柜/下柜归属择优（按分数全局挑选
  会跨墙错配）与深度偏置导致的位置偏移（IoU 0.15–0.29 的近命中）。按计划如实
  记录，不重设门槛；后续由 P5 真实域治理与 P9 报告承接。
- 输入消费面清单：`docs/phase7/input_consumption.md`（50 个计划物体全部「免模型」，
  「需模型重跑」清单 0 个，模型调用预估 0）。
