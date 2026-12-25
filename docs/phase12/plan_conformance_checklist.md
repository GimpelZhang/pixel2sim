# Phase 12 计划一致性检查清单（P0 模板，随任务交付逐项填写）

目的：落实 Phase 12 计划 §4「计划一致性义务（硬）」与
`docs/plan_conformance_checklist.md` 的通用流程要求，防止按旧版计划执行或
门禁/文档与计划漂移。

- 计划：`~/robot/pixel2sim_phase12_plan.md`（v2）
- 计划 sha256：`0963d7f79db667dd049165dbc243c52695ccf0261929893838a0c4472b926741`
- 计划 mtime：`2026-12-25 10:47:44 +0800`
- worker 启动时间：`2026-12-25T10:50:30+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase12_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间：mtime 10:47:44；启动 10:50:30；
      开工后未修改（交付前复验）。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4 下表）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p12.yaml` +
      `docs/phase12/protocol.md` §1–§2）。
- [x] 门禁未额外增加/遗漏硬条件：F1①–④、F2①–⑤、F3①–④、F4①–④、F5①–③、F6 全部落入
      `gate_p12.yaml`；P11 继承的 executability / 边界四维 / HB 仅作诊断披露（非硬
      门禁），已在 protocol/gate 注明来源与判定影响；F1 附加项（残差前后对照/先验纯度/
      因果消融）按计划 §4、P1 步骤与 F1 任务要求入硬门禁。
- [x] CP0 预算/交付物与 `gate_p12.yaml::budget` 一致（典型 532 / 最坏 1500；receipts
      口径；熔断条件一致）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 硬/软 | gate_p12.yaml 字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- | :--- |
| F1① 份额 ≤65% | 硬 | `F1.gates.measurement_residual_share.hard_max` | P1 | `tools/phase12/prior_scale_eval.py` |
| F1② Obj ≥0.42 / ≥0.50 | 硬/软 | `F1.gates.obj_at_25` | P1→P2 | 同上 + `obb_eval.py` |
| F1③ OCD ≤55 / ≤25 | 硬/软 | `F1.gates.ocd_cm` | P1→P2 | 同上 |
| F1④ OBB 补课 | 硬 | `F1.gates.obb_fit` | P2 | `src/p2s/measurement/obb_fit.py` + 单测 + 贡献表 |
| F1 因果/纯度/前后对照 | 硬 | `F1.causal_ablation_*` / `prior_purity_*` / `residual_before_after_required` | P1 | `docs/phase12/prior_scale.md` |
| F2① DINOv3 ≥0.65 | 硬 | `F2.gates.scene_dinov3` | P3 | `tools/phase12/parts_textures_eval.py` |
| F2② ΔE ≤20 | 硬 | `F2.gates.material_delta_e_synth` | P3 | 同上 |
| F2③ ≥8/9 场景 RSI 部件 | 硬 | `F2.gates.parts_scenes_with_rsi` | P3 | `src/p2s/scene/parts_enrich.py` |
| F2④ 覆盖 ≥60% | 硬 | `F2.gates.closed_coverage_fixed_denominator_percent` | P3 步骤 4 | `coverage_rule_disclosure_recorded` |
| F2⑤ 纹理三查 9/9 | 硬 | `F2.gates.clean_render_audit.*` | P3 | `tools/phase9/clean_render_audit.py` |
| F3① Pair ≥0.12 | 硬 | `F3.gates.pair_at_10cm` | P4 | `tools/phase12/layout_v2_eval.py` |
| F3② 邻接 ≤8cm 且降≥50% | 硬双条件 | `F3.gates.adjacency_pair_offset_median_m` | P4 | 同上（同集 58 对） |
| F3③ copypose 完整实现 | 硬 | `F3.gates.copypose_rules` | P4 | `src/p2s/scene/copypose_full.py` + 单测 + 日志 |
| F3④ 防取舍 | 硬 | `F3.gates.guardrail_no_tradeoff` | P4 | 同上 |
| F4① C5 ≥3/5 | 硬 | `F4.ycb_c5.hard_min` | P5 | `tools/phase12/real_v8_eval.py` |
| F4② lighting 全场景过 | 硬 | `F4.lighting_boundary.per_scene_all_pass` | P5 | 同上 |
| F4③ ΔE ≤28 | 硬 | `F4.material_delta_e.hard_max` | P5 | 同上 |
| F4④ 规划双列 | 硬 | `F4.plan_stability.*` | P5 | 同上 |
| F5① 仪器归档 | 硬 | `F5.instrument_archive` | P6 | `docs/phase12/instrument_benchmark.md` |
| F5② PartNet 77 | 硬 | `F5.partnet_77` | P6 | `tools/phase12/partnet77_eval.py` |
| F5③ range_oven 闭环 | 硬 | `F5.range_oven` | P6 | `tools/phase12/range_oven_eval.py` |
| F6 终评/对账/收官/合并 | 硬 | `F6.*` | P7 | `tools/phase12/closeout.py` |

## 3. §6 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `src/p2s/measurement/prior_calibration.py`、`scale_refit.py` | P1 | 已完成 |
| `src/p2s/measurement/obb_fit.py` | P2 | 已完成 |
| `src/p2s/dsl/textures.py`、`src/p2s/scene/parts_enrich.py` | P3 | 已完成 |
| `tools/phase9/clean_render_audit.py` | P3 | 已完成（三查） |
| `src/p2s/scene/copypose_full.py` | P4 | 已完成 |
| `tools/phase12/{prior_scale,obb,parts_textures,layout_v2,real_v8,partnet77,range_oven}_eval.py` | P1–P6 | 已完成 |
| `configs/gate_p12.yaml`、`docs/phase12/protocol.md`、`docs/phase12/plan_conformance_checklist.md` | P0 | 已完成（冻结） |

## 4. 交付前（P7）

- [x] `tools/phase12/verify_freeze.py` ok（9 文件，1 修订写入 amendments 且有理由）
- [x] 重新跑 `collect_gate_inputs.py` + `final_gate.py`，逐条核对 FAIL/PASS 理由
  （F1–F4 硬未达如实、F5 过、F6 合并后过）
- [x] 偏差审计附录（计划 mtime vs 启动、偏差清单、影响、补正 commit：
  `docs/phase12/acceptance_report.md §7.1`）
- [x] 用户批准后才合并/推送（2026-12-25 用户批准「批准合并并推送」）；台账机读项
  全勾选；watchdog `state=done`

## 5. D1 义务范围声明（P0 机制化，对应计划 §3.2 逐任务 D1 缺跑裁定）

- **D1 义务范围**：本阶段 D1 义务 = ① P0 基线 D1（`regression_p12/baseline`，两跑 +
  compare）；② 各实现分支集成到 `phase12` 后的集成 D1 一次（终态前的干净验证）；
  ③ 终态 D1（`regression_p12/final`，两跑 + compare，空闲机器、冻结最终提交）。
- **逐任务 D1**：按 Phase 11 审计判读可接受性裁定，逐任务 D1 不作为单独义务；其保护
  意图由上述终态 D1 承担（全量单测 + benchmark + scenes + objects 四层回归）。
- 本声明随 P0 冻结清单修订记录：`docs/phase12/p0_freeze.json::amendments`
  （原哈希保留）。
