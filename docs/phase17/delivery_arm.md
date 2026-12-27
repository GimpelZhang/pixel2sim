# Phase 17 P4 · 交付臂组合、真实域与 D1

- 依据：`~/robot/pixel2sim_phase17_plan.md` §8 P4 / §6 合并序 P1→P2a→P2b→P3b；
  `configs/gate_p17.yaml::F4`；CP2 送审（`p2s_design`）。
- 机制采纳判定（五项护栏 vs off 臂实测双基线；全部保留独立两态表）：

| 机制 | 两态结果 Δ（Obj / Pair / OCD / 覆盖 / DINO） | 护栏 | 结论 |
| :--- | :--- | :--- | :--- |
| P1 身份绑定（v2 bug-fix retest；v1 归档） | −0.0111 / −0.0101 / +13.81cm / +1.023pp / +0.00012 | 失败 [Obj,Pair,OCD] | 已实现未采纳（机制类死亡，封存不再测） |
| P2a 局部位姿精修 | −0.0111 / −0.0038 / +0.383cm / −0.250pp / +0.00731 | 失败 [Obj,Pair,覆盖,OCD] | 已实现未采纳 |
| P2b 重对应 | −0.0444 / −0.0101 / +6.317cm / +0.647pp / +0.00070 | 失败 [Obj,Pair,OCD] | 已实现未采纳 |
| P3b Blender 原生物化+几何丰富度 | 0.0 / 0.0 / +0.593cm / −0.689pp / −0.00038 | 失败 [覆盖,OCD,DINO] + anti-inflation 12/15 回滚 | 已实现未采纳 |

- **采纳集合 = ∅**；无「零增量中性不采纳」条目（所有机制均护栏失败）。
- **交付臂 = 离线修复基臂 `runs_p17/p0/off_arm_repaired`**
  （`runs_p17/p4/delivery_arm_manifest.json`；manifest `runs_p17/p0/off_arm_manifest.json`
  逐文件 sha256、零 symlink）。交付臂全列 = P16 冻结值：Obj 0.3444 / Pair 0.0576 /
  OCD 79.2925 cm / 份额 0.8193 / 覆盖 47.9124% / DINO 0.6613692；五项护栏相对两态
  基线 equal → pass（基臂自身）；档线未达（Obj <0.42；DINO ≥0.65 单项过）。
- **真实域不回归**：交付臂未变更（四机制默认关，未改真实域默认管线）→ 沿用 v11
  终值（C5 4/5、lighting 5/5、ΔE 37.6273 ≤37.63），不重跑；记录
  `runs_p17/p5/real_domain_non_regression.json`（经 CP2 确认）。
- **最终 D1**：见 `docs/phase17/p0_d1.md` §最终 D1 / `runs_p17/final_gate.json`；
  compare ok 为 F4 硬门。
- 负结果索引：`runs_p17/p5/negative_results_index.json`（含 P16 继承索引链接、P15
  勘误链接、P16 P2 源头污染不确定性已知限制、P1 机制类死亡、P2a/P2b/P3b 护栏拒绝）。
- 偏差/补正链：`runs_p17/p5/execution_deviations.json`（P0 off 臂事故恢复、P0 冻结
  amendments #1/#2、P1 arm-builder bug 修复 v2、P3b 防灌水 detector 修复、P3b 回退）。
