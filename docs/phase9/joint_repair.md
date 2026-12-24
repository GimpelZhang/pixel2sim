# Phase 9 P2 · 摆位/穿透联合收敛（F3）

- 运行根：`/mnt/E/pixel2sim/runs_p9/p2/`（源 `runs_p9/p1`；watchdog `p9-p2-eval4`，
  wall 330.5 s）。修复器 `src/p2s/scene/joint_repair.py`；评估 `tools/phase9/joint_repair_eval.py`。
- Pilot：`runs_p9/p2/intra_object_pilot.json`（`tools/phase9/intra_object_pilot.py`，
  P1 后、CP1 前完成并随 CP1 呈报）；评估：`runs_p9/p2/joint_repair_summary.json`。
- 判据：`configs/gate_p9.yaml:F3`。

## 1. CP1 确认（2026-12-24，p2s_design）

P1 解读确认（F1 硬判未达如实）；P2 范围确认：跨对象信任区间平移 + 测量一致性目标，
超信任区间转 P1 回炉（不强移）；joint-origin 小偏移 ≤0.08 m 确认；**joint-range 收窄
仅在有证据时允许**（观测运动范围或「声明行程内几何不可行」证明），无证据禁止
「收窄到不碰撞为止」，按论文 A.2.5 标 range=prior 如实计 sweep 失败；unrepairable
列表随 F3③ 呈报、不重设门槛（layout03 `side_wall_base_cabinets` 保持非零可接受）。

## 2. GT-free 机制

- **运行期目标**（`joint_objective`）：穿透项 + 测量一致性项（相对初始世界 AABB 中心的
  按轴累计位移 / 信任区间二次罚）；修复只用无 GT 信号。
- **跨对象修复**：对 E.6 rest 穿透对，沿 AABB 最小重叠轴移动任一对象，单步受
  `trust_allowance(初始世界坐标, half_size)` 与累计预算约束；取目标最小候选（优先完全
  消解）。候选不可行（超信任区间）→ 强制 P1 回炉 `remeasure_object_dir(force=True)`
  并按对象去重，不强行平移。
- **intra-object 修复**：
  1. parent-child rest AABB 重叠 → joint-origin 小偏移（≤0.08 m，改 `program.py`
     并重建）；
  2. sweep 自交 → **证据门控 joint-range 收窄**：`validate_range_evidence` 仅接受
     `observed_motion` 或 `geometric_collision_sweep`（manifold3d E.6 sweep 证明：
     declared/fesible 区间、collision_intervals、samples_per_joint≥33、
     infeasible_fraction>0、source），无证据/低样本/区间不符一律拒绝（单测
     `test_range_narrowing_requires_cp1_evidence`）；每次收窄记录 declared→feasible
     证据。
  3. 声明 limits=(0,0) 的固定关节被 MuJoCo 当作 unlimited（sentinel）：按声明零行程
     编码修复（limits=(0, 1e-4)），证据记录。
- **防 trust-drop / 负样本**：全部对象保留（9/9 场景对象集前后逐 id 相等，
  `objects_preserved_all_scenes=true`）；负样本误修 **0**（只移动在修复前穿透对中的
  对象）。

## 3. Pilot（P1 后、CP1 前，全状态并集）

- 4/9 场景原本零 intra 对象（layout02/05/07/09）。
- 5 场景存在 intra 自交：joint_sweep_collision 5（03 `range_oven`；04
  `oven_microwave_stack`；06 `p3_microwave`+`p3_range`；08 `microwave`；
  10 `island_counter`）；program_layout_unrepairable 3（03 `side_wall_base_cabinets`
  rest body-drawer ×3，抽屉与中隔板/侧板实质重叠 0.52–0.62 m）；declared_fit_overlap 2
  （08 microwave chassis-door / door-knob，contact_exempt/exclude）。
- 不可修列表：`side_wall_base_cabinets`（body-drawer1/2/3 rest 重叠，超 joint-origin
  偏移界）。

## 4. 修复执行与范围收窄证据统计

- 全部对象保留；跨对象 moves/场景 6–61，unresolved 2–114（信任区间内无法完全消解，
  如实记录；对象未被删除）。
- Sweep 修复 6 对象（证据门控，`sweep_repairs` 见各场景 `joint_repair_ledger.json`）：

| 场景 | 对象 | 关节 | 原始区间 | 修复后区间 | 不可行证明（采样碰撞区间 / 不可行占比） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 03 | range_oven | oven_door_hinge | [-1.57, 0] | [-0.16865, 0] | 两步证据：[-1.57,-0.5642]（64.6%）→重构后 [-0.5397,-0.1771]（67.7%） |
| 04 | oven_microwave_stack | oven_door_hinge | [-1.5, 0] | [-1.08435, 0] | [-1.4531,-1.125]（23.1%）→ [-1.1016,-1.1016]（1.5%） |
| 06 | p3_microwave | door_swing | [-1.5, 0] | [-0.046875, 0] | [-1.5,-0.0703]（95.4%） |
| 06 | p3_range | oven_door | [-1.5, 0] | [-0.0234375, 0] | [-1.5,-0.0469]（96.9%） |
| 08 | microwave | door_hinge | [0, 1.57] | [0, 0.07781] | [0.7359,1.57]（53.8%）→重构后 [0.0889,0.7114]（87.7%） |
| 10 | island_counter | top_fixed | (0, 0) 声明固定 | (0, 1e-4) 编码修复 | 导出 range="0 0" 被 MuJoCo 当 unlimited（±0.5 m slide）；程序声明固定 |

- 未收窄（无证据/不可修）：`side_wall_base_cabinets` 3 个 rest 对（collides_at_rest，
  不可修）；其余对象无 sweep 碰撞不需收窄。无证据收窄路径由单测拒绝
  （missing_evidence/insufficient_sweep_samples/...）。
- **语义披露**：上表 5 个对象铰接活动范围显著收窄（range IoU 语义变化，已逐项记录
  before/after limits 与几何碰撞证明）；`island_counter` 固定关节编码修正为声明零
  行程；这些收窄由 E.6 几何 sweep 不可行证明支撑（CP1 条件），不只是「收缩到无碰撞」。

## 5. F3 结果（9 场景，全状态并集，两态）

| 场景 | union 穿透对象 before→after | intra 对象 before→after | rest P-Pen% before→after | union P-Pen% before→after | OCD cm before→after |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 02 | 10→6 | 0→0 | 20.00→15.56 | 20.00→15.56 | 43.28→42.59 |
| 03 | 4→3 | 2→1（side_wall 留） | 7.35→6.62 | 8.82→7.35 | 85.89→88.76 |
| 04 | 6→3 | 1→0 | 4.55→3.03 | 6.06→3.03 | 98.87→96.24 |
| 05 | 6→5 | 0→0 | 11.11→8.89 | 11.11→8.89 | 13.29→14.04 |
| 06 | 5→3 | 2→0 | 7.58→4.55 | 12.12→4.55 | 65.14→66.86 |
| 07 | 3→2 | 0→0 | 3.03→1.52 | 3.03→1.52 | 92.17→98.44 |
| 08 | 5→4 | 1→0 | 3.03→3.03 | 6.06→3.03 | 134.24→133.61 |
| 09 | 6→5 | 0→0 | 16.67→8.33 | 16.67→8.33 | 185.40→186.65 |
| 10 | 5→3 | 1→0 | 5.45→3.64 | 9.09→7.27 | 42.83→39.00 |

| F3 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :--- |
| ① union 穿透对象 ≤1 的场景 | ≥8/9 | **0/9**（after 2–6 对象） | **未达（硬）** |
| ② 同 run 修复后 OCD 不上升 | 硬 | 均值 **84.57→85.13 cm（+0.56）**（逐场景互有升降） | **未达（硬）** |
| ③ zero intra-object 自交场景 | ≥8/9 | **8/9**（仅 layout03 side_wall_base_cabinets 留 1 对象） | **过（硬）** |
| ④ P-Pen rest 中位 / union 对计数 | ≤10% / ≤3.81% | **4.55%** / **4.55%** | rest **过**；union **未达** |
| 负样本误修 / 对象保留 | 0 / 保留 | 0 / 9/9 保留 | **过** |

**F3 整体（硬）判定：未达**（③与 rest 地板/负样本/防 trust-drop 通过；①②与 union
地板未达）。原因如实：严格累计信任区间预算下跨对象残余穿透无法在不超观测位置信任的
前提下全部消解（超界转回炉后仍不可解）；OCD 均值微升 +0.56 cm；收窄证据与语义变化
见 §4。unrepairable 列表（layout03 `side_wall_base_cabinets`）随 CP1 呈报，不重设门槛。

## 6. 审查意见落实（p2s_design P2 审查 2026-12-24：机制层通过，终评留 P8）

- **F3④ 地板比较脚注（终评必带）**：本阶段 P-Pen union 对计数地板（≤3.81%）是与
  **Phase 8 final** 的比较；本阶段 P1 已重测测量盒（跨测量代际），该地板对照应注明
  「跨测量代际（P1 重测 vs Phase 8 final）可比性」脚注，不得省略；F3② OCD
  「同 run 修复前后」为评估侧同代际比较。
- **跨对象修复对摆位的副作用披露（GT-free 约束实证）**：P2 repair（严格累计信任
  区间 + 测量一致性目标）后 9 场景等权 Obj@25% **0.2333 → 0.2222**（layout02
  0.3→0.2、layout06 0.4→0.3、layout10 0.3→0.4）；Pair@10cm 均值不变（0.0351），
  OCD 均值 84.57→85.13 cm。说明在无 GT 的运行期信号下，穿透平移修复仍可能在部分
  场景伤及摆位指标——这是 F3②「OCD 不上升」未达的实证，也是 GT-free 约束的真实
  代价，如实记录。
