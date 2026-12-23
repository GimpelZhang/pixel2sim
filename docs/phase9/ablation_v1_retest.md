# Phase 9 P5 · 消融区分度与 v1 故事复测（F5）

- 输入：P3 深化编排臂产物 `runs_p9/p3/<scene>`；`tools/phase9/ablation_v1_retest.py`
  机械重派生四臂（`tools/phase8/run_paper_benchmark.py derive`，零模型调用）并评估。
- 输出：`runs_p9/p3/ablation_summary.json`、各场景 `evaluation/arms_summary.json`。
- 判据：`configs/gate_p9.yaml:F5`；**v1 delta 锁定约定 `delta = full − w/o_both`**
  （论文 v1 Table 5：0.67−45.41 = **−44.74 pp**；Phase 8 旧字段方向相反禁用）。

## 1. 四臂汇总（9 场景等权/失败规则）

| 臂 | Obj@25% | Pair@10cm | OCD cm | P-Pen rest 中位% | Closed 主% | Scene DINOv3 | v1 P-Pen 均值% |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 0.2222 | 0.0101 | 87.84 | 1.818 | 100.0 | 0.5666 | **39.991** |
| w/o fitting | 0.2000 | 0.0101 | 98.31 | 4.545 | 100.0 | 0.5789 | 60.741 |
| w/o repair | 0.2222 | 0.0101 | 90.81 | 1.905 | 100.0 | 0.5681 | 38.025 |
| w/o both | 0.2000 | 0.0101 | 98.31 | 4.545 | 100.0 | 0.5789 | **60.741** |

- 穿透对象计数（9 场景）：full `[2,0,3,4,2,5,1,2,0]`；w/o repair
  `[1,2,3,2,4,5,1,3,3]`（均值 w/o repair − full = +0.556/场景）。
- **v1 delta（锁定）**：full 39.991 − w/o_both 60.741 = **−20.75 pp**（负号；幅度
  ≥20pp 软目标达到）。方向相对 Phase 8 基线（+1.11pp）发生翻转：深轮次 + 每轮 P2
  联合修复后 fitting/repair 对 v1 部件自交产生可测差异；仍与论文 −44.74pp 幅度有差距，
  且 v1 绝对值为旧协议变体，仅 delta 对照、不并排。

## 2. F5 判定（两态，不改门槛）

| 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :--- |
| ① full − w/o fitting Obj@25% | 硬 ≥0.03 | **+0.0222** | **未达（硬）** |
| ② w/o repair 相对 full 差可测 | 硬 Closed 差 ≥2pp 或穿透对象差 ≥1/场景均值 | Closed 差 0.0pp；穿透对象差 **+0.556**/场景 | **未达（硬）** |
| ③ v1 delta 符号为负 | 硬 | **−20.75 pp（负）** | **过（硬）** |
| （软）\|v1 delta\| ≥20pp | 软 | **20.75pp** | **达到（软）** |

**F5 整体（硬）判定：未达**（③ 符号与软幅度达到，① 差 0.008、② 穿透对象差 0.556
未达阈值；w/o repair Closed 仍 100%，导出期水密修复触发仍少，phenomenon 未复现）。
差可测方向提示 fitting 对 v1/OCD 有正效应（full OCD 87.84 vs w/o fitting 98.31；
v1 −20.75pp），但未达纸面门槛，如实记录。
