# Phase 6 P0 · 回归基线 v3 与运行纪律

## 1. 基线（`main` @ `f13438b`，两次运行）

运行：`/mnt/E/pixel2sim/regression_p6/baseline/run1` 与 `run2`，由
`tools/run.sh python tests/regression/run_all.py run --out ...` 两条顺序执行；
默认配置 `configs/optimizer.det.yaml` + `configs/quality.yaml`。

| 层 | run1 | run2 | compare（1e-4 容差） |
| :--- | :--- | :--- | :--- |
| unit | 454 passed / 30 skipped / 0 failed | 454 passed / 30 skipped / 0 failed | 一致 |
| benchmark | 30 build / 30 export / parity | 30 build / 30 export / parity | 一致（逐项相等） |
| scenes | 5 load / 5 interaction | 5 load / 5 interaction | 一致（逐项相等） |
| objects | 20 build / export / validate；physics 10/20 | 同左 | 20/20 参数差与 Framed 差 ≤ 1e-4 |
| ok | True | True | **ok=true** |
| 用时 s | 1626.1 | 1604.6 | — |

`baseline/comparison.json`：**ok=true**（容差 `param_fraction=1e-4`、
`framed_iou=1e-4`）。Phase 5 `final/run1,run2` 与本次基线并列，结果一致。

## 2. GPU 顺序纪律（Phase 5 运维教训）

Phase 5 的回归与真实照片并行曾导致 GPU OOM，因此本阶段规定：

- **所有计时 / 回归 / 复评 / 重渲染 / 深度生成任务严格串行**：同一时刻只允许
  一个 GPU 容器或模型任务运行；启动下一个任务前确认上一个 watchdog 任务已终态
  （`python3 tools/watchdog/watchdog.py status`）。
- 任务编排层保证顺序：批量任务用同一 watchdog job 内的 `&&` 串行脚本，或先
  等前一 job 完成通知再启动下一个；不允许并发 `tools/run.sh` 容器。
- 轻量 CPU 分析（JSON/几何检查）可与 GPU 任务并行，但不占用 `tools/run.sh`
  的 GPU 容器。
- 每个长命令用 `tools/watchdog/watchdog.py run` 包装（见
  `docs/phase1/watchdog.md`），不裸 `&`/`nohup`。

## 3. 真实域双口径约定

真实照片（YCB-Video / HomebrewedDB）的结果**永远同时报告两列判定**：

1. **记录口径**：实际运行产物与执行限制（崩溃恢复、墙钟截断等）如实记录；
2. **C4/C5 门槛口径**：可执行率 ≥85%（C4）、场景门禁 ≥3/5（P-Pen<3%、
   checked>0、最大穿透 ≤5 cm、交互通过；C5）。

两列不一致时不得互相替代：门槛口径用于 F2 判定，记录口径用于解释执行限制。
报告表中同时列出原始数字与两个判定。

## 4. 执行清单

- 开工基线：`regression_p6/baseline/run1,run2`（本文件 §1）。
- 每项任务完成后：先跑 D1 回归，再由独立审查环节检查；审查挂起时请 `p2s_design` 审。
- 阶段末最终回归：`regression_p6/final/run1,run2` 并 `compare --out final/comparison.json`。
- 回归产物不全量入库：保存在 `/mnt/E/pixel2sim/regression_p6/`。
