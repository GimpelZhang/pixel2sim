# Phase 17 · P0 规格附录（设计预注册稿誊入）

- 日期：2026-12-27；设计：`p2s_design`（计划 v2）；执行：`p2s_worker17` 誊入
  `docs/phase17/` 与 `runs_p17/p0/`，并入 `p0_freeze.json` attached_files。
- 目的：把四个机制的运行期/评测侧契约、GT-free 边界、防 trust-drop / 防灌水断言与
  两态臂构建契约固化为可机检条款。

## 1. 隔离与 GT-free 规则（全机制硬）

1. **运行期输入白名单**：运行时 RGB、运行时深度、证据掩码、估计相机
   （`runtime_input/cameras.json` / `estimated_cameras.json`）、运行时计划
   `scene/plan.json`、既有运行产物（facts/fit/object.xml/evidence）。禁入：
   `scenes_p8/_gt/`、GT 相机/深度/布局、GT 实体清单、评测产物、
   `assignment_bucket_audit`、`gt_unmatched_audit*`、`identity_binding_audit`。
2. **GT 仅评测侧/审计侧**：P0 根因审计与评测（`mechanism_eval`、`final_gate`）读取 GT；
   产物不得写回、回喂任何运行目录（plan/facts/program/scene/appearance）。审计产物
   路径固定 `runs_p17/p0/identity_binding_audit.json`（带 `diagnostic_note`）。
3. **扫描断言**：P1/P2a/P2b/P3b 的 summary 须带 `gt_free_verified: true`，由
   payload 扫描（标记 `scenes_p8/_gt|gt_objects|gt_cameras|gt_scene|fixture_boxes|
   ground_truth` 零命中于运行期产物与选择器输入）得出，fail-closed。
4. **清洁第六查（绑定键边界）**：identity binding keys（instance_id、views/masks
   归属键、binding_score）不得进入 `scene.xml` / `appearance_params.json` / 渲染纹理；
   `tools/phase17/clean_render_audit.py` 在五查断言上追加第六查。

## 2. P1 身份绑定契约（`src/p2s/measurement/identity_binding.py`）

- 开关：`P2S_IDENTITY_BINDING=1`（默认关；关闭时 `associate_measure` 行为逐位不变）。
- 顺序：**先跨视图 2D 身份绑定，再升 3D / 2 cm 雕刻**；禁用参考视图先验（不在
  候选分组前选参考视图/参考盒）。
- 2D 绑定线索：prompt/掩码外观（RGB 直方图特征）+ 2D 掩码形状/尺度一致性 + 共视
  几何一致性（相机光心/视锥可见性）；逐视图对形成 binding_score（0..1），确定性聚类
  （并列按视图名排序）。无可信多视图绑定（或 < 2 视图）→ 该实例 binding 失败，
  标 `untrusted_binding=true` 并记录 `untrusted_reason`（与 A.2.1「测量损失 >40%
  盒」`untrusted_measurement` 语义分开）。
- 3D 升成：绑定视图掩码反投影 + 2 cm 体素雕刻（复用 `carving.py`）；测量损失
  >40% → `untrusted_measurement=true`（A.2.1），不拒收但标注。
- 输出契约 `identity_binding.json`（每场景，运行期产物）：
  ```json
  {"stage": "phase17_identity_binding",
   "instances": {
     "<object_id>": {
       "instance_id": "<object_id>",
       "views": ["orbit03", "top01"],
       "masks": {"orbit03": {"source": "evidence_mask", "pixels": 1234}, "...": {}},
       "binding_score": 0.87,
       "untrusted_reason": null,
       "untrusted_binding": false,
       "untrusted_measurement": false,
       "measurement_loss_fraction": 0.12,
       "per_view_binding": {"view": {"score": 0.9, "accepted": true}},
       "audit": {"n_input_views": 16, "n_bound_views": 2,
                 "n_unbound_views": 14, "method": "cross_view_2d_identity_binding"}},
   "binding_audit": {"n_instances": 90, "n_untrusted_binding": 0,
                     "n_untrusted_measurement": 0, "reference_prior_used": false}}
  ```
- 接线：`backend.measure`（及场景 fixture/自由物体测量路径可复用）在开关开启时调用
  binding 层得到可信视图与雕刻盒；`identity_binding.json` 写入场景运行目录
  `scene/identity_binding.json`（运行期，按 object_id 汇总）。untrusted_binding 视图
  不得进入 carve；untrusted_measurement 保留并披露。
- 实例集合变化（拆分/合并）必须写迁移矩阵（与 `gt_unmatched_migration` 同构）。

## 3. P2a 局部位姿精修契约（`src/p2s/scene/global_pose_local.py`）

- 开关：`P2S_LOCAL_POSE_REFINE=1`（默认关）。
- 输入：对象 `fit.json` 当前位姿（起始点）、`program.py`/twin、证据掩码/深度/相机、
  运行期观测 RGB（可选）。GT 禁入。
- 搜索空间：相对起始位姿平移 ∈ ±0.2 m/轴，旋转 ∈ ±20°/轴（RNP 或固定 xyz-euler 增量），
  每轮确定性局部网格/坐标下降；**任何候选步出界即拒绝**（硬 clip/拒绝）。最多 3 轮。
- 目标（场景孪生渲染-比对）：对证据视图渲染对象轮廓与深度，objective =
  mean silhouette IoU − w_depth × normalized mean |depth diff|（w_depth 冻结在 config/spec；
  仅比较两掩码交集/有效区域，缺失视图跳过）；严格改善才接受（improvement > eps=1e-6），
  否则保留起点。逐轮记 ledger `{round, pose_before, pose_after, objective_before,
  objective_after, accepted, translation_m, rotation_deg, views_used}`。
- 输出：更新 `fit.json::pose`（并记 `local_pose_refine` 字段）；`scene/global_pose_local.json`
  或对象级 `local_pose_refine.json`；不得移动 >0.2 m 的对象（>0.2 m 属 P2b）。
- 不改几何常量/程序；不改 facts 测量盒中心（仅交付位姿）；`integrate()`/scene.xml
  更新经 `update_scene_object_poses` 保持外观/结构层。

## 4. P2b 重对应/重定位契约（`src/p2s/scene/recorrespondence.py`）

- 开关：`P2S_RECORRESPONDENCE=1`（默认关）。
- 候选生成：实例↔已观测掩码候选（运行期证据掩码全集/同场景掩码库；不得凭空生成
  任意位置/任意漂移）。对每个实例计算与候选掩码的绑定分数（外观+形状/尺度+共视
  几何，复用 P1 评分），在候选集上做一对一/带冲突消解的匹配（确定性 tie-break）。
  仅当最优新候选分数比当前绑定高出阈值（冻结）且候选通过几何合理性（反投影有效、
  3D 盒 extent 合理）时才重绑定。
- 位姿：重绑定后位姿 = 新候选掩码升 3D 盒（5/95 百分位抽屉 or carving）中心；
  位移可至场景尺度（独立于 P2a ±0.2 m 界）。更新 facts bbox 与 fit pose（平移对齐
  新盒中心；保留局部朝向），并记 `recorrespondence.json` 每实例 ledger：
  `{object_id, old_candidate, new_candidate, old_score, new_score, decision
  (kept|rebound|untrusted), delta_m, reason}`。
- **防 trust-drop 硬规则**：实例集合只做身份重绑定，不删除、不复制、不合并；匹配冲突
  时未获候选的实例保持原样并标 untrusted；绑定失败显式 untrusted + 保留原实例。
  `improvement` 违约检测（实例数变化、重复绑定、未记录失败）→ 立即回退并记违规。
- 迁移矩阵：重绑定产生的实例-掩码归属/匹配集变动写入迁移矩阵（同构
  `gt_unmatched_migration`：before/after/transitions/rebound list）。

## 5. P3b Blender 原生物化 + 几何丰富度契约（`src/p2s/physics_export/blender_native.py`）

- 开关：`P2S_BLENDER_NATIVE=1`（默认关）。
- Blender 原生物化：对象几何在 Blender 侧原生构建/导出（`blender_worker` 现有链），
  与 twin 程序物化做 parity：bbox 差 ≤5 mm 且 silhouette IoU ≥0.97（4 canonical views，
  沿 P16 P2 parity 方法）。parity 通过率分母 = 本阶段重新物化的对象数；<60% → 回退。
- 几何丰富度选择规则（GT-free 硬）：只用运行期观测证据（evidence masks/depth/RGB
  + 运行期覆盖记账，确定性排序）选出观测欠覆盖对象；**GT 缺失清单禁入选择器**
  （`gt_unmatched_audit*` / `identity_binding_audit` 等 GT 侧文件不读取）。逐对象
  receipts ≤15；目标 12–25 对象；共 100–250 receipts；逐批报账。
- 创作者：Object Author 模型 `mimo-v2.6-pro`（`configs/agents.yaml`）；不得使用
  GT 信息；产物写入对象目录（program/meshes/facts），外观层重注入
  （`reapply_appearance`）。
- 防灌水断言（全部机检，任一失败 → 回退）：
  1. `geometry_richness_no_hidden_shell`：新增几何为闭合可见表面；无隐藏内壳（被外壳
     完全包覆且不可从任何观测视图看到的内部壳层）/重复面膨胀/自交；
  2. mesh integrity：水密/流形/法线/退化面检查（复用 `mesh_integrity.py`）；
  3. 每对象表面积增幅上限与观测轮廓/深度一致率约束（新增面积须可由运行期轮廓/深度
     解释；一致率阈值冻结，默认 ≥0.9；面积增幅 ≤ frozen max，默认 2.0×）；
  4. 结果记录 `anti_inflation_passed`。
- 输出 summary 须含 `selection_gt_free_verified`、`anti_inflation_passed`、
  `parity_pass_rate`、`rematerialized_objects`、`total_receipts`。

## 6. 两态臂与评测契约（`tools/phase17/mechanism_eval.py`）

- off = `runs_p16/base_arm`（9 场景）；on = 硬链接复制 + 机制确定性重跑 + 外观层重注入
  + 清洁审计。每场景重算墙钟 ≤10 min（GPU）。
- 每臂独立相机解析与 Umeyama（`runtime_input/estimated_cameras.json` 或
  `estimated_cameras.<mechanism>.json` 或 fallback `runs_p8/p2/<scene>/runtime_input/cameras.json`）；
  GT 不入运行。
- off-repro（硬）：9 个非 DINO 指标对 P15/P16 终值 exact delta=0；DINO 复现
  0.6613691568（B8 1e-3）；超差停走 det_guard 报设计。
- 五指标护栏（vs off 臂实测，eps 1e-9）+ 绝对地板 DINO ≥0.6584620916108925（两臂）；
  任一劣化 → rollback realized-not-adopted；增量 0 → neutral_not_adopted；采纳需
  净增量 >0 或护栏严格改善。
- required_delta_fields：F1 按计划 6 项（含 DINO）；F2a/F2b/F3 5 项 + DINO 均分列。

## 7. F4 archive_checklist（`gate_p17.yaml` 逐字段机读，共 24 项）

1 `mechanism_results_final_table`；2 `bridge_table_prereg`；3 `identity_audit_root_cause`；
4 `off_arm_repro_check`；5 `identity_binding_gt_free`；6 `global_opt_gt_free`；
7 `p3b_gt_free_selection`；8 `p3b_geometry_anti_inflation`；9 `untrusted_binding_wiring`；
10 `guardrail_adoption_log`；11 `neutral_not_adopted_list`；12 `negative_results_index`；
13 `tier_rule_formula_frozen`；14 `five_ceiling_lineage`；
15 `ceiling3_rewrite_obligation_judged`；16 `budget_receipts`；
17 `migration_matrix_updated`；18 `consistency_checklist_recorded`；
19 `clean_sixth_check`；20 `p16_rejected_not_reopened`；21 `d1_final_compare_ok`；
22 `freeze_verify_ok`；23 `phase18_dual_recommendation`；24 `user_approval_and_merge`。

## 8. 一致性清单义务（`docs/phase17/plan_conformance_checklist.md`）

逐任务一行：计划条款 → 实现文件 → 判定（已完成/已实现未采纳/未达如实/偏差+补正）。
偏差补正链沿用 `runs_p17/p5/execution_deviations.json` + 验收报告。
