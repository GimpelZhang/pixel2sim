# 更正：Phase 8/9 eval assignment 仪器偏差（E.3.3 语义兼容分配）与基线双列

- 日期：2026-12-24
- 触发：Phase 10 P0 三段残差分解时复查 GT 命中（`runs_p9/p3` 仅 44/90）与
  `docs/phase8/metrics_vs_paper.md`（E.3.3：预测部件按邻近性分配到语义兼容 GT 物体）
  的规格对照。
- 性质：**仪器修正协议**（Phase 10 plan v2 §4.2）：修仪器=回到已冻结规格，不是改
  阈值；Phase 8/9 已封存判定**不追溯改判**；历史数字保留为「当时仪器记录」双列披露。
- 涉及文件：`tools/phase8/gap_closure_eval.py::assign_predictions_to_gt`
  （新增 `SEMANTIC_COMPATIBILITY`、`_category_compatible`、`_box_iou`、`version`
  参数：`semantic_v2` 主仪器 / `v1_legacy` 历史复现）、
  `tools/phase10/recompute_baseline.py`、`docs/phase10/placement_residual.md`、
  `configs/gate_p10.yaml`。

## 1. 缺陷（Phase 8 起存在的 eval 仪器偏差）

1. `assign_predictions_to_gt` 仅检查 `free` 标志，**不做语义类目兼容检查**
   （`src/p2s/metrics/placement.py::assign_components_to_gt` 的 `compatible`
   参数从未接线），与 `docs/phase8/metrics_vs_paper.md` 的 E.3.3 规格不符。
2. `_box_distance(center, gt_box)` 对落入 GT 包围框内的中心返回 0；多个重叠 GT 框
   （如 layout08 `stack_2` 覆盖整个 base cabinet run）平票时按 GT 列表顺序取第一个
   → **大 GT 框吞并**多个预测（layout08 `stack_2` 吞 6 个预测）。
3. 平票无 IoU/稳定打破。

后果：98 个预测中大量跨类目错配；GT 命中仅 44/90（48.9%），并影响合并后的 GT
中心与 Obj@25%/Pair@10cm/OCD（旧口径 Obj 0.2222、Pair 0.0101、OCD 87.84 cm）。

## 2. 修复（`semantic_v2`）

1. **语义兼容表** `SEMANTIC_COMPATIBILITY`：GT 类目 → 兼容预测类目集合（如
   `kitchen cabinet` 兼容 cabinet/kitchen cabinets/wall cabinets/kitchen island/
   range/range hood/microwave/oven stack/sink/stovetop/cooktop/countertop 等；
   `refrigerator` 仅 refrigerator；`dishwasher` 仅 dishwasher；`oven` 兼容
   oven/range/cooktop 等；free 件按 small box/small cylinder 与 box/cylinder 匹配）。
   无兼容 GT 时预测 unassigned（不硬塞）。
2. **平票打破**：候选排序键 `(box_distance, -box_iou, gt_row_index)`（框距离 →
   IoU → 稳定顺序）；IoU 用预测框与 GT 框的三维交并比，修复大框吞并。
3. 单测：`tests/unit/metrics/test_phase10_p0.py`（语义兼容限制、无兼容 unassigned、
   IoU 平票打破大框吞并、free 形状兼容）。

## 3. 双列基线（`runs_p9/p3` full 臂，冻结产物，旧/新仪器重算）

| 指标 | 旧仪器（v1_legacy + Umeyama，当时记录） | 新仪器（semantic_v2 + Umeyama，P0 主） | 变化 |
| :--- | ---: | ---: | :--- |
| Obj@25% | 0.22222 | **0.23333** | +0.0111 |
| Pair@10cm | 0.010101 | 0.010101 | 0 |
| OCD (cm) | 87.84 | **98.40** | +10.56 |
| GT 命中 | 44/90（48.9%） | **52/90（57.8%）** | +8 |

- F1–F3 绝对门槛不变（Obj≥0.35、Pair≥0.08、OCD≤55 cm 等）；基线冻结值按协议更新
  为新仪器列（`configs/gate_p10.yaml`），随 CP1 呈报。
- 旧仪器列保留为「当时仪器记录」；Phase 8/9 的 F1–F7 判定不追溯改判。
- 对齐仪器双列（Umeyama vs 平面锚定）见 `docs/phase10/placement_residual.md` §5：
  P0 冻结 Umeyama 为主仪器（平面锚定相机 RMS 0.130 vs 0.056 m、OCD 101.59 vs
  98.40 cm），平面锚定保留对照列与 P1 运行期 GT-free 摆位组织。
