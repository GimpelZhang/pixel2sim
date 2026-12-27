# Phase 19 P3（条件）· 残余补全（F3）

- 日期：2026-12-27；执行：`p2s_worker19`；设计：`p2s_design`。
- 开关：`P2S_RESIDUAL_COMPLETION`（默认关）；实现：`src/p2s/measurement/residual_completion.py`。

## 1. 条件与定义

- **触发**：**P1/P2 采纳后** 且 评测侧 `residual_center_bucket ≥8`。P0 clean_chain 干净
  链接过滤后残余 center 桶 = **20**（阈值 8，已武装），见 `runs_p19/p0/clean_chain.json`。
- **对象**：P0 冻结零可见点对象清单（非空掩码视图=0）：3 个
  （layout06 `p3_sink`、layout09 `countertop_microwave`、layout10 `refrigerator`）。
- **先验来源**：`fixture_priors`（GT-free）；`prior_box_from_fixture_priors` 使用类别
  `axes_m` / `height_m` / `extent_m` 中值生成先验盒（无观测面补全）。
- **防灌水四断言（沿 P18 数值）**：重投影 IoU ≥0.90；表面积增幅 ≤1.5×；隐藏内壳/
  重复面/自交 =0；补全面积 ≤35%/对象。
- **两态**：off=P1+P2-on（P2 arm）；on=full stack（P3 arm）；增量归因 + 护栏。
- 条件未触发时如实记 `triggered=false`（F3 未达，不伪造）。

## 2. 结果

（P3 条件判定与结果填入。）
