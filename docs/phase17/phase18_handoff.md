# Phase 17 → Phase 18 交接

- 阶段：Phase 17（分支 `phase17`，自 `main@17cf7de` 拉出；计划 v2 sha256
  `16bbd12645cdad20848b462c49d19aea07249bf616dfc5995de81b756b56f56e`）；收官日期
  2026-12-27。
- 文档：`docs/phase17/{protocol,bridge_table,specs,identity_binding,local_pose,
  recorrespondence,blender_native,delivery_arm,acceptance_report,closeout_assessment_v7,
  p0_off_arm_repair,p0_d1,plan_conformance_checklist}.md`；冻结
  `docs/phase17/{p0_freeze,freeze_verify}.json`；事故勘误
  `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`（+ P16 closeout 只读注记）。
- 运行根：`/mnt/E/pixel2sim/runs_p17/{p0,p1,p2a,p2b,p3b,p4,p5}`；回归
  `/mnt/E/pixel2sim/regression_p17/{baseline,final}`。

## 1. 本阶段关键结论（诚实版）

- **总体判定：未达论文基线档**（Obj 0.3444 < 0.42；DINO 0.661369 ≥ 0.65 过）。
  F1/F2a/F2b/F3 机制层**全部未达如实**（四线实现并两态实测，全部被五项护栏拒绝
  →「已实现未采纳」；P1 v2 修复复测仍拒 → 机制类死亡封存）；F4 归档级收官通过。
- **交付臂 = 离线修复基臂 `runs_p17/p0/off_arm_repaired`**（采纳集 ∅；全列 = P16
  终值；8231 文件 sha256 manifest、0 symlink）；真实域 v11 沿用免重跑（C5 4/5、
  lighting 5/5、ΔE 37.6273）。
- **四机制实测（Δ vs off 臂实测）**：
  - P1 v2（bug 修复复测；v1 归档）：Obj −0.0111 / Pair −0.0101 / OCD +13.81 cm /
    覆盖 +1.023pp / 份额 +0.0195 / DINO +0.00012；护栏 [Obj,Pair,OCD] 拒；
    wrong_assignment 55→56。
  - P2a：Obj −0.0111 / Pair −0.0038 / 覆盖 −0.250pp / OCD +0.383 cm / 份额
    −0.1373 / DINO +0.00731；护栏 [Obj,Pair,覆盖,OCD] 拒；边界 max 0.175m/17.5°。
  - P2b：Obj −0.0444 / Pair −0.0101 / OCD +6.317 cm / 覆盖 +0.647pp / DINO +0.00070；
    护栏 [Obj,Pair,OCD] 拒；8 rebound → wrong_assignment +4；trust-drop 9/9。
  - P3b：Obj 0 / Pair 0 / 覆盖 −0.689pp / OCD +0.593 cm / DINO −0.00038；parity
    10/15=66.7%；防灌水 3/15 通过（12 回退）→ 护栏 [覆盖,OCD,DINO] + 防灌水拒。
- **科学结论（证伪链）**：P0 审计 binding_error 46/55=83.6% 为真，但四机制检验
  全失败 →「绑定错误存在」≠「修绑定/对应可改善重建」；对应修复假设在本感知-测量-
  摆位底座下被证伪，P15 结构性结论延伸覆盖绑定/重对应层；与 P16 合成：差距不在
  「补机制」「修绑定」两个杠杆上，剩余解释收敛到感知/生成底座代差或论文工具面/
  模型组合系统效应。
- **负结果索引 7 条**（`runs_p17/p5/negative_results_index.json`）：P1 v1 归因、
  P1 v2 复测、P2a、P2b、P3b+检测器 caveat、P16 symlink 事故与 P2 不确定性已知限制、
  P0 审计正面事实与机制证伪同页并列。
- **预算**：receipts **124**（P3b Object Author 15 对象、max/obj 13；其余 0）≤ 典型
  250 / 最坏 1,000；熔断未触。

## 2. 事故与预防（必须继承）

1. **P16 base_arm 污染事故**：P16 P2 臂构建经 symlink 写穿 `runs_p14/p1/arms/
   combination`（294 文件/33 实例，2026-12-26 23:29–00:46）；`runs_p16/base_arm`
   同源受害。恢复：`runs_p17/p0/off_arm_repaired`（全树 0 symlink）；源目录不改写为
   事故证据；P14/P15/P16 封存数值/判定不追溯改判；P16 P2 数字源头污染不确定性记已
   知限制、不重开。勘误 `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`。
2. **预防**：`copy_run_hardlink` 解引用物化新 inode；所有臂根独立物化禁 symlink
   （含共享别名）；构建前无 symlink 校验 + 构建后源 digest 未变断言（write into
   arm builders + clean audit）；`arm_build_symlink_guard` checklist 条目；回归单测
   `test_phase17_copy_guard.py`。
3. **P1 arm-builder 缺陷教训**：机制臂构建必须保持「机制只改变单一变量」——下游
   测量精修链不可被绕过（v1 raw 盒覆盖导致 −10 Obj 伪劣化）；v2 delta-transplant
   近似已披露；后续机制臂优先复用原下游链单入口。
4. **P3b 防灌水检测器**：stale visual prune、隐藏壳严格包含+相对参考、参考统计前置
   （0cbaaa7，单测 `test_phase17_p3b_guards.py` 4 passed）；caveat：隐藏壳 AABB
   启发式可能保守，逐对象审计 `runs_p17/p3b/anti_inflation_audit.json`。

## 3. Phase 18 双建议（机读 `runs_p17/p5/phase18_recommendations.json`）

| 分支 | 触发条件 | P17 后状态 | 建议 | 资源估算 |
| :--- | :--- | :---: | :--- | :--- |
| 继续 | ≥1 机制采纳且组合臂净增 ≥+5 对象（≥0.4000）且护栏过 | **未触发** | 不建议同底座继续 | 典型 ~500 / 最坏 ≤1,000 receipts（含可选模型 A/B 另计 300–600） |
| **封存** | 全部回退或净增 ≤+2（≤0.3667） | **已触发** | **建议以 Phase 17 终态归档封存**；若再攻须换底座（感知/生成范式、对象级重作者）而非再加机制 | 0 模型调用 |

## 4. 终评、D1、合并证据

- 终评 `runs_p17/final_gate.json`：F1/F2a/F2b/F3 未达如实、F4 过；archive_checklist
  25/25（含 `arm_build_symlink_guard`、`clean_sixth_check`、`p3b_geometry_anti_inflation`
  已记录语义）。
- 最终 D1：`docs/phase17/p0_d1.md` §最终 D1（worktree@`0cbaaa7`，`p17-d1-final`
  rc=0 3535.6 s；run1/run2 各 **827 passed / 30 skipped / 0 failed**，benchmark
  30/30、scenes 5/5、objects 20/20（physics 10/20）；`regression_p17/final/
  comparison.json` **ok=true**；最终工作树单测 831 passed 含 P3b 检测器单测 4 条）。
- 冻结校验：`docs/phase17/freeze_verify.json` ok=true，9 文件，n_amended=4（#1 事故
  恢复/收紧 + #2 语义澄清；无阈值放宽）。
- 用户批准合并（设计终审通过后转呈，2026-12-27）→ `phase17` → `main` `--no-ff`
  merge commit **`5b285d3`**（author GimpelZhang）；推送 `origin/main`
  （`17cf7de..5b285d3`）+ `origin/phase17` 成功。
- 遗留（非档线）：P16 P2 源头污染不确定性（已知限制）；P14 combination 保持污染现状
  （用户裁定只披露）；P17 四机制代码保留默认关供后续参考；真实域 v11 沿用。
