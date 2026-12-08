# Phase 2 · 验收报告

| # | 验收项 | 结果 | 证据 |
| :--- | :--- | :--- | :--- |
| B1 | 容器与 Phase 1 回归 | **通过** | `runs/phase2/p0_container.json` |
| B2 | 张量端原语 | **通过** | `tests/unit/twin` |
| B3 | 张量端/Blender 一致性 | **通过** | `runs/phase2/parity.json` |
| B4 | 感知前端 | **未通过** | `runs/phase2/perception_eval.json` |
| B5 | 开发集参数找回 | **未通过** | `runs/phase2/dev_gt/summary.json` |
| B6 | 基准集参数找回 | 待运行 | `runs/phase2/test_gt/summary.json` |
| B7 | 准入规则 | **通过** | `runs/phase2/b7.json` |
| B8 | 可复现性 | 待运行 | `runs/phase2/reproducibility.json` |
| B9 | 感知证据拟合（只记录） | 记录 | `runs/phase2/test_perceived/summary.json` |

## 运行汇总

- dev_gt（B5）: 17/20 程序达标；Framed IoU 达标 20；参数找回达标 17；用时中位数 23.5195 s，最大 28.016 s
- test_gt（B6）: _待运行_
- test_perceived（B9）: _待运行_
- calibration: 4 个物体达到 P8 阈值；frozen=None

## 未达标程序

- dev_gt/bowl_revolve: IoU_all=True, param_recovered=3, max_duration=22.398 s
- dev_gt/laptop: IoU_all=True, param_recovered=3, max_duration=23.197 s
- dev_gt/piston: IoU_all=True, param_recovered=3, max_duration=26.155 s

## 偏离与说明

- 详见执行台账 `~/robot/pixel2sim_phase2_Complete.md` §6。
- SAM 3.1 的 `sam3.1_multiplex.pt`（视频 multiplex）未下载；图像掩码使用 `facebook/sam3/sam3.pt`。
- B4：SAM3 掩码 IoU ≥0.90 与 MoGe 深度（视觉外壳尺度对齐后）≤10% 的物体数见 `runs/phase2/perception_eval.json`。
- P8：见 `docs/phase2/calibration.md`。

