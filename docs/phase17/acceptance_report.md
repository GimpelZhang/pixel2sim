# Phase 17 验收报告（测量绑定与重对应；差距收敛第十轮）

- 日期：2026-12-27；执行：`p2s_worker17`；设计判读：`p2s_design`；用户授权：
  按 Plan 建议全部批准（CP0；P1 bug 修复复测经用户/设计批准）。
- 依据：`~/robot/pixel2sim_phase17_plan.md`（v2；sha256 `16bbd126…`）；桥表
  `docs/phase17/bridge_table.md`；规格 `docs/phase17/specs.md`；设计收官判读框架
  `~/robot/pixel2sim_phase17_closeout_verdict.md`；`runs_p17/{p0,p1,p2a,p2b,p3b,p4,p5}`、
  `final_gate.json`；事故勘误
  `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`。

## 1. 总判定

| 验收项 | 判定 | 说明 |
| :--- | :---: | :--- |
| F1 实例身份绑定重建（P1） | **未达如实**（已实现未采纳；机制类死亡） | v1 实现缺陷 −0.1111 Obj；v2 修复复测仍护栏失败 [Obj,Pair,OCD]（ΔObj −0.0111、OCD +13.81 cm）；v1 归档；封存不再测 |
| F2a 局部位姿精修（P2a） | **未达如实**（已实现未采纳） | 护栏失败 [Obj,Pair,覆盖,OCD]；ΔObj −0.0111、OCD +0.383 cm、DINO +0.00731、份额 −0.13734；边界纪律 max 0.175m/17.5° |
| F2b 重对应/重定位（P2b，主攻） | **未达如实**（已实现未采纳） | 护栏失败 [Obj,Pair,OCD]；8 重绑定 → wrong_assignment +4；ΔObj −0.0444、覆盖 +0.647pp；trust-drop 9/9 |
| F3 Blender 原生物化+几何丰富度（P3b） | **未达如实**（已实现未采纳） | 护栏失败 [覆盖,OCD,DINO]；parity 10/15=66.7%；防灌水 3/15 通过、12 回退；Obj 0 增量；检测器修复 0cbaaa7 + 逐对象审计 |
| F4 终评与收官 v7 | **过**（归档级；见 §6） | 交付臂组合护栏（采纳集 ∅→基臂）；真实域不回归（v11 沿用）；D1 全绿；archive_checklist 25/25；用户批准合并 |

**档线（公式一字未动）**：全量 Obj@25% ≥0.42 **且** 交付臂 Scene DINOv3 ≥0.65。
P17 交付臂 = 离线修复基臂 `runs_p17/p0/off_arm_repaired`（= P16 终值全列；四机制全部
被护栏拒绝）：全量 Obj **0.3444**（<0.42 未达）、DINOv3 **0.6613692**（≥0.65 过）
→ **未达论文基线档（预期内；P15 结构性不可达结论不追溯改判并延伸覆盖绑定/重对应层）**。

## 2. 三列终表（P16 终值 → P17 终值 → 论文锚点）

| 指标 | P16 终值（全量/同集） | P17 终值（全量/同集） | 论文锚点 |
| :--- | ---: | ---: | ---: |
| Obj@25% | 0.3444（31/90）/ 0.5263 | **0.3444（31/90）/ 0.5263**（四机制均拒；交付臂=基臂） | 0.197 / **0.419** / 0.583 / 0.685 |
| Pair@10cm | 0.0576 / 0.1034 | **0.0576 / 0.1034** | 0.005 / 0.176 / 0.284 |
| OCD (cm) | 79.2925 / 81.7818 | **79.2925 / 81.7818** | 56.9 / 22.5 / 15.6 |
| 测量残差份额 | 0.8193 | **0.8193** | — |
| 邻接对偏移中位 (m) | 1.2898 | **1.2898** | 阈值 ≤0.08 |
| 固定分母覆盖 | 47.9124% | **47.9124%** | ≥60% |
| Scene DINOv3 | 0.6613691568（off 实测；地板 0.658462） | **0.6613691568**（off_arm_repaired fresh delta=0） | 0.761 / 0.863 |
| 合成 ΔE / lighting | 24.3037 / 9/9 | **24.3037 / 9/9**（未改外观） | ≤20 / 全过 |
| 真实域 YCB C5 | 4/5 | **4/5**（不回归维持，沿用 v11） | ≥3/5 |
| 真实域 lighting / ΔE | 5/5（0.0760）/ 37.6273 | **5/5（0.0760）/ 37.6273** | all-pass / ≤28 |
| 规划三列（管线/冷启/裸） | 1.0 / 0.5417 / 0.352 | **1.0 / 0.5417 / 0.352** | 管线 ≥0.9；裸披露 |
| D1 回归 | 811 passed/30 skipped | **见 §6 最终 D1** | compare ok |

## 3. 逐机制两态表（off=off_arm_repaired 实测=P16 冻结值；五项护栏）

| 机制 | 判据 | off 基线 | ON 臂 | Δ（Obj / Pair / 覆盖 / OCD / 份额 / DINO） | 护栏 | 采纳 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| P1 身份绑定 v1（含实现缺陷，归档） | 五项护栏不劣 | 基臂实测 | `p1_identity_binding` v1 | −0.1111 / −0.0437 / −0.762pp / +38.02cm / −0.0115 / −0.00458 | 失败 [Obj,Pair,覆盖,OCD,DINO] | 拒绝（缺陷，v2 复测） |
| **P1 身份绑定 v2（修复复测；approximation disclosed）** | 同上 | 基臂实测 | `p1_identity_binding` v2 | **−0.0111** / **−0.0101** / +1.023pp / **+13.81cm** / +0.0195 / +0.00012 | 失败 [Obj,Pair,OCD] | **拒绝**（机制类死亡） |
| P2a 局部位姿精修 | 同上 | 基臂实测 | `p2a_local_pose` | **−0.0111** / **−0.0038** / **−0.250pp** / **+0.383cm** / −0.13734 / +0.00731 | 失败 [Obj,Pair,覆盖,OCD] | 拒绝（已实现未采纳） |
| P2b 重对应 | 同上 | 基臂实测 | `p2b_recorrespondence` | **−0.0444** / **−0.0101** / +0.647pp / **+6.317cm** / +0.00197 / +0.00070 | 失败 [Obj,Pair,OCD] | 拒绝（已实现未采纳） |
| P3b Blender 原生物化+丰富度 | 同上 | 基臂实测 | `p3b_blender_native` | 0.0 / 0.0 / **−0.689pp** / **+0.593cm** / +0.00227 / **−0.00038** | 失败 [覆盖,OCD,DINO]；防灌水 12/15 回退 | 拒绝（已实现未采纳） |

- 采纳集合 = ∅；中性不采纳清单 = ∅（全部护栏失败）。
- 预注册区间实测均未达（反向或持平）：P1 Obj −0.0111（预注册 +0.02~+0.08）、exchange 31/center 25（wrong_assignment 55→56）；
  P2a Obj −0.0111（+0.02~+0.05）、OCD +0.38（预期 −5~−18）、中心桶 −1；P2b 合计
  wrong_assignment +4（预期 −5~−15）、Obj −0.0444；P3b 覆盖 −0.689pp（+10~25）、
  DINO −0.00038（+0.05~0.10）、Obj 0（0~+0.03 下沿）。区间不修订。
- 桶诊断（evaluation-side，JSON 于各 summary）：P1 v2 wrong_assignment 56（exchange 31/
  center 25）；P2a 56（31/25）；P2b 59（31/28）。

## 4. 机制实现与证据索引

- P0 协议/桥表/规格/gate：`docs/phase17/{protocol,bridge_table,specs,p0_off_arm_repair,
  p0_d1}.md`、`configs/gate_p17.yaml`、`docs/phase17/p0_freeze.json`（9 文件 + attached；
  amendments #1/#2，`verify_freeze.json` ok）。
- P0 根因三分审计：`tools/phase17/identity_binding_audit.py` →
  `runs_p17/p0/identity_binding_audit.json`：55 行 — binding_error **46**（83.64%）、
  placement_error **4**（7.27%）、lift3d **2**、other **3** → P1/P2a go。
- P1：`src/p2s/measurement/identity_binding.py`、`backend.py` 接线；
  `tools/phase17/identity_arm.py`（v2）；`docs/phase17/identity_binding.md`；
  `runs_p17/p1/{identity_binding_summary,arm_eval_p1_identity_binding,
  identity_binding_arm_build,identity_binding_attribution,v1_archive/}`。
- P2a：`src/p2s/scene/global_pose_local.py`；`docs/phase17/local_pose.md`；
  `runs_p17/p2a/{local_pose_summary,arm_eval_p2a_local_pose,local_pose_arm_build}.json`。
- P2b：`src/p2s/scene/recorrespondence.py`；`docs/phase17/recorrespondence.md`；
  `runs_p17/p2b/{recorrespondence_summary,arm_eval_p2b_recorrespondence,
  recorrespondence_arm_build}.json`（含迁移矩阵与 trust-drop 检查）。
- P3b：`src/p2s/physics_export/blender_native.py`、`src/p2s/dsl/blender_native_impl.py`、
  `src/p2s/blender_worker/native_entry.py`；`tools/phase17/blender_native_arm.py`；
  `docs/phase17/blender_native.md`；`runs_p17/p3b/{blender_native_summary,
  arm_eval_p3b_blender_native,blender_native_arm_build,anti_inflation_audit}.json`。
- P4/P5：`docs/phase17/delivery_arm.md`、`runs_p17/p4/delivery_arm_manifest.json`、
  `runs_p17/p5/*`、`runs_p17/final_gate.json`。
- 预防/事故：`tools/phase17/{repair_off_arm,symlink_guard}.py`；
  `tests/unit/scene/{test_phase17_copy_guard,test_phase17_p3b_guards}.py`；
  `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`；
  `docs/phase16/closeout_assessment_v6.md` 只读回链注记。

## 5. 负结果索引（7 条必链 + P0 正面/证伪同页并列）

1. **P1 v1 归因（实现缺陷）** → `runs_p17/p1/identity_binding_attribution.json`：
   raw 盒覆盖下游精修链（22 同视图对象中 10 位移>5cm/最大 0.437m；36/36
   untrusted_measurement 被覆盖；inst1 共享 evidence 双中心）。
2. **P1 v2 复测（修复后仍拒）** → `runs_p17/p1/identity_binding_summary.json`
   （`v1_archive`、`assembly_fidelity` delta-transplant 近似披露）与
   `docs/phase17/identity_binding.md` §v2。
3. **P2a** → `runs_p17/p2a/local_pose_summary.json`（±0.2 m 内目标函数与 Obj 容差冲突；
   lost 1 = layout07 p3_free_box）。
4. **P2b** → `runs_p17/p2b/recorrespondence_summary.json`（8 重绑定 → 错配 +4）。
5. **P3b** → `runs_p17/p3b/anti_inflation_audit.json`（12/15 防灌水回退、检测器修复
   0cbaaa7、caveat、逐对象三断言）与 `blender_native_summary.json`。
6. **P16 symlink 写穿事故** → `docs/corrections/
   2026-12-27-p16-symlink-writeback-incident.md`（294 文件/33 实例；P16 P2 数字方向未知
   的已知限制，不重开）。
7. **P0 审计正面事实与机制证伪同页并列**：binding_error 46/55 = 83.6% 为真，但
   四机制实测全部护栏拒绝 → 「绑定错误存在」≠「修绑定可改善」；对应修复假设在本
   感知-测量-摆位底座下被证伪，P15 结构性结论延伸覆盖绑定/重对应层。
- 机读：`runs_p17/p5/negative_results_index.json`（全部链接
  `execution_deviations.json` / corrections / 事故勘误；`linked_to` 非空断言）。

## 6. 终评、D1、冻结与合并证据

- 终评：`runs_p17/final_gate.json`（`tools/phase17/final_gate.py` 读冻结
  `configs/gate_p17.yaml` 与 `runs_p17/final_gate_inputs.json`）→
  **F1/F2a/F2b/F3 未达如实、F4 过**（archive_checklist **25/25**）。
- 最终 D1：见 `docs/phase17/p0_d1.md` §最终 D1（worktree@`0cbaaa7`，`p17-d1-final`；
  `regression_p17/final/comparison.json` ok=true）。
- 冻结校验：`docs/phase17/freeze_verify.json` ok=true，9 文件，2 amendments
  （#1 事故恢复/收紧；#2 archive checklist anti-inflation 语义澄清；无阈值放宽）。
- 用户批准与合并：设计终审通过并转呈用户批准（2026-12-27）→ `phase17` → `main`
  `--no-ff` merge commit **`5b285d3`**（author GimpelZhang），推送 `origin/main`
  （`17cf7de..5b285d3`）与 `origin/phase17` 成功；`runs_p17/p5/closeout_summary.json`
  （`user_approval_before_merge=true`, `merged_to_main=true`, `merge_commit=5b285d3`,
  `archive_checklist 25/25`）；`runs_p17/final_gate.json`：**F1/F2a/F2b/F3 未达如实、
  F4 PASS**。
- **Phase 8–16 封存判定不追溯改判**：本阶段不改变 P8–P16 任何既有判定与终值；
  P16 四机制仍为已实现未采纳（不重开）；P15 勘误记录维持；P16 P2 污染不确定性仅记
  已知限制。

## 7. 偏差与补正

1. **P0 off 臂 symlink 写穿事故（det_guard → 精确恢复）**：见 §5.6、
   `docs/phase17/p0_off_arm_repair.md`、`docs/phase17/protocol.md` 与
   `p0_freeze.json::amendments` #1。修复臂 `off_arm_repaired`（8231 文件 sha256、
   0 symlink）全部 9 项非 DINO delta=0 + DINO delta=0；源目录不改写。
2. **P0 冻结 amendments**：#1（gate/protocol/clean audit/gate 单测：事故恢复、无 symlink
   审计、checklist 25 项）；#2（gate：`p3b_geometry_anti_inflation` 语义=审计已记录，
   非阈值放宽）。verify ok（n_amended=4：#1 事故恢复/收紧涉及 4 文件；#2 更新 gate 同文件）。
3. **P1 arm-builder 缺陷与一次性 bug 修复复测（v2）**：归因、批准、delta-transplant
   近似披露、v1 归档、v2 仍拒（机制类死亡，不再复测）；deviation 条目
   `p1_arm_builder_downstream_bypass_bugfix_v2`。
4. **P3b 防灌水检测器修复（0cbaaa7，15 对象运行前）**：stale visual prune、隐藏壳严格
   包含+相对参考、参考统计前置；单测 `test_phase17_p3b_guards.py` 4 passed；caveat
   与逐对象审计；layout05 对象 export_error（缺 spec）导致 parity 未评估，显式
   `status=rolled_back / parity.passed=false` 入档。
5. **真实域**：交付臂无机制采纳、默认关 → 沿用 v11 免重跑（CP2 确认，0 receipts）。

## 8. 预算

- P0/P1/P2a/P2b/P4 确定性：0 receipts；P3b Object Author：**124 receipts**
  （15 对象，6–13/对象，max 13≤15；总计 124 ∈ 100–250）；P4 真实域 0（不重跑）；
  合计 **124** ≤ 典型 250（免重跑）/ 最坏 1,000；熔断未触（修复轮 0、重跑 0）。
- `runs_p17/p5/budget_receipts.json`。
