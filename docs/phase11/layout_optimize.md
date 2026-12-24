# Phase 11 P3 · 布局全局优化（Pair 专项，F3）

- 运行根：`/mnt/E/pixel2sim/runs_p11/p3/`（起点 = P1 终值 `runs_p11/p1`）；
  工具：`tools/phase11/run_layout_optimize.py`、`src/p2s/scene/layout_optimize.py`；
  结构面来自 Phase 10 P2 运行期深度结构 manifest（`runs_p10/p2/<scene>/scene/
  structure_manifest.json`）；零模型调用、GT-free 运行期（GT 仅评估侧）。
- 汇总：`runs_p11/p3/layout_optimize_summary.json`、`placement_summary.json`、
  `placement_residual_post.json`、`ablations.json`。

## 1. 实现（邻接图全局松弛）

决策变量为每个对象相对交付中心的平移 `delta_i`；最小化全局二次目标（正则化最小二乘，
一次闭式求解）：

```
E = Σ_i w_m,i ||(d_i + δ_i) − m_i||²                        # 测量项（m_i=测量盒中心，
                                                             w_m,i ∝ 置信视角数）
  + Σ_(i,j 邻接) w_a ||(d_i+δ_i) − (d_j+δ_j) − (m_i − m_j)||²  # 邻接偏移项（邻接图=测量
                                                             证据水平 1.5 m 内对象对；目标=
                                                             测量相对偏移）
  + Σ_i w_f (up·(d_i+δ_i) − floor_target_i)²                 # 支撑项（floor 先验类目）
  + Σ_i w_c (up·(d_i+δ_i) − counter_top_target_i)²           # 支撑项（counter 先验类目）
  + Σ_i w_w (n_wall·(d_i+δ_i) − wall_flush_target_i)²        # 贴墙项（wall 先验类目，
                                                            最近结构墙面）
```

结构面（floor/walls/counters）由运行期深度拟合（Phase 10 P2），缺失结构场景（layout03）
仅剩测量项+邻接项；类目 pose 先验来自 `configs/fixture_priors.yaml`。权重可配置
（`--weights-json`），支持全局平移缩放 `--delta-scale`。

**采纳臂**（保守全局步长，保持防取舍护栏）：`measurement=1.0, adjacency=0.35,
floor=0.2, counter=0.2, wall=0.2, delta_scale=0.2`。

## 2. 消融（独立运行；修正仪器，全 9 场景）

| 臂 | 权重/缩放 | Obj@25% | Pair@10cm | OCD (cm) | 邻接偏移中位 (m) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| P1 基线 | 无优化 | 0.3333 | 0.0475 | 86.34 | 1.371 |
| A 仅测量锚定 | floor/counter/wall=0 | 0.2667 | 0.0475 | 82.31 | 1.180 |
| B 测量+弱结构 (scale=1) | support .2 | 0.2444 | 0.0475 | 81.71 | 1.180 |
| C 测量2/邻接.1/支撑.5 | scale=1 | 0.2444 | 0.0475 | 81.91 | 1.177 |
| D C 缩 0.25 | scale=.25 | 0.3222 | 0.0475 | 81.83 | 1.220 |
| E C 缩 0.5 | scale=.5 | 0.3000 | 0.0475 | 82.02 | 1.167 |
| **F 终值（采纳）** | 测量1/邻接.35/支撑.2, scale=.2 | **0.3333** | **0.0475** | **81.82** | **1.229** |

观察：
- 完整松弛（A–C）把 Obj 降到 0.244–0.267（装配对 35/57 为宜方向，测量锚定抵消了
  fit 的有利装配方向，见 Phase 10 三段归因），不符合 F3 防取舍护栏；OCD/邻接偏移
  改善（OCD −4.6 cm、邻接中位 −0.19 m）。
- 缩步长 0.2（F）保持 Obj 与 P1 终值持平（0.3333），OCD 86.34→81.82 cm（−4.5 cm），
  邻接偏移中位 1.371→1.229 m（−0.14 m）——通过防取舍护栏。
- Pair@10cm 始终 0.0475：已匹配邻接对相对偏移误差平均仍 >1 m（测量残差主导），
  0.2 m 级全局松弛无法把对偏移推进到 ≤10 cm；仅 free-probe 对通过。

## 3. F3 两态判定（不改门槛）

| 判据 | 阈值 | P1 基线 | Phase 11 P3 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① Pair@10cm | 硬 ≥0.12 | 0.0475 | **0.0475** | **未达** |
| ② 邻接对偏移误差中位 | 硬 ≤0.08 m | 1.371 m | **1.229 m** | **未达** |
| ③ 防取舍护栏（Obj/OCD 不劣于 F1 终值） | 硬 | — | Obj 0.3333=基线；OCD 81.82<86.34 | **过** |
| ④ 独立复评归因 | 硬 | — | 消融 A–F 独立运行入档 | **过** |

**F3 整体（硬）判定：未达**（① ② 硬指标未达；③④ 过）。未改阈值；未用重规划/
评估侧调参；未达如实。
