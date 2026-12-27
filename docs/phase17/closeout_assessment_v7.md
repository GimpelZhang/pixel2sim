# Phase 17 · 收官评估报告 v7（测量绑定与重对应；差距收敛第十轮）

- 日期：2026-12-27；执行：`p2s_worker17`；设计判读：`p2s_design`
  （判读框架 `~/robot/pixel2sim_phase17_closeout_verdict.md` 并入）。
- 依据：`docs/phase17/{protocol,bridge_table,specs,identity_binding,local_pose,
  recorrespondence,blender_native,delivery_arm,acceptance_report,p0_off_arm_repair,
  p0_d1}.md`；`runs_p17/{p0,p1,p2a,p2b,p3b,p4,p5}`、`final_gate.json`；
  `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`。

## 0. 头条科学结论：证伪链（四段）

Phase 17 是对「差距主因在测量绑定/对应层」假设的直接检验，结果为**证伪**：

1. **假设来源**：P0 根因三分审计（零调用、评测侧）实测 wrong_assignment 55 桶中
   **绑定误差 46/55 = 83.6%**、摆位误差 4/55 = 7.3%——目标位置明确
   （`runs_p17/p0/identity_binding_audit.json`）。
2. **机制检验全部失败**：
   - P1 绑定重建：v1 含实现缺陷（raw 盒绕过下游精修链 → −10 Obj）；**v2 修复后仍
     −0.0111 Obj / OCD +13.81 cm / wrong_assignment +1**（机制类死亡，封存不再测）；
   - P2a 局部位姿（边界纪律内 max 0.175 m / 17.5°；份额 −0.137、DINO +0.0073，但
     Obj −0.0111 / OCD +0.383 cm）；
   - P2b 重对应（8 次重绑定 → wrong_assignment 55→59，+4）；
   - P3b 几何丰富度（15 对象 12 被防灌水回退，3 保留 Obj 零增益；护栏三项失败）。
3. **结论（升级 P15）**：「绑定/对应错误存在」与「修绑定/对应能改善重建」是两回事——
   **对应修复假设在本感知-测量-摆位底座下被证伪**。Phase 15 的结构性不可达结论（现
   范式内上界 0.3444–0.378）**延伸覆盖绑定/重对应层**：该层误差在本底座下表现为
   **不可由绑定/重对应机制修复**（可能对感知输入/整体重建范式强耦合）。
4. **与 P16 的合成图景**：P16 论文机制补漏四线全拒 + P17 底座攻四线全拒 = 论文差距
   （Obj 0.685 vs 0.3444）**不在「补机制」与「修绑定」两个杠杆上**；剩余解释收敛到
   （a）感知/生成底座代差（物体程序丰富度、几何表达），（b）论文工具面/模型组合的
   系统效应（未在本工程可复现范围内验证）。

> **同页必读（防断章）**：第 1 段（binding 83.6% 为真）与第 2–3 段（四机制全拒、
> 对应修复假设被证伪）必须同页并读；不得单独引用审计支持「绑定假设」。

## 1. 两层判定（结论）

| 层 | 判定 |
| :--- | :--- |
| **机制层** | P1 身份绑定 / P2a 局部位姿 / P2b 重对应 / P3b Blender 物化+丰富度——
  **四线全部「已实现未采纳」**（五项护栏未过；P1 修复后一次性复测仍拒 → 机制类死亡；
  P3b 防灌水 12/15 回退且护栏三项失败）。采纳集 = ∅ |
| **档线层** | **未达**：全量 Obj 0.3444 < 0.42（差 0.0756）；Scene DINOv3 0.661369 ≥ 0.65
  （过）。档线公式一字未动 |
| **交付臂** | = 离线基臂 `runs_p17/p0/off_arm_repaired`（= P16 终值全列）；真实域
  v11 沿用免重跑（C5 4/5、lighting 5/5、ΔE 37.6273 ≤37.63） |

档线公式：`F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65`（与
`configs/gate_p17.yaml::F4.closeout_paper_tier_rule` 同源，未改）。

## 2. 机制结果与三列终表

- 三列终表见 `docs/phase17/acceptance_report.md` §2（P16 终值 → P17 终值 → 论文锚点；
  P17 交付臂 = 基臂，全列同 P16 终值）。
- 四线两态表 + 护栏/采纳状态见 `acceptance_report.md` §3（逐机制 ΔObj/ΔPair/Δ覆盖/
  ΔOCD/Δ份额/ΔDINO 与失败指标齐全；采纳集 ∅；中性不采纳 ∅）。
- 预注册区间四项全部未达（反向或持平）；区间不修订：P1 Obj −0.0111（+0.02~+0.08）、
  P2a Obj −0.0111 / OCD +0.383（预期 −5~−18）、P2b 合计 +4（预期 −5~−15）、P3b 覆盖
  −0.689pp / DINO −0.00038。`mechanism_summary.json::result_table` 机读。

## 3. 五天花板谱系（P15 固化；本阶段不重攻，只延伸）

1. 编排深度不买质量：`docs/phase9/deep_orchestration.md`
2. 模型 critic 零增量：`docs/phase10/model_critic_pilot.md`
3. 程序化外观原语 DINOv3 天花板 ≈0.58→0.66：`docs/phase10/room_structure.md`、
   `docs/phase11/appearance_closure.md`
4. 感知 oracle 上界仅 +0.0444 Obj：`docs/phase13/perception_ceiling.md`
5. 光度 ΔE 地板 23.9–24.3：`docs/phase14/photometric.md`、
   `docs/phase15/delta_e_probe.md`

- **天花板③改写义务判定（`ceiling3_rewrite_obligation_judged`）**：交付臂 DINOv3
  **0.6613692 > 0.66 上沿**（超出 +0.001369）→ 按计划 §4.3 **改写天花板③条目**：
  原文「程序化外观原语 DINOv3 天花板 ≈0.58→0.66」由 P16 组合基臂（P15 几何 +
  F2 room 结构/外观层）实测 **0.6613692** 轻微突破 0.66 上沿；**归因杠杆=外观/结构
  注入与几何树组合**（P16 `base_arm_dino_attribution`：结构注入 +0.06547、几何树
  残差 −0.06291、指纹实例 0.0），**非本阶段机制**（P3b 未采纳、DINO 实测 −0.00038；
  P2a 单臂 DINO 0.668678 但护栏拒绝未入交付臂）。天花板③改为「程序化外观 + F2
  结构/外观层组合下实测 0.66137（轻微超 0.66 原上沿）」；**不追溯改判 P8–P16 任何
  判定**。
- P16 封存评估 `docs/phase16/closeout_assessment_v6.md` 维持（仅追加只读事故回链注记）。

## 4. Phase 18 双建议（预注册触发）

| 分支 | 预注册触发 | 实测 | 建议 | 资源（分项） |
| :--- | :--- | :---: | :--- | :--- |
| 继续 | ≥1 机制采纳 **且** 组合臂净增 ≥ +5 对象（≥0.4000）且护栏过 | **未触发**（0 采纳、净增 0） | 不建议同底座继续 | P3b 尾部 100–250 + P4 重跑 0/340/700 + 可选模型 A/B 另计 300–600；不含 A/B 典型 ~500 |
| **封存** | 全部回退 **或** 净增 ≤ +2（≤0.3667） | **已触发**（四线全拒） | **建议封存**：以 Phase 17 终态归档；若再攻须换底座（感知/生成范式、对象级重作者）而非再加机制 | **0 模型调用**（文档归档） |
| 中间带 | +2 ~ +5（0.3667–0.4000） | 不适用（净增 0） | — | — |

机读：`runs_p17/p5/phase18_recommendations.json`。

## 5. 负结果索引（7 条必链 + 同页并列）

1. P1 v1 归因（实现缺陷：raw 盒覆盖下游精修链 / 36 untrusted 被覆盖 / inst1 共享
   evidence 双中心）→ `runs_p17/p1/identity_binding_attribution.json`（v1 归档
   `runs_p17/p1/v1_archive/`）；
2. P1 v2 复测（修复后仍拒，delta-transplant 近似披露）→
   `runs_p17/p1/identity_binding_summary.json`（`v1_archive`、`assembly_fidelity`）；
3. P2a（±0.2 m 内目标函数与 Obj 容差冲突；lost 1 layout07 p3_free_box）→
   `runs_p17/p2a/local_pose_summary.json`；
4. P2b（8 重绑定 +4 桶）→ `runs_p17/p2b/recorrespondence_summary.json`；
5. P3b（12/15 防灌水回退 + 检测器 caveat + commit 0cbaaa7 修复）→
   `runs_p17/p3b/anti_inflation_audit.json`、`blender_native_summary.json`；
6. **P16 symlink 写穿事故**（294 文件/33 实例；P16 P2 数字方向未知不确定性，不重开，
   已知限制）→ `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`、
   `negative_results_index.json::p16_p2_source_contamination_uncertainty`；
7. P0 审计正面事实（binding 83.6%）与机制证伪对照（**同页并列**）→
   `runs_p17/p0/identity_binding_audit.json` + 本报告 §0。

机读：`runs_p17/p5/negative_results_index.json`（全部 `linked_to` 非空；含 P16 继承
负结果索引与 P15 勘误链接）。

## 6. 真实域、D1、预算与冻结

- **真实域不回归**：交付臂未变更，v11 沿用免重跑（C5 4/5、lighting 5/5、
  ΔE 37.6273 ≤37.63；`runs_p17/p5/real_domain_non_regression.json` passed=true；
  CP2 确认，0 receipts）。
- **最终 D1**：`docs/phase17/p0_d1.md` §最终 D1（worktree@`0cbaaa7`，`p17-d1-final`；
  run1/run2 + compare；`regression_p17/final/comparison.json` ok=true）。
- **冻结**：`docs/phase17/freeze_verify.json` ok=true，9 文件，amendments #1（事故
  恢复/收紧：off 臂 repaired、symlink guard、clean audit 无 symlink、checklist 25 项）
  + #2（`p3b_geometry_anti_inflation` 语义=审计已记录）；无阈值放宽。
- **预算**：实际 receipts **124**（全部 P3b Object Author 15 对象；max/obj 13 ≤15；
  P0/P1/P2a/P2b/P4/P5 0）≤ 典型 250（免重跑）/ 最坏 1,000；熔断未触。
- **Phase 8–16 封存判定不追溯改判**：本阶段不改 P8–P16 既有判定与终值；P16 四机制
  rejected 不重开；P15 勘误只读维持。
- **事故勘误只读注记在位**：`docs/phase16/closeout_assessment_v6.md` 末尾只读回链
  注记；`docs/corrections/2026-12-27-p16-symlink-writeback-incident.md` 全文。

## 7. 合并与终审

- 设计终审（10 项检查单）通过 → 用户批准「合并并推送」（2026-12-27）→
  `phase17` → `main` `--no-ff` merge commit **`5b285d3`**（author GimpelZhang）；
  推送 `origin/main`（`17cf7de..5b285d3`）与 `origin/phase17` 成功；终评
  `runs_p17/final_gate.json`：F1/F2a/F2b/F3 未达如实、**F4 PASS**（archive_checklist
  25/25）；`runs_p17/p5/closeout_summary.json` `user_approval_before_merge=true`、
  `merged_to_main=true`、`merge_commit=5b285d3`。
- 设计终审 10 项检查单（`~/robot/pixel2sim_phase17_closeout_verdict.md` §5）逐项通过
  （见 `docs/phase17/plan_conformance_checklist.md` §4）。
