# Phase 6 P5 · RSI 深化与 CI 准入

模板唯一来源：`configs/rsi_auto.yaml` 的 `generation.templates`（9 种模板：
centered_below、midpoint、place_above、scaled_dim、inset_panel、offset_value、
centered_clearance、half_plus_offset、inset_by_coeff；覆盖叠放/内缩/居中/比例/
偏移/内径等几何概念；圆弧/成排/倒角/旋转阵列因纯算术 AST 模式与证据阈值未入选）。
证据阈值：同一模式在 ≥3 个物体程序中出现 ≥3 次；双端门禁：native 标量 vs
torch 张量值、输入不变性、梯度（与有限差分比对）；CI 一条命令：
`tools/phase6/rsi_ci.py run --round N` 执行 生成 → 门禁 → D1 回归 → 决策记录。

## 多轮迭代与门禁结果

### Round 1（2026-12-16T14:43:05+00:00）

- 模板库大小：9；门禁前达阈值候选：5（满足 ≥3）：place_above、scaled_dim、inset_panel、offset_value、centered_clearance
- 门禁接受：['centered_clearance', 'inset_panel', 'offset_value', 'place_above', 'scaled_dim']；拒绝：[]
- D1 回归：status=ran ok=True summary=/mnt/E/pixel2sim/regression_p6/p5_round1/summary.json
- 准入决策：admitted_pending_cp3；applied_to_helpers=False

### Round 2（2026-12-16T15:10:08+00:00）

- 模板库大小：9；门禁前达阈值候选：5（满足 ≥3）：place_above、scaled_dim、inset_panel、offset_value、centered_clearance
- 门禁接受：['centered_clearance', 'inset_panel', 'offset_value', 'place_above', 'scaled_dim']；拒绝：[]
- D1 回归：status=ran ok=True summary=/mnt/E/pixel2sim/regression_p6/p5_round2/summary.json
- 准入决策：admitted_pending_cp3；applied_to_helpers=False

## 候选证据与门禁（最近一轮）

| candidate | objects | occurrences | gate | status |
| :--- | ---: | ---: | :---: | :--- |
| place_above | 9 | 19 | accepted | gate-and-hold (pending CP3) |
| scaled_dim | 8 | 17 | accepted | gate-and-hold (pending CP3) |
| inset_panel | 7 | 13 | accepted | gate-and-hold (pending CP3) |
| offset_value | 6 | 11 | accepted | gate-and-hold (pending CP3) |
| centered_clearance | 9 | 14 | accepted | gate-and-hold (pending CP3) |

## CP3 终审状态

- 用户终审选择：['centered_clearance', 'inset_panel', 'offset_value', 'place_above', 'scaled_dim']
- 说明：CP3 user approved all five gate-and-hold candidates after two full CI rounds
- 已合入 helpers.py：['centered_clearance', 'inset_panel', 'offset_value', 'place_above', 'scaled_dim']

## 说明

- 两轮 CI 均按同一模板配置和证据阈值运行，用于验证一条命令 CI 的可重复性、
  门禁与 D1 回归闭环；每轮门禁前达阈值候选均为 5（≥3）。
- D1 回归使用 `configs/optimizer.det.yaml` 四层（unit/benchmark/scenes/objects）；
  结果与最终回归见验收报告。
