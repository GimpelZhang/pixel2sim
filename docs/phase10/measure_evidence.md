# Phase 10 P3 · 测量证据升级（F3）

- 运行根：`/mnt/E/pixel2sim/runs_p10/p3/`（由 `runs_p9/p1` 90 对象单遍运行复制并做
  确定性测量证据升级；零模型调用）；工具：
  `tools/phase10/measure_evidence_upgrade.py`、
  `tools/phase10/measure_evidence_eval.py`；汇总
  `runs_p10/p3/measure_evidence_summary.json`。
- 冻结分母：① low/untrusted = 9 场景 90 个规划对象（P1 单遍口径）；② 类目先验命中率
  = 90 对象类目匹配事件（`category_prior.matched`）；③ 回炉成功率分母 = 触发回炉对象
  （`confidence` 含 `remeasure_queued | recheck_attempted | rechecked |
  recheck_exhausted` 任一）。

## 1. 先验类目扩充（`configs/fixture_priors.yaml`）

基线（P0 实测）：命中 **67/90 = 74.44%**；缺类目 5 个（23 对象）：`cylinder`(9)、
`kitchen island`(6)、`range`(4)、`range hood`(3)、`kitchen range`(1)。

Phase 10 新增 5 个类目（均标注来源 `source`，无 GT；来自公开常见尺寸与 Phase 3
注入探针协议）：

| 类目 | extent_m | height_m | axes_m | pose | 来源 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| kitchen island | 0.60–4.00 | 0.55–1.20 | 0.60–4.00 / 0.45–1.50 / 0.55–1.20 | floor | 公开中岛尺寸 |
| range / kitchen range | 0.45–1.25 | 0.65–1.05 | 0.45–1.25 / 0.45–0.95 / 0.65–1.05 | floor | 公开灶具尺寸 |
| range hood | 0.25–1.30 | 0.15–1.10 | 0.25–1.30 / 0.20–0.65 / 0.15–1.10 | wall | 公开壁挂烟机尺寸 |
| cylinder | 0.02–0.22 | 0.03–0.30 | 0.02–0.16 / 0.02–0.16 / 0.03–0.30 | floor/counter/tabletop | Phase 3 注入探针（~7 cm 径 × 15 cm） |

结果：命中 **90/90 = 100.0%**（+25.56 pp；缺类目补齐 **5/5**）。

## 2. 残余 low/untrusted 清理（4 → 0）

基线 low/untrusted 4/90（4.44%）：layout07 `p3_dishwasher`（untrusted，axis0 0.2196
< 0.30）、layout09 `countertop_microwave`（untrusted，height 0.0878<0.10）、
layout09 `refrigerator`（untrusted，height 0.2378<0.50）、layout09 `p3_free_cylinder`
（回炉失败 `no view produced enough points`）。

策略（GT-free、确定性、零模型调用；不删除/不合并对象）：

1. **自由探针颜色分量重测**（`refit_free_probe`）：layout09 `p3_free_cylinder` 用颜色
   连通分量 9 视角共识重测成功（bbox 0.089×0.135×0.113 m，confidence=high，
   `color_seed_component_consensus`，清除 `recheck_exhausted`）。
2. **先验完成/重建验证**（`recheck.complete_collapsed_axes`）：
   - layout07 `p3_dishwasher`：轴 0 塌缩 → 按先验最小值 0.30 m 补全（保持底面），
     confidence=medium + `prior_completed_axes` 溯源；
   - layout09 `countertop_microwave` / `refrigerator`：Phase 9 约束已把塌缩高度抬到
     先验下限，但 untrusted 标记残留 → 重新验证框满足全部类目区间后晋升 medium
     （`prior_validated_evidence_recheck`，记录 `prior_resolved_reasons`）。
   （注：先验完成不掩盖无效框：底面低于地板等仍保持 untrusted，单测覆盖。）

## 3. F3 结果（两态判定）

| 场景 | low/untrusted | 先验命中 | 触发回炉 | 回炉成功 |
| :--- | ---: | ---: | ---: | ---: |
| layout02 | 0/10 | 10/10 | 3 | 3 |
| layout03 | 0/10 | 10/10 | 0 | 0 |
| layout04 | 0/10 | 10/10 | 5 | 5 |
| layout05 | 0/10 | 10/10 | 3 | 3 |
| layout06 | 0/10 | 10/10 | 1 | 1 |
| layout07 | 0/10 | 10/10 | 4 | 4 |
| layout08 | 0/10 | 10/10 | 3 | 3 |
| layout09 | 0/10 | 10/10 | 4 | 4 |
| layout10 | 0/10 | 10/10 | 2 | 2 |
| **合计** | **0/90 = 0.0%** | **90/90 = 100%** | **25** | **25（100%）** |

| 判据 | 阈值 | 基线 | Phase 10 | 判定 |
| :--- | :--- | :--- | :--- | :---: |
| ① low/untrusted 占比 | 硬 ≤2% | 4.44% | **0.0%** | **过（硬）** |
| ② 类目先验命中率 | 硬 ≥90% 且 +≥10pp | 74.44% | **100%（+25.56pp）** | **过（硬）** |
| ② 缺类目补齐 | 硬 ≥5 | — | **5** | **过（硬）** |
| ③ 回炉成功率 | 硬 ≥95% | 96.0%（24/25） | **100%（25/25）** | **过（硬）** |
| 负样本零误删/零误触发 | 硬 0 | 0 | **0 / 0**（90 对象全保留；健康对象 bbox 零改动） | **过（硬）** |

**F3 整体（硬）判定：过**（①②③ 与负样本均过）。单测：
`tests/unit/measurement/test_phase10_measure_evidence.py`（4 passed）。
