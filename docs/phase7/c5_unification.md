# Phase 7 P1 · C5 判定统一与 Phase 6 影响面复盘

## 1. 缺陷（Phase 6 审查发现）

P-Pen 的**唯一**计算点是 `src/p2s/scene/scan.py::scene_scan`（穿透距离为负值，距离
`< −penetration_tol_m` 记为穿透）。但 Phase 6 之前各处的场景门禁 C5 谓词各写一份，
方向不一致：

| 位置 | 旧写法 | 问题 |
| :--- | :--- | :--- |
| `src/p2s/agents/real_runner.py` | `float(max_pen) <= 0.05` | 负穿透**恒真**，5 cm 深度门禁实际不拦截 |
| `tools/phase5/run_real_photos.py` | `float(max_pen) <= 0.05` | 同上 |
| `tools/phase3_c5_evidence.py` | `abs(...) <= 0.05` | 方向正确但为独立实现 |
| `tools/phase4/repair_hybrid_placements.py` | `max_pen >= -0.05` | 方向正确但为独立实现 |
| `tools/phase4/hybrid_eval.py` | `max_pen >= -0.05` | 方向正确但为独立实现 |

## 2. 统一实现

唯一实现：`src/p2s/metrics/c5.py`（`c5_passed` / `c5_from_scan` / `c5_details`），
谓词逐字为：

```
ppen_percent < 3.0 and checked_pairs > 0
and abs(max_penetration_m) <= 0.05 and interaction.ok
```

所有工具/runner 改为复用该模块：`real_runner.py`、`run_real_photos.py`、
`phase3_c5_verify.py`、`phase3_c5_evidence.py`、`repair_hybrid_placements.py`、
`hybrid_eval.py`、`penetration_repair.py`、`recalib_recompute.py`。
单测 `tests/unit/metrics/test_c5.py` 覆盖：正常通过、P-Pen 超标、深穿透
`max_penetration_m = −0.061`（必须失败）、`checked=0` 空门禁（必须失败）、
interaction 失败与缺失值。

## 3. Phase 6 v2 判定影响面复盘

- YCB v2（5 组）：P-Pen 分别为 10.714%、52.381%、100%、22.222%、6.667%，
  全部 ≥3%，旧/新谓词均因 P-Pen 未达而判失败（C5 0/5 结论不变）。
- HomebrewedDB v2（5 组）：P-Pen 33.333%、10%、27.273%、60%、40%，同样 P-Pen
  未达；C5 0/5 结论不变。
- Phase 5 YCB 首轮：仅 000050 P-Pen 0%、checked=3、交互通过、max_penetration=0.0，
  旧/新谓词均通过；其余 4 组 P-Pen ≥17.9% 均失败。C5 1/5 结论不变。
- 但**方向缺陷真实存在**：上述 000049 的 `max_penetration_m = −0.061`（深穿透
  6.1 cm）在旧 `<= 0.05` 写法下不会被深度检查拦截；若未来出现 P-Pen <3% 但
  单点深穿透的情形，旧实现会误判通过。统一实现后 `abs(...) <= 0.05` 正确拒绝，
  修订后 `real_runner` / `run_real_photos` 的 `c5_ok` 字段依据统一谓词计算
  （已有 v2 运行产出的 `c5_ok` 数值因 P-Pen 已失败而保持 false，不受影响）。

## 4. 旧证据只读与重算输出

重算工具已参数化并默认拒绝向旧证据根（`runs_p3`…`runs_p6`、`regression_p4…p6`、
`scenes_p3_broken_baseline`）写入（`src/p2s/io/legacy_guard.py`，单测
`tests/unit/io/test_legacy_guard.py`）；重算产物一律写入 `runs_p7/`。
