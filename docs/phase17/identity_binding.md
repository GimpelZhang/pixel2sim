# Phase 17 P1 · 实例身份绑定重建（F1）

- 任务：F1 `p1_identity_binding`；预注册：交换桶 −3~−10、Obj +0.02~+0.08；
  P0 go/no-go：binding_error 46/55=83.6% ≥5% → go。
- 实现：`src/p2s/measurement/identity_binding.py`（默认关 `P2S_IDENTITY_BINDING`；
  `backend.measure` 接线）：
  - **先跨视图 2D 身份绑定，再升 3D/2 cm 雕刻**；不选参考视图/参考盒先验
    （`reference_prior_used=false`）；逐视图 pair score =
    0.45·appearance(颜色直方图) + 0.25·scale(2D 视尺度 √area·depth/f) +
    0.15·aspect + 0.15·co-visibility；pair ≥0.50 连边，连通分量按
    (size, valid_pixels, mean score) 确定性取主导簇；未绑定视图记
    `identity_cluster_disagreement`/`below_min_points`；
  - 3D 升成：绑定视图掩码反投影 + 2 cm 雕刻 (`carve_bbox`)；测量损失 >40% →
    `untrusted_measurement`；绑定失败 → `untrusted_binding`（语义分开）；
  - 输出契约 `identity_binding.json`：`{instance_id: {views, masks, binding_score,
    untrusted_reason, untrusted_binding, untrusted_measurement,
    measurement_loss_fraction, per_view_binding, audit}}` + 场景级 `binding_audit`；
  - 臂构建工具 `tools/phase17/identity_arm.py`（独立物化拷贝无 symlink、源 digest
    未变、GT-free scan）；**v1（首轮两态）**把原始 carve 盒直接覆盖 facts/pose。

## v1 两态结果（如实；归因后判定为实现缺陷，见下）

臂 `runs_p17/p1/arms/p1_identity_binding`（watchdog `p17-p1-arm-build` rc=0 104.2 s；
97/100 trusted、3 untrusted_binding 保留原测量、36 untrusted_measurement）：
off=`runs_p17/p0/off_arm_repaired`；eval `arm_eval_p1_identity_binding.json`。

| 指标 | off（P16 冻结） | v1 on | Δ |
| :--- | ---: | ---: | ---: |
| 全量 Obj@25% | 0.344444 | 0.233333 | **−0.111111** |
| 同集 Obj@25% | 0.526316 | 0.368421 | −0.157895 |
| 全量 Pair@10cm | 0.057591 | 0.013932 | **−0.043659** |
| 同集 Pair@10cm | 0.103448 | 0.034483 | −0.068966 |
| OCD full (cm) | 79.292509 | 117.309725 | **+38.017216** |
| OCD same-set (cm) | 81.781758 | 117.397174 | +35.615416 |
| 测量残差份额 | 0.819270 | 0.807783 | −0.011488 |
| 固定分母覆盖 | 47.912415% | 47.150066% | **−0.762349 pp** |
| 邻接中位 (m) | 1.289822 | 1.243221 | −0.046600 |
| Scene DINOv3 | 0.6613692 | 0.6567867 | **−0.004582**（< 绝对地板 0.658462） |

- v1 护栏失败 [Obj, Pair, 覆盖, OCD, DINO]（含绝对地板）；按护栏回退「已实现未采纳」；
  wrong_assignment 55→65（exchange 29→36、center 26→29；+10）；预注册区间反向未达。
- **CP1a 归因诊断（零调用评测侧，`runs_p17/p1/identity_binding_attribution.json`）**：
  - lost passed **12**（gained 2，净 −10）；new wrong assignment 12（exchange 4 /
    center 8）；12 lost 中 8 个属 untrusted_measurement 仍被新盒覆盖；
  - **实现缺陷（arm builder 旁路下游测量链）**：22 个对象 P1 绑定视图集与基线
    `views_used` 完全相同（理论上零机制变化），但 10 个框中心仍移动 >5 cm（最大
    0.437 m；island_sink 同视图 z 位移 0.194 m、size z 0.5→0.89；kitchen_island
    +0.437 m）——v1 arm builder 用原始 2 cm carve 盒直接覆盖 base facts/pose，
    绕过了 P10/P12 下游精修（remeasure_masked_union / size caps / prior scale /
    OBB fit）。其余：36/36 untrusted_measurement 均用新盒；`oven_microwave_stack_inst1`
    与父对象共享 evidence 导致相同 bound views/重复中心；3 untrusted_binding 保留
    原测量；recompute binding views 一致（无索引错配）。
  - 判定分支：**implementation_defect**（非机制类死亡）；按设计规则报 `p2s_design`
    核可后做一次 bug 修复复测（amendments 的 bug 修正类，不改区间/门槛）。
  - 修复实现（v2，`identity_arm.py`）：(a) 视图集与基线 association 相同 → 零变化；
    (b) 视图集变化 → 以 `P1_raw_center − old_assoc_raw_center` 作为位移增量移植到
    base 精修盒（尺寸/朝向保留）；(c) untrusted_measurement / untrusted_binding /
    共享 evidence 重复 → 保留原测量（共享仅确定性首个对象使用，其余 untrusted）；
    (d) 迁移矩阵/ledger 不变。复测结果见下文（待跑）。

## v2 一次性 bug 修复复测（design/用户批准；区间/门槛不动）

- 修复（`tools/phase17/identity_arm.py` v2，`view_set_changed` 采用 **delta-transplant
  近似**：因 P9–P12 下游测量链为场景级多阶段产物无单对象入口，按设计批准的退回变体，
  将 `P1_raw_center − old_assoc_raw_center` 施加在 base 精修盒/pose 上，保持尺寸/朝向；
  在 summary `assembly_fidelity` 显式披露近似）：视图集不变 → 零变化；untrusted_measurement /
  untrusted_binding / 共享 evidence 重复 → 保留原测量；确定性与迁移矩阵/ledger 保留。
- 臂：`p17-p1-v2-arm-build` rc=0 142.2 s；moved 28、kept_same_views 24、
  kept_untrusted_measurement 35、shared_evidence untrusted 1、untrusted_binding 4；
  v1 结果归档 `runs_p17/p1/v1_archive/`。
- 两态（off=`runs_p17/p0/off_arm_repaired`；on=v2；`arm_eval_p1_identity_binding.json`，
  arm_tag `p17_p1_identity_binding_v2`）：

| 指标 | off（P16 冻结） | v2 on | Δ |
| :--- | ---: | ---: | ---: |
| 全量 Obj@25% | 0.344444 | 0.333333 | **−0.011111** |
| 同集 Obj@25% | 0.526316 | 0.508772 | −0.017544 |
| 全量 Pair@10cm | 0.057591 | 0.047490 | **−0.010101** |
| 全量 OCD (cm) | 79.292509 | 93.097956 | **+13.805447** |
| 测量残差份额 | 0.819270 | 0.838776 | +0.019506 |
| 固定分母覆盖 | 47.912415% | 48.935004% | **+1.022589 pp** |
| Scene DINOv3 | 0.6613692 | 0.6614911 | +0.000122 |

- 护栏失败 [Obj, Pair, OCD] → **回退「已实现未采纳」**；预注册区间未达
  （Obj −0.0111 vs +0.02~+0.08；wrong_assignment 55→56：exchange 31/center 25）。
  v2 相对 v1 明显收敛（Obj −0.111→−0.011；OCD +38.0→+13.8 cm）但未过护栏。
- 按设计预注册分支：**机制类死亡**，P1 线封存不再修复/复测（负结果入档）。
- 门禁输入：`runs_p17/p1/identity_binding_summary.json`。
