# Phase 18 计划一致性检查清单（P0 模板，随任务交付逐项填写）

- 计划：`~/robot/pixel2sim_phase18_plan.md`（v2）
- 计划 sha256：`1e12526b1f079663bf9b8d00f0a3cac237e8df9bc86ef6b387299b64e965c7fb`
- 计划 mtime：`2026-12-27 16:00:41 +0800`
- worker 启动时间：`2026-12-27T15:33:24+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase18_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间；P0 冻结采用该版本。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p18.yaml` + `docs/phase18/protocol.md`）。
- [x] P0 9 文件冻结（`docs/phase18/p0_freeze.json`；verify ok）。
- [x] P0 三诊断（extent_attribution / three_way_error / oracle_arm_audit）。
- [x] CP0b 原型门 + 诊断 A/B + 一次性复测；聚合 fail 如实入档。
- [x] off 臂复现校验（`runs_p18/p0/off_arm_reproduction.json`）通过。
- [x] P0 D1 基线两次 compare ok（attempt1 tire_inflator 漂移留痕；attempt2 ok）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 门禁字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- |
| F1① 方法规格（TSDF/对齐/网格化/可见性权重/补全/相机微校正） | F1.gates.implementation | P1 | `src/p2s/perception/instance_fusion.py` |
| F1② 覆盖率双硬门 A≥0.70 B≥0.60 | F1.gates.positive_gates.coverage_a/coverage_b | P1 | `runs_p18/p1/geometry_reconstruction_summary.json` |
| F1③ 重投影深度残差中位 ≤5 cm | F1.gates.positive_gates.reprojection_depth_residual_median_m | P1 | 同上 |
| F1④ 补全占比 ≤35%/对象 | F1.gates.positive_gates.completion_fraction_per_object | P1 | 同上 |
| F1⑤ 两态+护栏+六项 delta | F1.gates.two_state/honest_reporting | P1 | `runs_p18/p1/*` |
| F2① 事实取自几何+来源一致性审计 | F2.gates.implementation | P2 | `src/p2s/measurement/facts_from_geometry.py` |
| F2② 交付链条件修独立两态（22 对象触发） | F2.prereg.delivery_chain_conditional_repair | P2 | `runs_p18/p2/delivery_chain_repair_summary.json` |
| F2③ 两态+护栏 | F2.gates.two_state | P2 | `runs_p18/p2/facts_from_geometry_summary.json` |
| F3① 程序对几何拟合+Blender parity | F3.prereg.parity | P3 | `src/p2s/dsl/program_from_geometry.py` |
| F3② 防灌水四断言 | F3.prereg.anti_inflation | P3 | `runs_p18/p3/program_from_geometry_summary.json` |
| F3③ 两态+护栏 | F3.gates.two_state | P3 | 同上 |
| F4 交付臂+真实域+不回归+D1+archive_checklist 32/32+v8+双建议+批准合并 | F4 | P4/P5 | `tools/phase18/final_gate.py` |

## 3. §7 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `tools/phase18/{extent_attribution,three_way_error,oracle_arm_audit}.py` | P0 | 完成（P0 三诊断；分支 A；敏感性三行） |
| `tools/phase18/{prototype_gate,cp0b_retest,depth_consistency_census,prototype_ab_gap}.py` | P0 | 完成（CP0b 聚合 fail 如实；诊断 A/B；一次性复测） |
| `tools/phase18/{p0_baseline,p0_freeze,verify_freeze,off_arm_repro,clean_render_audit,final_gate,collect_gate_inputs}.py` | P0/P5 | 进行中/完成 |
| `src/p2s/perception/instance_fusion.py` | P1 | 已实现（≥5% 连通域修正） |
| `src/p2s/measurement/facts_from_geometry.py` | P2 | 待实现 |
| `src/p2s/dsl/program_from_geometry.py` | P3 | 待实现 |
| `docs/phase13/perception_ceiling.md`（只读注记） | P0 | 完成（措辞更正，不改判） |
| `configs/gate_p18.yaml`、`docs/phase18/{protocol,bridge_table,specs}.md`、`docs/phase18/p0_freeze.json` | P0 冻结 | 完成/待 verify |

## 4. 交付前（P5）

- [x] 三诊断、桥表、P1/P2/P3 两态、防灌水、D1、收官 v8、合并（用户批准 2026-12-27；`phase18` → `main` --no-ff merge `ede0f95`，推送 origin/main + origin/phase18）。
- [ ] 计划偏差与外溢记录（§5）。

## 5. 偏差与外溢记录

1. CP0b 聚合未过如实入档；诊断 A/B 后设计裁定：分层全量（可行层 7/9，不可行层
   layout03/08 fallback 保留原测量单列）+ ≥5% 连通域 bug 修正 + 一次性复测 +
   补全判别闭环。

## 6. 交付记录（P5）

- P0 三诊断/桥表/敏感性三行/注记/冻结（verify ok, n_amended=2）/off-repro exact/D1 基线：完成。
- CP0b：聚合 fail 如实；诊断 A/B；≥5% 连通域 bug 修正；一次性复测字面通过（A 0.568/残差 7.38 cm/墙钟 50.5 s）；
  补全 harmful（+1.05 cm，11/14）→ observed-only（cap=0）路径（设计批准）；补全线封存。
- P1/P2/P3 分层两态完成（可行层 7/9，不可行层 fallback 原测量单列）；全部护栏拒 / F1 正向门未达如实。
- 映射分解：匹配 1.01 m / 错配 1.12 m → 掩码质量/感知（`runs_p18/p0/attribution_disambiguation.json`）。
- 收官 v8、验收报告、Phase 19 双建议（archive 触发）、负结果 6 条、预算 receipts 0、clean 六查与
  arm_build_symlink_guard 全过。
