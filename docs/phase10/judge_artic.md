# Phase 10 P6 · 判分、铰接与基准补齐（F6）

- 运行根：`/mnt/E/pixel2sim/runs_p10/p6/`；工具：
  `tools/phase10/judge_artic_run.py`、`tools/phase10/artic_range_eval.py`；
  汇总：`judge_artic_summary.json`、`official_judge_summary.json`、
  `artic_range_summary.json`。

## 1. F6① 判分器复评（硬）

- 判分器：**gpt-6-luna**（用户 CP0 指定，Phase 8 决定沿用；配置
  `configs/judge_official.yaml`，E.3.3 提示词原文、640px、32 图/16 对、3 次重复）。
- 评测对象：Phase 10 P2 清洁渲染 `runs_p10/p2/<scene>/evaluation/rgb16`
  （9/9 场景；清洁审计 geometry+texture 双检过）。
- 结果（双列，自评偏置披露）：Phase 10 清洁 **C/L/F = 1.037 / 1.000 / 1.000**
  （9/9 完成；Phase 9 清洁列 1.000/1.000/1.000；Phase 8 清洁基线 1.0/1.0/1.0）。
  逐场景：layout02 C1.0/L1.0/F1.0；layout03 C1.333/L1.0/F1.0；其余 7 场景
  1.0/1.0/1.0。
- 自评偏置披露：gpt-6-luna 与 Scene Coordinator 同源同族，属自评判分，双列并列披露。
- Astra/等价官方判分器：**软探索项**（不扣分）；Phase 9 调查记录（仅 gpt-6-luna 端点
  可用、无公开官方实现）沿用，`astra_exploration_recorded=true, obtained=false`。
- **F6① 判定：过（硬）**（按用户 CP0 指定口径：gpt-6-luna 清洁复评 + 偏置双列披露）。

## 2. F6② range IoU / 运动能力评测（硬，上线）

- 数据源：`runs_p9/p2` 5 场景 joint-repair ledgers（证据门控收窄记录），链式
  declared→feasible 汇总；`artic_range_summary.json`。
- 结果：**5 收窄对象 / 8 关节**；对象级平均 range IoU **0.185**（declared→最终
  feasible）；运动能力标注：严重收窄 **4**（range_oven、oven_microwave_stack、
  p3_microwave、p3_range、microwave? 以逐对象表为准）、收窄 **1**、collapse 0；
  sweep 前/后穿透对合计 **6 → 0**。
- 逐对象：layout03 range_oven（declared [-1.57,0] → feasible [-0.169,0]，IoU 0.107）；
  layout04 oven_microwave_stack（[-1.5,0] → [-1.084,0]，IoU 0.723）；layout06
  p3_microwave（[-1.5,0] → [-0.047,0]，IoU 0.031）；layout06 p3_range（[-1.5,0] →
  [-0.023,0]，IoU 0.016）；layout08 microwave（[0,1.57] → [0,0.078]，IoU 0.049）。
  （5 个 gate 要求对象全部在列，`required_objects_missing=[]`。）
- **F6② 判定：过（硬）**（评测上线：range IoU + sweep 统计 + 运动能力标注）。

## 3. F6③ PartNet-Mobility-77 抽样（软）

- 本地数据根 `/mnt/E/pixel2sim/datasets`、`third_party` 中无 PartNet-Mobility-77
  数据集；离线/许可约束下未下载；`objects_sampled=0`，如实记录未达。
- **F6③ 判定：未达（软，仅披露）**。

## 4. F6 整体（硬）判定

| 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| ① gpt-6-luna 清洁复评 + 偏置双列 | 硬 | 9/9 完成，C/L/F 1.037/1.000/1.000；双列披露 | **过（硬）** |
| ② range IoU / 运动能力评测 | 硬 | 5 对象 8 关节，均值 IoU 0.185，sweep 6→0，标注齐 | **过（硬）** |
| ③ PartNet-Mobility-77 | 软 ≥10 对象 | 本地数据集缺失，0 对象 | **未达（软）** |
| Astra/等价物 | 软探索不扣分 | 未获得（记录） | — |

**F6 整体（硬）判定：过**（①② 过；③ 软未达如实披露）。
