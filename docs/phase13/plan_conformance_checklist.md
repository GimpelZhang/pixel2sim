# Phase 13 计划一致性检查清单（P0 模板，随任务交付逐项填写）

目的：落实 Phase 13 计划 §4「计划一致性义务（硬）」，防止按旧版计划执行或门禁/文档
与计划漂移。

- 计划：`~/robot/pixel2sim_phase13_plan.md`（v2）
- 计划 sha256：`0104468a2c70fecaeab1f8bf1103ae143fae1be502dd04d1b7ae5e517c652720`
- 计划 mtime：`2026-12-25 18:09:58 +0800`
- worker 启动时间：`2026-12-25T18:04:56+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase13_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间：启动 18:04:56；计划在 worker 启动后
      18:09:58 经设计侧修订（判定列规则、F1⑤ OCD 双条件、F2 lighting 基线口径），P0
      冻结采用修订后版本（sha256 `0104468a…`）；偏差已入档，交付前复验。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4 下表）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p13.yaml` +
      `docs/phase13/protocol.md` §1–§2）。
- [x] 门禁未额外增加/遗漏硬条件：F1①–⑥、F2①–⑤、F3①–⑤、F4（条件，CP0 已批准）、F5 全部
      落入 `gate_p13.yaml`；HB / executability / 边界四维 / 裸规划列作披露（非硬门禁，
      已在 protocol/gate 注明来源与判定影响）。
- [x] CP0 预算/交付物与 `gate_p13.yaml::budget` 一致（典型 832 / 最坏 1700；receipts
      口径；熔断条件一致）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 硬/软 | gate_p13.yaml 字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- | :--- |
| F1① Obj@25% ≥0.42 / ≥0.50（全量列） | 硬/软 | `F1.gates.obj_at_25` | P1 | `tools/phase13/entity_eval.py` |
| F1② 固定分母覆盖 ≥60% | 硬 | `F1.gates.closed_coverage_fixed_denominator_percent` | P1 | 同上 + `gt_composites_frozen.json` |
| F1③ 测量份额 ≤0.65 | 硬 | `F1.gates.measurement_residual_share` | P1 | 同上 |
| F1④ Pair ≥0.12；邻接 ≤8cm 且降≥50% | 硬双条件 | `F1.gates.pair_at_10cm`、`F1.gates.adjacency_pair_offset_median_m` | P1 | 同上 |
| F1⑤ OCD ≤55cm（全量）且同集不劣于 80.25 | 硬双条件 | `F1.gates.ocd_cm` | P1 | 同上 |
| F1⑥ 实体合并/分裂/语义分配上线（CP1 从严：split 须物化） | 硬 | `F1.gates.entity_reconstruction_online`（含 `split_materialized`） | P1 | `entity_merge.py`/`semantic_assign.py` + 单测 + 迁移矩阵 + 日志 + 归因表；split 未物化 → 未达 |
| F1 桥表预注册 | 硬 | `F1.bridge_table_required` | P0 | `docs/phase13/bridge_table.md` |
| F2① 清洁 Scene DINOv3 ≥0.65 | 硬 | `F2.gates.scene_dinov3` | P2 | `tools/phase13/texture_prior_eval.py` |
| F2② 合成 ΔE ≤20 | 硬 | `F2.gates.material_delta_e_synth` | P2 | 同上 |
| F2③ lighting 全场景过（同臂） | 硬 | `F2.gates.lighting_boundary_all_scenes_passed` + `same_arm_rule` | P2 | 同上 |
| F2④ 材质先验库 | 硬 | `F2.gates.texture_prior_library` | P2 | `src/p2s/appearance/texture_prior.py` + 拟合报告 |
| F2⑤ 纹理四查 + RSI 部件/覆盖不回退 | 硬 | `F2.gates.clean_render_audit_four_check`、`F2.gates.rsi_parts_non_regression` | P2 | `clean_render_audit.py` + 单测 |
| F3① YCB C5 ≥3/5（双基线净增益） | 硬 | `F3.ycb_c5` + `dual_baseline` | P3 | `tools/phase13/real_v9_eval.py` |
| F3② lighting 全场景过 | 硬 | `F3.lighting_boundary` | P3 | 同上 |
| F3③ 材质 ΔE ≤28 | 硬 | `F3.material_delta_e` | P3 | 同上 |
| F3④ 规划三列（管线/冷启动/裸） | 硬 | `F3.plan_stability` | P3 | `tools/phase13/cold_start_plan_eval.py` |
| F3⑤ OBB 信任门控 | 硬 | `F3.obb_trust_gate` | P3 | `src/p2s/scene/obb_gate.py` + 单测 + 矩阵 |
| F4 感知双臂诊断（已批准） | 硬 | `F4.gates.diagnostic_completed_and_documented` | P4 | `tools/phase13/ceiling_arm_eval.py` + `docs/phase13/perception_ceiling.md` |
| F5 终评/收官 v3/合并封存 | 硬 | `F5.completion_checks` | P5 | `tools/phase13/closeout.py` |

## 3. §6 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `src/p2s/scene/entity_merge.py`、`src/p2s/measurement/semantic_assign.py` | P1 | 已完成（单测 7；F1⑥ CP1 从严未达） |
| `src/p2s/appearance/texture_prior.py`、`src/p2s/dsl/textures_v2.py` | P2 | 已完成（单测 6；F2 ①⑤ 过） |
| `src/p2s/scene/obb_gate.py`、`src/p2s/scene/collision_solve.py`、`src/p2s/agents/plan_spacing.py` | P3 | 已完成（单测 11；C5 3/5） |
| `src/p2s/appearance/real_photometric.py` | P3 | 已完成 |
| `tools/phase13/{entity_eval,texture_prior_eval,texture_v2_eval,real_v9_eval,ceiling_arm_eval,cold_start_plan_eval}.py` | 各任务 | 已完成 |
| `configs/gate_p13.yaml`、`docs/phase13/protocol.md`、`docs/phase13/p0_freeze.json` 等 9 文件冻结 | P0 | 已完成 |

## 4. 交付前（P5）

- [x] `tools/phase13/verify_freeze.py` ok（9 文件，修订写入 amendments 且有理由：
      CP1 F1⑥ 从严收紧 gate/final_gate/collect/protocol/单测；checklist 交付状态）
- [x] 重新跑 `collect_gate_inputs.py` + `final_gate.py`，逐条核对 FAIL/PASS 理由
      （F1 未达/F2 未达/F3 未达/F4 过/F5 合并后过，均如实）
- [x] 偏差审计附录（计划修订重快照、P1 split 未物化、P2 留出未达、P3 缓存复用、
      P4 oracle 感知上界臂、CP1/CP2 确认：`docs/phase13/acceptance_report.md §7`）
- [x] 用户批准后合并/推送；台账机读项全勾选；watchdog `state=done`

## 5. 交付状态摘要（P5）

- F1 硬未达（①–⑥ 均未达，⑥ CP1 从严）；F2 硬未达（①⑤ 过）；F3 硬未达（①②④⑤
  过，③ 未达；C5 3/5 里程碑）；F4 过；F5 完成（D1/冻结/一致性/合并）。
- 收官评估 v3：未达论文基线档（全量 Obj 0.3333<0.42；DINOv3 0.6605≥0.65）。
- 预算实际 10 receipts（典型 832 / 最坏 ≤1,700）。
