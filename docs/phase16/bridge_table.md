# Phase 16 · 机制桥表预注册（P0，设计会话起草；不因后续结果修改）

- 所属：Phase 16 P0（`pixel2sim_phase16_plan.md` §7 P0 ②）；设计判读：`p2s_design`
  （2026-12-26）；执行冻结：`p2s_worker16`（写入 `docs/phase16/bridge_table.md` +
  `runs_p16/p0/bridge_table.json`，并入 `p0_freeze.json` 清单）。
- 基线 = **P15 终值**（commit `0f17c34`，`runs_p15/final_gate.json`）；仪器零切换
  （semantic_v2 + Umeyama）；本表为**预注册**：预期上界与失败判据此后不改。
- 六条协议裁定（`p2s_design` 2026-12-26 回 `p2s_worker16`）中的硬化条款一并冻结
  （见 §5）。

## 1. 档线差距与 Obj 净增分解（P15 终值起算）

- 全量 Obj@25% = **31/90 = 0.344444**；档线 ≥0.42 → 需 **+7 个通过对象**
  （38/90 = 0.422222 ≥ 0.42；37/90 = 0.411111 仍不足）。
- 每对象贡献 1/90 = **0.011111**（9 场景等权，每场景 10 GT 对象）。
- 分解余量（P15 机读）：wrong_assignment 55（交换 29 + 中心 26）、unmeasured 2、
  unplanned 2（layout06/08 `coffee_machine`）、unassigned 0。
- **预注册声明（硬）**：P15 结构性不可达证明（可达上界 0.3444–0.378）在本阶段
  **不追溯改判**；本阶段定位=论文机制补漏（A.2.1/A.2.3/A.3.3），**不承诺达档**。

## 2. 机制-条款-预期贡献（预注册区间与失败判据）

| 机制 | 论文条款 | 现状证据 | 目标指标 | 预期贡献（预注册） | 失败判据 / go-no-go |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **P1 相机校正联合拟合** | A.3.3 场景 lane（per-frame ±2°/±3cm，与 shape/pose 同一 search） | `optimizer/params.py` 无相机参数；相机误差中位 0.35–1.51°、0.018–0.058 m（P8） | Obj / OCD / 份额 | Obj **[0, +4]**（上界=oracle +0.0444=+4 对象；真值必 ≤ oracle）；OCD 预期 −0~−20 cm（oracle 臂 −19.87 cm 为上界参照）；份额 −0~−0.04 | 五项护栏任一劣于 P15 基线 → 回退「已实现未采纳」；or 校正被 parsimony 全退（增量 0）→ 如实记录 |
| **P2 拟合链补全** | A.2.3 每修复轮重拟合；A.2.1 fitted facts 覆盖；A.3.3 加宽+hinge | `_ensure_pose` 见 fit.json 即返回；constants 不物化（`backend.build` 无覆盖路径）；无 widening/hinge | Obj / OCD | Obj **[0, +2]**（上界=拟合消融差 +0.022；论文 fitting 消融 +0.045 为外部参照） | 同上护栏；或 fitted facts 物化后 twin/Blender parity 不过 → 拒绝物化 |
| **P3 问题发现补全** | A.2.3 shape discovery / escapes / camera check | 未实现（无 shape discovery；monitor 仅 2cm/8% 降级） | Obj（unplanned）/ DINOv3 / Layout | Obj **[0, +2]**（unplanned 2 件上限）；DINOv3/Layout 增量**预期 0~小幅**（不预注册数值上界，如实报） | 同上护栏；critic 发现的新对象经测量不成立（视图不支持）→ 不入 plan，记 negative |
| **P4 测量模式补全** | A.2.1 horizontal top / repeated kind 清点 | `measure_mode` 仅 `perceived`；`kind_row` 非全视图清点 | Obj / Pair / 覆盖 | Obj **[0, +2]**（口径=更准的 footprint/count 修正摆放）；Pair/覆盖小幅；**区间为设计估计非实测锚** | 同上护栏；模式降级（确定性校验否决声明）不计失败，记原因 |

**乐观叠加声明（硬，防误读）**：+4 +2 +2 +2 = 上界 +10 对象 → 31+10 = 41/90 = 0.4556；
但各上界**分别**取自不同实验（oracle 臂 / 拟合消融 / unplanned 计数 / 设计估计），
**不可相加**；同对象可能被多机制触及（重复计数）。务实区间 **0.3444–0.42**，
档线 **0.42 仅在乐观边缘**——Phase 15 结论不变，未达如实。

## 3. 两层判定语义（裁定 #2，冻结）

| 层 | 判据 | 语义 |
| :--- | :--- | :--- |
| **机制层**（F1/F2/F3 各项） | 实现完成 + 两态全量列实测 + **五项护栏**（Obj/Pair/覆盖/OCD/DINOv3）均不劣于 P15 基线 | 达 →「过/采纳」；任一劣化 → 回退 +「已实现未采纳」→ 该项**未达如实**。只实现+如实报告≠过 |
| **档线层**（F4） | `F4.closeout_paper_tier_rule` 不变：`obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65` | 预期未达（P15 证明不追溯改判）如实入档；**机制层过 ≠ 档线达** |

- 每机制实际增量（Obj/Pair/OCD/份额/覆盖）必须分列报告，增量 0 也入档。
- 组合交付臂=P1–P4 中通过护栏者的组合；组合臂同样过五项护栏。

## 4. 两态臂载体（裁定 #1，冻结）

- **off 臂** = `runs_p15/p3/arms/combination_p15`（9 场景）；**on 臂** = 该臂副本 +
  机制确定性重跑（P1/P2/P4 零模型调用；P3 critic 0–45 calls 除外）。
- **off 臂复现校验（硬）**：开两态前 off 臂 fresh 复测必须复现 P15 终值
  （比较容差=文档冻结 B8 1e-3；DINOv3 复现基准 0.6584620916108925）。不复现 →
  停下报设计会话（det_guard 诊断路径），**不许静默换基线**。
- 五项护栏基线（硬）：Obj **0.34444444444444444** / Pair **0.05759123805100816** /
  覆盖 **47.912415341920315%** / OCD **79.29250922750487** /
  DINOv3 **0.6584620916108925**（候选臂实测，缺失 fail-closed，debug H1 规则）。

## 5. P0 冻结附录条款（来自六条裁定的硬化项）

1. **hinge 权重表（P2，冻结后不改）**：admission 子句按字面定价进 CEM 目标——
   `mean_iou_gain≥0.002`、`worst_view_drop≤0.02`、`any_view_drop≤0.05`、
   `edge_growth≤2.0`、pose/param 边界各 1 hinge；权重均取 1.0（等权，P0 冻结）；
   运行中不许调权重。
2. **off 臂复现校验**（§4）入 `gate_p16.yaml` 检查项。
3. **P3 新对象主路径=Object Author 真实创作**（mimo-v2.6-pro；≤2 对象；calls 另报
   计入 100 备用，预计 10–20）；measured-box fallback **仅作失败/预算熔断兜底**，
   source 显式标 `measured_box_fallback`，不计「已创作」。
4. **接线前提（P3 escapes/camera check）**：untrusted 视图须真正排除出 copy fit
   与 frame check；escapes 写 issue ledger 带 owner（room）并入修复轮分派。只写
   报告无消费者=「已实现，仅记录」（单列状态，不算采纳）。
5. **P4 声明顺序**：`measure_mode ∈ {object, horizontal_top, repeated_kind}`
   （legacy `perceived`→`object`）规划时声明为主（A.2.1 字面）；确定性几何/实例
   校验可降级不合理声明（降级记原因）；评测适用集=校验后 mode。
6. **P1 约束**：identifiability τ=20px / parsimony 0.002 / admission 同受约束；
   越界校正步=拒收；Umeyama 用运行时最终相机（校正产物=estimated_cameras 修订，
   写 runtime_input 并披露）；报告分列「P1 单独（仅 pose 生效）」「P1+P2
   （constants 物化）」。
7. **P2 约束**：`fitted_facts.json` 仅 harness 写、不改 program.py；`_ensure_pose`
   强制重入仅限修复轮路径；每轮重拟合记 ledger；加宽=A.3.3 字面（2% 端内→区间
   加倍、不跨零、≤3 轮+末轮重定中）。

## 6. 提前停止规则（逐机制）

- **P1**：校正被 parsimony 全退或五项护栏任一劣化 → 回退「已实现未采纳」，不再同类调参。
- **P2**：fitted facts 物化后 parity 不过或护栏劣化 → 拒绝物化回退。
- **P3**：critic 发现的新对象测量不成立 → 不入 plan（negative 记录）；护栏劣化 → 回退。
- **P4**：模式降级不计失败；护栏劣化 → 回退。
- **档线**：若 P1–P4 全采纳后 Obj 仍 <0.42 → F4 如实未达（预期内），收官 v6 +
  Phase 17 双建议；不追加调参轮。

## 7. 机读字段（`runs_p16/p0/bridge_table.json` 最小集）

每机制条目：`{mechanism, paper_clause, current_evidence, target_metrics,
expected_gain_range_objects, expected_gain_range_other, failure_criterion,
guardrail_rule, adopt_status(later), realized_delta(later)}`；
顶层：`{tier_rule, baseline: P15 终值 5 项+Obj, obj_gap_objects_needed: 7,
per_object_contribution: 0.011111111111111112, additive_warning,
two_layer_verdict: {mechanism_layer, tier_layer}, off_arm_repro_check,
hinge_weight_table, new_object_main_path: object_author,
untrusted_view_wiring_required: true, measure_modes: [object, horizontal_top,
repeated_kind], early_stop_rules}`。
