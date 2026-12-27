# Phase 19 计划一致性检查清单（P0 模板，随任务交付逐项填写）

- 计划：`~/robot/pixel2sim_phase19_plan.md`（v2）
- 计划 sha256：`b7fc7c36d73744258d6c8004cb4665bdb7e846a0849fcdbae061985a80f49ac2`
- 计划 mtime：`2026-12-27 21:25:23 +0800`
- worker 启动时间：`2026-12-27T21:34:18+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase19_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间；P0 冻结采用该版本。
- [x] 三份 P18 脚本先提交入库（commit `520885d`）；`arm2_identity_check.json` 补齐。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p19.yaml` + `docs/phase19/protocol.md` + `docs/phase19/specs.md`）。
- [x] P0 五诊断+清洗扩基线+本地 SAM3 探针：`runs_p19/p0/{clean_chain,arm2_decomposition,bleed_pairs,prompt_audit,prompt_sensitivity,cleaning_baselines}.json`。
- [x] CP0 三分支判定：分支 A（`runs_p19/p0/cp0_decision.json`，设计复核通过）。
- [x] P0 amendments A1–A4 记录（before/after hash + re-freeze verify）。
- [x] P0 9 文件冻结（`docs/phase19/p0_freeze.json`；verify ok）。
- [ ] off 臂复现校验（`runs_p19/p0/off_arm_reproduction.json`）通过。（已 exact pass，待随冻结更新）
- [ ] P0 D1 基线两次 compare ok。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 门禁字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- |
| F1① 每场景 1 次规划调用 + schema + 回退 | F1.prereg.prompt_schema | P1 | `src/p2s/perception/prompt_regen.py`、`runs_p19/p1/plan_regen/*.json` |
| F1② 掩码三门 + 召回门 v2 | F1.prereg.mask_quality_gates | P1 | `tools/phase19/mask_gates.py`、`runs_p19/p1/mask_quality_gates.json` |
| F1③ 两态 + 五项护栏 | F1.gates.two_state / guardrail | P1 | `runs_p19/p1/prompt_regen_summary.json` |
| F1④ 预注册 §4 | F1.prereg | P0 | `runs_p19/p0/bridge_table.json` |
| F2① 单一分派点 trust→simple_box / 非 trust→原链 | F2.prereg.dispatch_point | P2 | `src/p2s/measurement/evidence_adaptive.py` |
| F2② 两态+护栏 | F2.gates | P2 | `runs_p19/p2/evidence_adaptive_summary.json` |
| F2③ 误判率两向 ≤20% | F2.prereg.misjudgment_rate | P2 | 同上 |
| F3 条件触发/零可见点/先验/防灌水四断言 | F3.prereg | P3 | `src/p2s/measurement/residual_completion.py` |
| F4 交付臂+真实域+D1+archive_checklist 34/34+v9+双建议+批准合并 | F4 | P4/P5 | `tools/phase19/final_gate.py` |

## 3. §7 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `tools/phase18/{gap_budget,mask_clean_probe,arm2_identity_check}.py` | P0 | 完成（commit `520885d`，哈希入 freeze） |
| `tools/phase19/{clean_chain,arm2_decomposition,bleed_pairs,prompt_audit,prompt_sensitivity,cleaning_baselines}.py` | P0 | 完成 |
| `tools/phase19/{mask_gates,prompt_regen_arm,evidence_adaptive_arm,no_plan_link_rows}.py` | P1/P2 | 进行中 |
| `src/p2s/perception/prompt_regen.py` | P1 | 已实现 |
| `src/p2s/measurement/evidence_adaptive.py` | P2 | 已实现 |
| `src/p2s/measurement/residual_completion.py` | P3 | 待实现（条件） |
| `configs/gate_p19.yaml`、`docs/phase19/{protocol,bridge_table,specs}.md`、`docs/phase19/p0_freeze.json` | P0 冻结 | 完成（amendments A1–A4 待重冻结） |

## 4. 交付前（P5）

- [ ] 终评 F1–F4、archive_checklist 34/34、收官 v9、Phase 20 双建议、用户批准合并。
- [ ] 计划偏差与外溢记录（§5）。

## 5. 偏差与外溢记录

1. P0-5 探针措辞迭代（示例字面串零响应 → 按原则选可响应短措辞；in-sample schema 验证，
   非 P1 提示集）——设计裁定入档。
2. `arm2_decomposition` no_plan_link 31/70 判定为真实规划覆盖缺口（非 clean-linkage 记账）；
   掩码杠杆作用面 39。
3. P0 amendments A1 召回门 v2 / A2 措辞规则 v2 / A3 清洗封存 / A4 三分列口径。
4. `arm2_decomposition` 初始实现把同 GT 共享映射对从 bleed_pairs 排除；按 specs 字面定义
   （不排除同 GT 映射对，shared_gt_mapping 标记）修正后 bleed pairs 13→20（layout05 8→10）。

## 6. 交付记录（P5）

（待填）
