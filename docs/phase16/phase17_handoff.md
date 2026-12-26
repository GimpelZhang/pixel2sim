# Phase 16 → Phase 17 交接

- 阶段：Phase 16（分支 `phase16`，自 `main@0f17c34` 拉出；计划 sha256
  `6bf5583e9bd9338927fde9b9b3c0cc1269f8bf853dc40e421e7ae4e3fabfb5a1`）；
  收官日期 2026-12-26/27。
- 文档：`docs/phase16/{protocol,bridge_table,specs,camera_correction,fit_chain,
  issue_discovery,measurement_modes,acceptance_report,closeout_assessment_v6,
  phase17_handoff,plan_conformance_checklist,p0_d1}.md`；冻结
  `docs/phase16/{p0_freeze,freeze_verify}.json`。
- 运行根：`/mnt/E/pixel2sim/runs_p16/{base_arm,p0,p1,p2,p3,p4,p5}`；
  回归 `/mnt/E/pixel2sim/regression_p16/{baseline,final}`。

## 1. 本阶段关键结论（诚实版）

- **总体判定：未达论文基线档**（Obj 0.3444 <0.42；DINO 0.6613692 ≥0.65 过）。
  F1/F2/F3 机制层**全部未达如实**（四机制实现并两态实测，全部被五项护栏拒绝
  →「已实现未采纳」）；F4 归档级收官（真实域不回归、D1 全绿、archive_checklist
  全过、用户批准合并）。交付臂 = 组合 P15 终态基臂（无 P16 改动）。
- **四机制实测**（Δ vs 两态基线）：P1 相机校正 ΔObj −0.0444 / OCD +6.37 /
  DINO −0.0046（已实现未采纳）；P2 拟合链 ΔObj −0.0111 / Pair −0.0038 /
  覆盖 −0.051pp / OCD −0.274 / DINO +0.0013（已实现未采纳）；P3 问题发现
  ΔObj 0 / 覆盖 −0.180pp / OCD +0.178 / DINO −0.00004（护栏失败含 DINO，已实现未采纳；critic
  authored 2 新对象非 coffee_machine）；P4 测量模式 ΔObj −0.0111 / Pair −0.0101 /
  覆盖 −0.417pp / OCD +4.71（已实现未采纳）。
- **P15 勘误（只读勘正，用户裁定）**：`docs/corrections/2026-12-26-p15-arm-attribution-dinov3.md`
  — P15 F1 `delivered_arm_dinov3`=0.6584620916 系 F2 外观臂族常数（combo_p15
  fresh=0.5654023）；五机制臂护栏 DINO 维度常数钉死假过；F1 判定（未达）不变、
  门槛不动。P16 以组合臂材料化（`runs_p16/base_arm`：combo_p15 几何 + F2
  room/外观层）与 candidate-arm 实测规则修复；双基线语义
  （绝对地板 0.6584620916 不变 + 两态对照基线 off 臂 DINO 0.6613691568）。
- **预算**：实际 receipts **25**（critic 9 + Object Author 16；P1/P2/P4/P5 0）
  ≤ 典型 485 / 最坏 ≤1,000；未触熔断。最终 D1：见 `acceptance_report.md` §6。

## 2. 诚实项/遗留（传递 Phase 17）

1. **档线缺口 0.0756 未闭合**：论文机制补漏轮实测 ΔObj ≤0；P15 结构性不可达
   结论维持；如需再攻，须新范式（对象级重作者 / 测量底座重做 / 语义-光度联合）。
2. **P15 勘误遗留**：F1 几何臂 DINO 维度 P15 记录为假过（已披露不追溯改判）；
   后续阶段一律 candidate-arm 实测（缺失 fail-closed）且两态按 off 臂实测基线。
3. **四机制实现待新范式参考**：P1–P4 代码均已落地默认关（camera correction /
   fitted-facts override / widening / hinge / issue discovery / measurement modes）
   并带单测；当前五项护栏下均拒绝，重启需在新范式下重新预注册上界与判据。
4. **真实域 v11 维持**：C5 4/5（000051 残留）、lighting 5/5、ΔE 37.627>28 未达；
   未重跑（交付臂未变）。
5. **组合基臂 `runs_p16/base_arm`**：若后续阶段使用，须保留其 manifest/清洁五查
   口径（几何 combo_p15 + F2 外观层）。

## 3. Phase 17 双建议（机读：`runs_p16/p5/phase17_recommendations.json`）

| 分支 | 触发条件 | P16 后状态 | 建议 | 资源估算 |
| :--- | :--- | :---: | :--- | :--- |
| 继续 | 新范式（对象级重作者/测量底座/联合范式）预注册上界可达 Obj ≥0.42 | **未触发** | 不建议同范式微调 | 典型 ~500 / 最坏 ≤1,000 receipts |
| 封存 | 档线差距仍在且五天花板 + 论文机制补漏负结果完备 | **已触发** | **建议以 Phase 16 终态归档封存** | 0 模型调用 |

## 4. 补正与偏差记录

见 `docs/phase16/acceptance_report.md` §7（P15 勘误、组合基臂材料化、P1 诊断对齐、
P2 parity 修正、P3 深度对齐/自适应容差/author 导入修复、P4 horizontal_top 一致性、
双基线 amendment、真实域不重跑）与 `runs_p16/p5/execution_deviations.json`。
