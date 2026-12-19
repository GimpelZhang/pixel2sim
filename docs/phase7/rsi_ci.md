# Phase 7 P8 · RSI 结构语义深化与多轮 CI（F7）

模板唯一来源：`configs/rsi_auto.yaml` 的 `generation.templates`（既有 9 模板 +
Phase 7 新增 6 种结构语义/结构变体模板，共 15）。证据阈值沿用 ≥3 物体 / ≥3 次；
双端门禁沿用 Phase 5 口径（native 标量 vs torch 张量值、输入不变性、梯度有限差分）；
CI 一条命令：`tools/phase6/rsi_ci.py run --round N` 执行 生成 → 双端门禁 → D1 回归 →
决策记录（gate-and-hold，CP3 前不改 `helpers.py`）。

## 1. 结构语义模板与证据阈值

| 模板 | 概念 | 模式（AST） | 证据（物体/次数） | 达阈值 | 门禁 |
| :--- | :--- | :--- | ---: | :---: | :---: |
| `bevel_margin` | 倒角/倒边余量 `dim - margin` | `Sub(V, K)` | 9 / 16 | 是 | accepted |
| `row_step_half` | 成排/叠放半距 `base + extent / divisor` | `Add(V, Div(V, K))` | 5 / 8 | 是 | accepted |
| `centered_offset` | 居中偏移变体 `dim / divisor + offset` | `Add(Div(V, K), K)` | 4 / 6 | 是 | accepted |
| `double_bevel_inset` | 倒角双壁内缩 `dim - coeff*extent - margin` | `Sub(Sub(V, Mult(K, V)), K)` | 3 / 8 | 是 | accepted |
| `arc_span_step` | 圆弧跨度分段 `(end - start) / segments` | `Div(Sub(V, V), K)` | 0 / 0 | 否 | — |
| `rotational_array_pitch` | 旋转阵列节距 `index * spacing` | `Mult(V, V)` | 1 / 3 | 否 | — |

- 严格去重：6 个新模式与既有 9 模板、14 个 helpers 的 AST 形状/语义均不重复
  （`inset_panel=Sub(V,V)`、`centered_clearance=Sub(Div(V,K),K)`、
  `half_plus_offset=Add(Div(V,K),V)`、`inset_by_coeff=Sub(V,Mult(K,V))` 等均与新
  模式叶节点类型/嵌套结构不同；内径概念已由 `inset_by_coeff`/`inner_from_wall` 覆盖，
  未再列入候选）。
- 如实记录：**圆弧**与**旋转阵列**模板已加入模板库并参与生成扫描，但当前语料中满足
  ≥3 物体/≥3 次的证据不足（0/0 与 1/3），未达证据阈值，不进入门禁与候选；
  Phase 7 入选的结构语义模板为 4 种（倒角×2、成排、居中偏移变体），满足 F7 硬门禁
  「≥3 种通过证据阈值入选」；未把未达阈值模板包装为入选。

## 2. 多轮 CI（`runs_p7/p8/rsi_ci/`）

| 轮次 | 模板库 | 门禁前达阈值候选 | 门禁接受/拒绝 | D1 回归 | 准入决策 |
| :---: | ---: | ---: | :--- | :--- | :--- |
| 1 | 15 | 4（≥3 满足） | 4 / 0 | ok=true（1602.6 s，unit 527 passed/30 skipped） | admitted_pending_cp3 |
| 2 | 15 | 4（≥3 满足） | 4 / 0 | ok=true（1611.5 s，unit 527 passed/30 skipped） | admitted_pending_cp3 |

决策记录：`round1/round_1_decision.json`、`round2/round_2_decision.json`、
`rsi_ci_history.jsonl`；候选证据：`candidates/*.json`；D1 回归：
`round{1,2}/regression/run1/summary.json`。

## 3. CP3 终审记录

- **CP3 用户终审（2026-12-18）：批准全部 4 个候选**（`bevel_margin`、`row_step_half`、
  `centered_offset`、`double_bevel_inset`）合入 `src/p2s/dsl/helpers.py`，
  `HELPER_NAMES` 14→18，单测 `tests/unit/dsl/test_helpers.py` 更新；
  记录 `runs_p7/p8/rsi_ci/cp3_approval.json`。软目标合入 ≥2 个新 helper 达成。

## 4. CP3 后验证

- 4 个 helpers 合入后单测更新（`tests/unit/dsl/test_helpers.py`、
  `tests/unit/metrics/test_rsi_auto.py`）通过；最终 D1 回归
  `regression_p7/final/run1,run2` 均 `ok=true`、`comparison.json ok=true`
  （commit `0fb90f3`，unit 532 passed / 30 skipped / 0 failed，含新 helper/门禁测试）。
