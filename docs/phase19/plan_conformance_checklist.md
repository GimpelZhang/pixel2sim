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
- [x] P0 amendments A1–A6 记录（before/after hash + re-freeze verify ok，5 frozen + 8 attached amended）。
- [x] P0 9 文件冻结（`docs/phase19/p0_freeze.json`；verify ok）。
- [x] off 臂复现校验（`runs_p19/p0/off_arm_reproduction.json`）通过（9 指标 delta=0、DINO delta=0）。
- [x] P0 D1 基线两次 compare ok（worktree@`b5ca3ff`；842 passed/30 skipped/0 failed ×2）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 门禁字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- |
| F1① 每场景 1 次规划调用 + schema + 回退 | F1.prereg.prompt_schema | P1 | `src/p2s/perception/prompt_regen.py`、`runs_p19/p1/plan_regen/*.json` |
| F1② 掩码三门 + 召回门 v2 | F1.prereg.mask_quality_gates | P1 | `tools/phase19/mask_gates.py`、`runs_p19/p1/mask_quality_gates.json` |
| F1③ 两态 + 五项护栏 | F1.gates.two_state / guardrail | P1 | `runs_p19/p1/prompt_regen_summary.json` |
| F1④ 预注册 §4 | F1.prereg | P0 | `runs_p19/p0/bridge_table.json` |
| F2① 单一分派点 trust→simple_box / 非 trust→原链 | F2.prereg.dispatch_point | P2 | `src/p2s/measurement/evidence_adaptive.py` |
| F2② 两态+护栏（off=base，P1 被拒回退组合） | F2.gates | P2 | `runs_p19/p2/evidence_adaptive_summary.json` |
| F2③ 误判率两向 ≤20% | F2.prereg.misjudgment_rate | P2 | 同上（fp 0.490 / fn 0.600 FAIL） |
| F3 条件触发/零可见点/先验/防灌水四断言 | F3.prereg | P3 | `src/p2s/measurement/residual_completion.py`、`runs_p19/p3/residual_completion_summary.json`（triggered=false） |
| F4 交付臂+真实域+D1+archive_checklist 34/34+v9+双建议+批准合并 | F4 | P4/P5 | `tools/phase19/final_gate.py` |

## 3. §7 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `tools/phase18/{gap_budget,mask_clean_probe,arm2_identity_check}.py` | P0 | 完成（commit `520885d`，哈希入 freeze） |
| `tools/phase19/{clean_chain,arm2_decomposition,bleed_pairs,prompt_audit,prompt_sensitivity,cleaning_baselines}.py` | P0 | 完成 |
| `tools/phase19/{mask_gates,prompt_regen_arm,evidence_adaptive_arm,residual_completion_arm,no_plan_link_rows,p1_subset_decomposition,delivery_arm,final_gate,collect_gate_inputs,verify_freeze,p0_freeze,p0_baseline,amend_p0_freeze,clean_render_audit,closeout_p5}.py` | P0–P5 | 完成 |
| `tools/phase19/off_arm_repro.py` | P0 | 完成（exact pass） |
| `src/p2s/perception/prompt_regen.py` | P1 | 完成（经 token 规则修正/validation retry/N 口径修正） |
| `src/p2s/measurement/evidence_adaptive.py` | P2 | 完成（含 A5 consistency 同步修正） |
| `src/p2s/measurement/residual_completion.py` | P3 | 完成（条件未触发，未运行机制） |
| `configs/gate_p19.yaml`、`docs/phase19/{protocol,bridge_table,specs}.md`、`docs/phase19/p0_freeze.json` | P0 冻结 | 完成（A1–A6 amendments，verify ok） |
| `src/p2s/mcp_server/backend.py`、`src/p2s/measurement/recheck.py` | P1 loader 接入 | 完成 |
| `tests/unit/{perception/test_phase19_prompt_regen,measurement/test_phase19_evidence_adaptive,measurement/test_phase19_mask_consistency,metrics/test_phase19_gate}.py` | P0–P2 单测 | 完成（19+ 单测通过；D1 842 passed） |

## 4. 交付前（P5）

- [x] 终评 F1–F4（F1/F2/F3 未达如实，F4 除合并项外全过）。
- [x] archive_checklist 34/34（D1 最终后；合并项）。
- [x] 收官 v9（`docs/phase19/closeout_assessment_v9.md`）、验收报告、Phase 20 handoff。
- [x] Phase 20 双建议：archive 触发（`runs_p19/p5/phase20_recommendations.json`）。
- [x] 用户批准合并、merge main（merge commit `6b5d10f`）、推送 origin（main + phase19）、closeout_summary merged 回填。
- [x] 计划偏差与外溢记录（§5）。

## 5. 偏差与外溢记录

1. P0-5 探针措辞迭代：示例字面串零响应 → 可响应短措辞（in-sample schema 验证，非 P1
   提示集；设计确认）；probe pair 3 对+对照 1 对。
2. `arm2_decomposition` no_plan_link 31/70 定性真实规划/映射覆盖缺口（非 linkage 记账）；
   掩码杠杆作用面 39；三分列 39/14/31。
3. P0 amendments：A1 召回门 v2；A2 措辞规则 v2；A3 清洗封存（至多+5；cross_view_vote
   负结果；neighbor_mask_subtract 后处理候选）；A4 三分列；A5 跨视图一致率仪器勘正
   （遮挡感知精确率，阈值不变；eligible GT 分母；P0-5/CP0b 零调用重算）；A6 P1 披露口径
   （raw_orig 锚点修正 0.761m、size-shift 分层、direction sanity、应用保真度）。
4. CP0b attempt1 FAIL（措辞短横线复合词/无主名词零响应）→ 实现修正（模板 v2/主名词封闭表/
   禁短横线/校验自动重试 1 次/N 口径修正）+ 一次性复测 PASS（pass_bleed 0.600，69.42s）；
   attempt1 归档 `runs_p19/p1/archive_attempt1/`。
5. P1 全量：planning calls 11（layout04/08 各 validation retry 1；预算 worst 27 内）；
   未采纳（guardrail 4 项拒 + 三门/召回门全败）；A6 披露（size_shift 42、direction
   sanity 0.341 预警、部分生效 38.7%）；子集分解（4 全 regen Δ0 / 8 零 regen control /
   79 mixed）。
6. CP1 裁定 P2 off=base（P1 被拒回退组合；P1+P2 组合臂跳过）；P2 trust 49 vs 设计独立
   预测 47 已披露（运行期 evidence/depth+cameras+凸包 vs GT depth/views 近似）；
   misjudgment 定义 mapped GT n=56。
7. P2 未采纳（误判率 fp 0.490/fn 0.600 + 护栏 3 项拒 + Obj −9）；P3 条件未触发不运行
   （触发式不改）；交付臂=base；真实域 v11 沿用免重跑；Phase 20 archive。
8. P0 冻结后 A5/A6 修订走 amendments（before/after 哈希 + verify ok；无阈值放宽）。

## 6. 交付记录（P5）

- P0：五诊断/清洗封存/探针/冻结（9+25）/off-repro exact/D1 基线 ok/CP0 A/CP0b retest PASS。
- P1：F1 机制未达+已实现未采纳（三门/召回全败，护栏 4 项拒；Obj −13）。
- P2：F2 机制未达+已实现未采纳（误判率双向失败，护栏 3 项拒；Obj −9）。
- P3：条件未触发如实记（triggered=false）。
- P4：采纳 ∅，交付臂=base；delivery_arm_changed=false；真实域 v11 不回归 passed。
- P5：final_gate F1/F2/F3 false 如实、F4 归档级 PASS；archive_checklist 34/34；budget receipts 11；
  clean 六查 passed；arm symlink guard passed；negative index 20 条 linked；收官 v9；
  Phase 20 archive 触发；D1 最终见 `docs/phase19/p0_d1.md`；合并 merge commit `6b5d10f`
  （2026-12-28），17 机制全拒（P15–P19）。
