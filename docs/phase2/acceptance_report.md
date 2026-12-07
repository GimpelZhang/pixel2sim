# Phase 2 · 验收报告

| # | 验收项 | 结果 | 证据 |
| :--- | :--- | :--- | :--- |
| B1 | 容器与 Phase 1 回归 | **通过** | `runs/phase2/p0_container.json` |
| B2 | 张量端原语 | **通过** | `tests/unit/twin` |
| B3 | 张量端/Blender 一致性 | **通过** | `runs/phase2/parity.json` |
| B4 | 感知前端 | **未通过** | `runs/phase2/perception_eval.json` |
| B5 | 开发集参数找回 | 待运行 | `runs/phase2/dev_gt/summary.json` |
| B6 | 基准集参数找回 | 待运行 | `runs/phase2/test_gt/summary.json` |
| B7 | 准入规则 | **通过** | `runs/phase2/b7.json` |
| B8 | 可复现性 | 待运行 | `runs/phase2/reproducibility.json` |
| B9 | 感知证据拟合（只记录） | 记录 | `runs/phase2/test_perceived/summary.json` |

## 运行汇总

- dev_gt（B5）: _待运行_
- test_gt（B6）: _待运行_
- test_perceived（B9）: _待运行_

## 未达标程序

- 无

## 偏离与说明

- 详见执行台账 `~/robot/pixel2sim_phase2_Complete.md` §6。
- SAM 3.1 的 `sam3.1_multiplex.pt`（视频 multiplex）未下载；图像掩码使用 `facebook/sam3/sam3.pt`。
- B4 实测：SAM3 掩码 ≥0.90 的物体 17/30；MoGe 深度 ≤10% 的物体 0/30（最好 0.109）。MoGe 在「孤立物体 + 中性灰背景」的合成渲染上系统性偏大。
- P8：自动草稿只满足 P4 的初始 IoU ≥0.50，未达到 P8 的 Framed ≥0.80；30 个基准程序仍需按渲染图手工改进结构（或替换物体）。

