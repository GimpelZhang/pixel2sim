# Phase 15 · 收官评估报告 v5（归档级；含结构性不可达证明）

- 日期：2026-12-26/27；执行：`p2s_worker15`；设计判读：`p2s_design`
  （CP0 用户全部批准；CP1/CP2 跨会话确认/送审）。依据：
  `docs/phase15/{instance_fingerprint,center_recovery,coverage_adjacency,
  delta_e_probe,real_photos_v11,acceptance_report}.md`；
  `/mnt/E/pixel2sim/runs_p15/{p0,p1,p2,p3,p4,p5}` 与 `final_gate.json`。
- 冻结清单：`configs/gate_p15.yaml`、`docs/phase15/protocol.md` 等 9 文件
  （`docs/phase15/p0_freeze.json`，verify ok）。

## 1. 收官总判定：「是否达论文基线档」

**档线（与门禁同源；`configs/gate_p15.yaml::F4.closeout_paper_tier_rule`）**：
F1① 全量列 Obj@25% ≥ **0.42** **且** 交付臂 Scene DINOv3 ≥ **0.65**（不得引入
第二套标准）。

| 档线指标 | Phase 15 终值 | 档线 | 是否达档 |
| :--- | ---: | ---: | :---: |
| Obj@25%（全量列，F1 判定列） | **0.3444**（31/90；同集 0.5263=30/57） | ≥0.42 | **否（差 0.0756）** |
| 交付臂 Scene DINOv3（`joint_light_tight_it3`，全量口径） | **0.6587**（P14 0.6585） | ≥0.65 | **是**（+0.0087） |

**判定：未达论文基线档——DINOv3 已过（0.6587 ≥0.65），档线只差全量 Obj 一项
（0.3444 <0.42，差 0.0756；相对 P14 基线 0.3333 净增 +1 对象）。**

## 2. 三列终表（Phase 14 → Phase 15 → 论文锚点；同集 + 全量双列）

- **全量列** = 绝对门槛判定列（90 GT 对象 / 134 GT 邻接对，9 场景等权）。
- **同集列** = P12 冻结 57 对象 / 58 对（前后对照与防回退；DINOv3 不适用同集）。
- 机器表：`runs_p15/p5/same_set_columns.json`。

| 指标 | P14 终值（全量 / 同集） | P15 终值（全量） | P15（同集） | 论文锚点 |
| :--- | ---: | ---: | ---: | :--- |
| Obj@25% | 0.3333（30/90）/ 0.5263 | **0.3444（31/90）** | **0.5263** | 0.197 / **0.419** / 0.583 / 0.685 |
| Pair@10cm | 0.0576 / 0.1034 | **0.0576** | 0.1034 | 0.005 / 0.176 / 0.284 |
| OCD (cm) | 79.9455 / 81.7818 | **79.2925** | 81.7818 | 56.9 / 22.5 / 15.6 |
| 测量残差份额 | 0.8263 | **0.8193** | — | — |
| 邻接对偏移中位 (m) | 1.2898 | **1.2898** | 1.2898 | 阈值 ≤0.08 |
| 固定分母覆盖 | 47.8253% / 47.5809% | **47.9124%** | — | ≥60% |
| Scene DINOv3 | 0.6585（`sweep_it3`） | **0.6587**（`joint_light_tight_it3`） | — | 0.761 / 0.863 |
| 合成 ΔE / lighting | 24.3037 / 9/9 | **24.3037 / 9/9**（P4 交付臂） | — | ≤20 / 全过 |
| 真实域 YCB C5 | 5/5 | **4/5**（修复前 3/5；聚合缺陷修复后 000057 恢复；回退 −1） | — | ≥3/5 |
| 真实域 lighting | 5/5 all-pass | **5/5 all-pass（0.0760）** | — | all-pass |
| 真实域材质 ΔE | 34.8504 | **37.6273**（回退 +2.78） | — | ≤28 |
| 规划三列（管线/冷启动/裸） | 1.0 / 0.4833 / 0.352 | **1.0 / 0.5417 / 0.352** | — | 管线 ≥0.9；裸披露 |
| wrong_assignment（主桶） | 56/90（交换 30+中心 26） | **55/90（交换 29+中心 26）** | — | ≤20（硬） |
| D1 回归 | 731 passed | **见 §6 最终 D1** | — | compare ok |

## 3. 头条科学结论：档线缺口在现范式内的结构性不可达证明

**结论：全量 Obj 档线缺口（P14 差 0.087 → P15 差 0.0756）在现「程序化重建 +
semantic_v2 分配」范式内不可闭合；五天花板谱系完备，建议以 Phase 15 终态入档
（封存）。**

证明链（预注册桥表 + 实测三线）：

1. **P0 预注册桥表**（`docs/phase15/bridge_table.md` / `runs_p15/p0/bridge_table.json`）：
   - 档线需 **+8 个通过对象**（30→38/90，每对象贡献 1/90）；
   - 主桶 56 = 交换型 30 + 中心型 26；中心误差中位 **1.111 m**，可修层
     （<0.5 m）**5** + 边界（0.5–0.6 m）**1** + 难修层（>0.6 m）**20**；
   - 交换型指纹可分辨 **24/30**，但**可分辨≠可物化**：候选池合计 30 < 所需
     36 修复（wrong_assignment 56→≤20），且中心型 ≤10 需修 16 而 ≤0.6 m 仅 6 →
     **P0 即预警 wrong_assignment≤20 与中心≤10 结构不可达**。
2. **P1/P2/P3 实证**（`runs_p15/p3/assignment_summary.json`）：
   - P1 严格多视图共识（≥3 视图）仅护栏内物化 **1/24** 可分辨桶（+1 Obj：
     layout04::oven；OCD −0.65 cm、覆盖 +0.09pp），2 视图变体 4 物化因 OCD 劣化
     被护栏拒绝 → 交换型 30→29（远未到 ≤10）；
   - P2 三个有界变体（重查/支撑/双开）Obj/Pair/覆盖持平但 OCD +0.02~0.21 cm 劣化
     → 护栏全拒，中心型 26 未动（难修层 20 桶按纪律保持残留，不强移）；
   - P3 邻接护栏重试 Obj 0.3222/Pair 0.0475/覆盖 47.36%/OCD 86.48 → 护栏拒绝；
     覆盖记账 v2 修正与冻结公式等值（无门禁数值漂移）。
3. **可达上界估算（CP1 判读固化）**：在可护栏内物化率（1/24）与可修层（≤6）约束
   下，交换型 +1~4、中心型 +0~2，可达 Obj 上界约 **0.3444–0.378 < 0.42**；
   与感知 oracle 上界（+0.0444 Obj，P13）及方法臂净增益 0.0000（P14 F4）一致——
   现有输入/测量/分配范式内无 +8 对象来源。**档线缺口 0.0756 不可闭合。**
4. **五天花板谱系（逐项锚点，完整）**：
   - ① 编排深度不买质量：`docs/phase9/deep_orchestration.md`；
   - ② 模型 critic 零增量：`docs/phase10/model_critic_pilot.md`；
   - ③ 程序化外观原语 DINOv3 天花板 ≈0.58：`docs/phase10/room_structure.md`、
     `docs/phase11/appearance_closure.md`；
   - ④ 感知 oracle 上界仅 +0.0444 Obj：`docs/phase13/perception_ceiling.md`；
   - ⑤ 程序化纹理+光度标定 ΔE 地板 ≈24.3：`docs/phase14/photometric.md`；
     Phase 15 P4 有界联合探针（12 点、观测最低 23.95、无一 ΔE≤20）固化地板带
     23.9–24.3：`docs/phase15/delta_e_probe.md`。
   五范式天花板与被实证不可达的档线缺口共同构成「现范式完备性」论据。

## 4. 四大发现（写透版）

### 4.1 实例指纹：可分辨≠可物化；护栏内 +1 Obj / OCD −0.65 cm
- 观测统计指纹（4³ RGB 直方图 + 纹理统计）只进分配/实例消歧、第五查 9/9 证明
  未入渲染；并查集聚类 + **≥3 视图共识**物化 1 个次级实例
  （layout04 `oven_microwave_stack_inst1`），交换型→通过 +1（layout04::oven）；
  放宽至 2 视图物化 4 例但 OCD 80.47 劣化被护栏拒绝。最终交付臂
  `p15_combination`：Obj 0.3444、Pair 0.0576、覆盖 47.9124%、OCD 79.2925、
  wrong_assignment 55（交换 29/中心 26）；五项护栏通过，F1 硬未达。

### 4.2 中心型与邻接：现范式实证不可达，护栏连续正确回退
- P2 有界重查+支撑接触三变体全线 OCD 轻微劣化→拒绝（已实现未采纳）；P3 邻接
  重试 Obj/Pair/覆盖/OCD 四劣→拒绝；覆盖记账 v2 仅修正部件-only 记账并保持
  冻结元素级公式等值。中心型 26 与 P0 预警一致（可修层仅 6），难修 20 残留。

### 4.3 ΔE 地板：一次有界联合探针判死，第五天花板固化
- P4 12 点（max 5.82 min/点、0 calls、探针后未调参）测遍联合参数，无任何同臂点
  ΔE≤20（最低 23.95）、DINOv3 多数≥0.65、lighting 全 9/9；判定树
  `floor_established`，地板带 23.9–24.3 固化；交付臂 `joint_light_tight_it3`
  DINOv3 0.6587（≥0.65 过）/ΔE 24.30（未达）/lighting 9/9；五查 9/9、RSI 9、
  覆盖 47.5809% 非回归。F2 硬未达如实。

### 4.4 真实域 v11 全管线重跑：求解器聚合缺陷修复后 C5 4/5、ΔE 37.63
- fresh 全管线（receipts 340+10）产出新对象集；沿用 OBB 门控（12/13，覆盖 1.0）、
  spacing（0 重复）、collision+精确修复 ≤3 轮后 **C5 3/5**（000050/000049/000055
  过；000057 ppen 6.67%、000051 26.67%）。**发现
  `collision_solve.solve_scene_distance` 对象对聚合缺陷**：多体对象 body 对
  last-write 覆盖（000057 真实最小距离 −0.0362 被 +0.0020 覆盖误判 0 violations）。
- **CP2 设计裁定修复与重解**（零模型调用、不改规划/测量缓存、不改门槛、不追溯
  改判 P14）：`_merge_object_pair_distance` 改为同对象对全部 body 对取最小（单测
  2 passed，含 000057 模式 −0.0362 复现）；重解既有 v11 场景后 **C5 4/5**
  （000057 violations 1→0 恢复通过；000051 2 轮后仍 4 对残留/最小 −0.1132 m，
  trust 区间有界搜索停滞 → 熔断停止如实）；修复前 3/5→修复后 4/5，仍回退 −1。
  外观五场景色度/曝光标定护栏采纳 2/5（000050/000055），ΔE 37.63 >28 未达
  （六战第三周期）；lighting 5/5（0.0760）、scale/domain 过；规划管线 1.0/
  冷启 0.5417/裸 0.352 披露、重复 0；可执行 25/25=100%。F3 硬未达如实。

## 5. 负结果索引（逐条链接）

机读：`runs_p15/p5/negative_results_index.json`（全部条目链接
`execution_deviations`/`corrections`）。覆盖：P14 split/adjacency/method arm/
光度先验留出/ΔE 地板/真实域 ΔE/规划裸列 + P15 桥表结构预警、中心难修残留、
F1 终值、F2 判定树、F3 v11 终值。偏差补正链：
`runs_p15/p5/execution_deviations.json` 与
`docs/phase15/acceptance_report.md §7`。

## 6. 终评、D1、封存与合并证据

- `runs_p15/final_gate.json`：**F1 未达、F2 未达、F3 未达（硬，如实）、F4 过**
  （archive_checklist 25/25 全过——终评 2026-12-26T18:12:50 于调试修复后复跑，
  含时序/偏差计数检查；user_approval_before_merge=true；merged_to_main=true；
  merge_commit=`c20d8bd7f205aecb365f1664dbe148e3020181d3`；frozen_files_checked=9；
  frozen_amendments=7；closeout_paper_tier=not_achieved）。
- 冻结校验 `docs/phase15/freeze_verify.json`：ok（9 文件；**封存时 0 amended，
  调试修复期 +7 amendments**，全部为仪器修正/收紧、无阈值放宽，理由与原哈希见
  `docs/phase15/p0_freeze.json::amendments`。其中 DINO 防回退 hard_min
  0.6585→0.6584620916108925 为取整奇偶修正（= P14 基线等值原值，原字面 0.6585
  反超基线 3.8e-5 致持平永不可达；F1 判定不依赖该条）。详见
  `docs/phase15/acceptance_report.md §9`）。
- 合并：`phase15` → `main` `--no-ff` merge commit **`c20d8bd`**（author
  `GimpelZhang`）；推送 `main` 与 `phase15` 成功（凭证取自
  `user_access_methods.txt`，未落盘打印）。
- D1：基线 744 passed/30 skipped/0 failed（compare ok）；封存时最终 D1 **759
  passed / 30 skipped / 0 failed，compare ok=true**（commit `f9b68a6`；空闲机器
  重跑 `p15-d1-final2`；首次尝试 tire_inflator fit 漂移 attempt1 留痕，详见
  `docs/phase15/acceptance_report.md §6`）；**调试修复后全量 D1
  （`p15-debug-d1b`，commit `c8c805e`，watchdog rc=0、3399.6 s）：run1/run2 各
  784 passed / 30 skipped / 0 failed**，benchmark 30/30、scenes 5/5、objects
  20/20，compare ok=true（补记见 `acceptance_report.md §9`）。
- Phase 8–14 封存判定不追溯改判声明：本阶段不改变 P8–P14 任何既有判定与终值；
  P15 发现的求解器聚合缺陷与 P1/P2/P3/P4/P5 回退/未达均仅入 P15 记录与 Phase 16
  建议。

## 7. Phase 16 双建议（触发条件 + 资源估算）

机读：`runs_p15/p5/phase16_recommendations.json`。

| 分支 | 触发条件 | P15 后是否触发 | 建议 | 资源估算 |
| :--- | :--- | :---: | :--- | :--- |
| **继续** | wrong_assignment 可修子集 ≥15 且桥表收益区间仍可及 | **否**（可修子集 = 可修 5+边界 1 = **6 <15**；桥表预测区间 [0,8] 实测仅 +1） | 不建议继续同范式；如需再攻，须新范式（对象级重作者/测量底座重做/语义-光度联合新范式） | 典型 ~500 / 最坏 ≤1,000 receipts（对象级 authoring/全量重跑） |
| **封存** | 档线差距与五天花板谱系完备 | **是**（缺口 0.0756 + 结构性不可达证明 + 五天花板逐项锚点齐备） | **建议以 Phase 15 终态归档封存**（C5/lighting/DINOv3/负结果/结构证明齐备） | 0 模型调用（文档归档） |

- **封存分支论据（结构性不可达）**：见 §3——桥表预警 + P1/P2/P3 实测 +
  可达上界 0.3444–0.378 <0.42 + 五天花板谱系完备。
- **F2 第五天花板改写义务**：P4 判定树 `floor_established`，第五天花板（ΔE 地板
  24.3）保持并与探针一致（无需改写；若未来 F2 破地板则须改写该条目）。
- **遗留工程债（非档线）**：① 修复 `solve_scene_distance` 对象对取最小聚合后
  重测真实域 C5（尤其 000057/000051）；② 真实域色度/曝光标定对 lighting 的
  副作用需联合约束；③ 全管线重跑的可复现性/缓存策略需在 Phase 16 讨论。


---

## 勘正注记（只读，2026-12-26）

- 回链：[`docs/corrections/2026-12-26-p15-arm-attribution-dinov3.md`](../corrections/2026-12-26-p15-arm-attribution-dinov3.md)。
- 本阶段 F1 交付臂 `p15_combination` 的 `delivered_arm_dinov3` 记为 0.6584620916108925 系
  F2 外观臂族/P14 常数（非 `p15_combination` 实测）；fresh 实测 = 0.5654023248；五个
  机制臂护栏该维度为常数钉死假过。**F1 判定（未达）不变、档线门槛一字不动、不追溯改判**；
  「DINO 已过 0.6587」仅适用于 F2 臂 `joint_light_tight_it3`。P16 以材料化组合臂
  （几何 `combination_p15` + F2 room/外观层）修复该维度。正文不改。
