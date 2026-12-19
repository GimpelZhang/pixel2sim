# Phase 7 P0 · 回归基线 v4 与运行纪律

## 1. 基线（`main` @ `4a55c2e`，两次运行）

运行：`/mnt/E/pixel2sim/regression_p7/baseline/run1` 与 `run2`，由
`tools/run.sh python tests/regression/run_all.py run --out ...` 两条顺序执行
（同一个 watchdog job `p7-p0-baseline`：`--timeout 7200 --stall-timeout 900`）；
默认配置 `configs/optimizer.det.yaml` + `configs/quality.yaml`。

| 层 | run1 | run2 | compare（1e-4 容差） |
| :--- | :--- | :--- | :--- |
| unit | 500 passed / 30 skipped / 0 failed | 500 passed / 30 skipped / 0 failed | 一致 |
| benchmark | 30 build / 30 export / 30 parity | 30 build / 30 export / 30 parity | 一致（逐项相等） |
| scenes | 5 load / 5 interaction | 5 load / 5 interaction | 一致（逐项相等） |
| objects | 20 build / export / validate；physics 10/20 | 同左 | 20/20 参数差与 Framed 差 ≤ 1e-4 |
| ok | True | True | **ok=true** |
| 用时 s | 1679.8 | 1713.2 | — |

`baseline/comparison.json`：**ok=true**（容差 `param_fraction=1e-4`、
`framed_iou=1e-4`）。本次成对回归未复现 tire_inflator 单点差（与 Phase 6 最终
零差结果一致）。Phase 6 `final/run1,run2` 并列保留在
`/mnt/E/pixel2sim/regression_p6/final`。

## 2. GPU 锁纪律

- **所有计时 / 回归 / 复评 / 重渲染 / 深度生成 / 拟合 / 探测任务严格串行**：
  同一时刻只允许一个占用 `tools/run.sh`（`--gpus all`）的任务运行；启动下一个任务前
  先确认上一个 watchdog 任务已终态（`python3 tools/watchdog/watchdog.py status`）。
- 批量 GPU 任务用同一个 watchdog job 内的顺序命令或串行启动，不允许并发
  `tools/run.sh` 容器；D1 回归全局串行，不与任何 GPU 任务并行。
- 轻量 CPU 分析（JSON/几何/文档）可与 GPU 任务并行，但不启动 `tools/run.sh` 容器。
- 每个长命令用 `tools/watchdog/watchdog.py run` 包装（`docs/phase1/watchdog.md`），
  不裸 `&` / `nohup`；会话状态 `working / decision_point / done` 用
  `tools/watchdog/watchdog.py state` 维护，非决策点不得停下。

## 3. Phase 7 新增口径约定

- **双代际口径**：新旧标定代际数字分栏对照；旧表（`docs/phase3..6`、`runs_p3..p6`）
  只读保留不覆盖；新表标注输入版本与 commit。重算工具默认拒绝向旧根写文件
  （`src/p2s/io/legacy_guard.py`）。
- **双深度口径**：真实域深度永远并列 paper-faithful（纯 MoGe 相对深度）与工程锚定
  （传感器深度对齐/桌面平面+先验）两列；传感器深度不混入 paper-faithful 列。
- **真实域双口径**：真实照片结果同时报告「记录口径」与「C4/C5 门槛口径」。
- **唯一 C5 谓词**：全仓库只有 `src/p2s/metrics/c5.py` 一份判定实现
  （`ppen_percent < 3.0 and checked_pairs > 0 and abs(max_penetration_m) <= 0.05
  and interaction.ok`），所有工具/runner 复用。
- **校准自检前置清单**：任何消费 `scenes_p3` 的重算/复评（P1 交付运行构建、四类指标
  重算、P6 边界门禁、P8 CI 等）在先跑
  `tools/verify` 包装入口 `tools/phase7/calibration_preflight.py`（内部调用
  `tools/phase6/verify_render_calibration.py`），失败即中止。
  基线自检：`/mnt/E/pixel2sim/runs_p7/p0/render_calibration.json` —
  scenes 5/5、YCB 5/5、roundtrip ok、总 `ok=true`（可见性 8/8、10/11、14/14、
  16/16、13/13；YCB 投影落入掩码 0.883–0.972）。
- **旧证据只读清单**：`runs_p3`、`runs_p4`、`runs_p5`、`runs_p6`、
  `regression_p4`、`regression_p5`、`regression_p6`、`scenes_p3_broken_baseline`
  以及封存报告 `docs/phase3`–`docs/phase6`。Phase 7 产物根：
  `runs_p7/`、`regression_p7/`；文档 `docs/phase7/`。

## 4. 执行清单

- 开工基线：`regression_p7/baseline/run1,run2`（本文件 §1）。
- 每项任务完成后：先跑 D1 回归，再由独立审查环节检查；审查挂起时请 `p2s_design` 审。
- 阶段末最终回归：`regression_p7/final/run1,run2` 并 `compare --out final/comparison.json`。
- 回归产物保存在 `/mnt/E/pixel2sim/regression_p7/`，不入库。

## 5. 最终回归（Phase 7 收尾，commit `0fb90f3`）

- `regression_p7/final/run1`：`ok=true`，1644.3 s；unit 532 passed / 30 skipped / 0 failed，
  benchmark 30/30 build/export/parity，scenes 5/5 load+interaction，objects 20/20
  build/export/validate（physics 10/20）。
- `regression_p7/final/run2`：`ok=true`，1625.5 s；同层计数一致。
- `regression_p7/final/comparison.json`：**`ok=true`**（1e-4 容差；五层全 true、
  unit notes=[]；参数与 Framed 逐项零差）。
- 诚实记录：首次最终尝试 `run1_attempt1` 因 `tests/unit/scene/test_mesh_sanitize.py`
  的退化网格夹具未触发预期 MuJoCo 错误而 unit failed（returncode=1），已保留该目录；
  修正夹具（4+ 共点视觉网格）并单测通过后重跑 run1/run2/compare，全绿。未改回归
  阈值/比较逻辑。
- 诊断记录：`runs_p7/p7/det_guard/regression_guard_record.json`（16 个 sensitive
  物体逐项零差、`comparison_untouched=true`）。
