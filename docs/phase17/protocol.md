# Phase 17 实验协议 v1（对齐 `~/robot/pixel2sim_phase17_plan.md` v2）

- **版本定义**：本文件为 **protocol v1**（对齐 Phase 17 计划 v2，计划 sha256
  `16bbd12645cdad20848b462c49d19aea07249bf616dfc5995de81b756b56f56e`，size 28105 B，
  mtime `2026-12-27 10:52:28 +0800`）。阈值/聚合/分母/匹配集合/失败规则/调用计数/归档清单
  以机读冻结文件 **`configs/gate_p17.yaml`** 为准；终评脚本 `tools/phase17/final_gate.py`
  只读该文件；汇总 `tools/phase17/collect_gate_inputs.py`。
- **主题**：测量绑定与重对应（差距收敛第十轮）：①实例身份绑定重建（P1，F1）；
  ②局部位姿精修（P2a，F2a）；③重对应/重定位（P2b，F2b，主攻）；④Blender 原生物化与
  几何丰富度（P3b，F3，辅）；⑤交付臂/真实域/D1（P4，F4）；⑥收官 v7（P5）。
- **P16 触发状态（如实，不改写）**：`runs_p16/p5/phase17_recommendations.json` 记录
  `continue.trigger_met_after_p16 = false`、`archive.trigger_met_after_p16 = true`。
  本阶段开工依据 = trigger 文本中的 measurement substrate redo 分支 + 本计划 §4
  预注册上界新近满足 + 用户 2026-12-27 明示指令「在此两项上做文章缩小差距」。
  P16 归档建议与记录不追溯改写。
- **运行基线**：`main@17cf7de`（Phase 16 合并 + 收官）；off 臂 =
  `runs_p17/p0/off_arm_repaired`（P0 事故恢复：P16 P2 臂构建经 symlink 写穿污染
  `runs_p14/p1/arms/combination` 与 `runs_p16/base_arm`，两源不改写为事故证据；
  修复臂全树零 symlink、逐文件 sha256 入 `runs_p17/p0/off_arm_manifest.json`；
  详 `docs/corrections/2026-12-27-p16-symlink-writeback-incident.md` 与
  `docs/phase17/p0_off_arm_repair.md`；P16 封存数值/判定不追溯改判，五项护栏基线
  仍为 P16 冻结值逐字，无阈值放宽）；
  运行根 `/mnt/E/pixel2sim/runs_p17/`；回归 `/mnt/E/pixel2sim/regression_p17/`。

前十六阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
`deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、旧证据只读、
GT 防泄漏、RGB-only、三列对照、仪器零切换、防 trust-drop、防灌水、GT-free 运行期、
判据冻结、清洁五查、摆位三段归因、OBB 门控矩阵、光度同臂、纹理口径 v2、P16 双基线
语义、Phase 8–16 封存判定不追溯改判）。**本阶段新增硬条款**：

1. **位姿机制二分（Blocker 修订）**：P2a 局部位姿精修边界 = A.3.3 位姿默认
   **±0.2 m / ±20°**（常量信任区间 `v ± max(0.25|v|, 25 mm)` 只约束程序常量，**不得**
   用作位姿界）；P2b 重对应/重定位 = 独立机制，允许把实例重新绑定到已观测掩码候选
   （位移可达场景尺度），**不计入**「A.3.3 位姿部分沿用」。两者分别预注册、分别两态。
2. **GT-free 运行期（全机制）**：P1/P2a/P2b/P3b 运行期只读运行期观测（RGB/深度/掩码/
   估计相机/计划/既有运行产物）；P0 审计与评测侧 GT **仅评测侧隔离**
   （`assignment_bucket_audit.py::diagnostic_note` 先例），不得写入
   plan/facts/program/scene/appearance，产物不得回喂运行期。
3. **预注册区间不修订**：§4 区间与失败判据冻结后不改（amendments 只修不放宽）。
4. **机制层过/采纳语义**：过 = 实现完整 + 两态实测 + 五项护栏不劣；预注册区间未达只记
   「区间未达」不改过/未达判定；组合交付臂只纳入净增量 >0 或护栏严格改善的机制；
   零增量中性机制单列「中性不采纳」。
5. **五项护栏双基线（数值显式）**：ON 臂五项均不劣于 **off 臂实测**（Obj
   **0.3444444444** / Pair **0.0575912381** / 覆盖 **47.91241534%** / OCD
   **79.29250923** / DINO **0.6613691568**）；且**两臂 DINO 均 ≥ 绝对地板
   0.6584620916108925**。误用 gate_p16 `baseline` 的 0.658462 作五项对照基线 = 放宽，禁止。
6. **防 trust-drop 硬规则（P2b 专属）**：不删除/不复制实例、不合并不同身份、绑定失败
   显式 untrusted 并保留原实例；违约 → 立即回退该机制并记违规条目。
7. **防灌水硬检查（P3b 专属）**：(a) 丰富化对象选择只用运行期观测证据与确定性覆盖
   记账，GT 缺失清单禁入选择器；(b) 新增几何须为闭合可见表面，断言
   `geometry_richness_no_hidden_shell` + mesh integrity + 每对象表面积增幅上限与观测
   轮廓/深度一致率约束；(c) archive_checklist 含 `p3b_geometry_anti_inflation`；
   (d) 违约任一 → 回退。
8. **清洁第六查（绑定键边界）**：identity binding keys / 逐视图掩码归属键不得进入
   scene.xml、appearance_params.json 或渲染纹理（第四/五查 → 六查）。

## 1. 冻结基线（Phase 16 终值，唯一基线；commit `17cf7de`）

| 指标 | Phase 16 终值 | 来源臂/口径 |
| :--- | ---: | :--- |
| 全量 Obj@25% | **0.3444**（31/90） | p16_base_arm（= 组合 P15 终态基臂；P16 无机制采纳） |
| 同集 Obj@25% | 0.5263（30/57） | 同上，57/58 冻结集 |
| wrong_assignment | 55/90（交换 29 + 中心 26） | 全量分解；中心中位 1.1109 m |
| 覆盖（固定分母） | 47.9124% | 全量 |
| Pair@10cm / 邻接 | 0.0576 / 1.2898 m | 全量 |
| OCD | 79.2925 cm | 全量 |
| 测量残差份额 | 0.8193 | 全量 |
| Scene DINOv3 | **0.6613691568**（off 臂实测；绝对地板 0.6584620916 并行生效） | 全量口径 |
| 合成 ΔE / lighting | 24.3037 / 9/9 | 同臂（P16 交付臂） |
| 真实域 YCB C5 / lighting / ΔE | 4/5 / 5/5（0.0760）/ 37.6273 | v11 交付 |
| 规划三列（管线/冷启动/裸） | 1.0 / 0.5417 / 0.352 | 全量 |

**判定列规则**：绝对门槛按 **全量列** 判定（Obj/份额 = 90 GT 对象；Pair/邻接 = 134 GT
对）；**同集冻结列**（57 对象 / 58 对，文件 sha256 `1db3d2a7…`）用于前后对照与防回退。
仪器：`semantic_v2` 分配 + Umeyama 对齐（零切换；implementation combined sha256
`5d4983dc…`）。聚合：9 场景等权；placement 失败填 0.0；OCD 失败填 worst_observed；
调用计数口径 = receipts（planner/judge/scorer/critic/author/coordinator 计入；
embedding/感知推理不计入）。

## 2. 判据（F1–F4，阈值逐条见 `configs/gate_p17.yaml`）

- **F1 实例身份绑定重建（P1）**：① 对 `association.py` 的替换/增量：跨视图 2D 掩码
  身份绑定先于升 3D/雕刻；禁用参考视图先验；输出 `identity_binding.json`
  `{instance_id: {views, masks, binding_score, untrusted_reason?}}` + 绑定审计；② 两态
  （关/开）+ 五项护栏（硬）；③ `required_delta_fields` = [obj_at_25_full,
  pair_at_10cm_full, ocd_cm_full, measurement_residual_share,
  closed_coverage_fixed_denominator_percent, delivered_arm_dinov3]；④ 预注册：交换桶
  −3~−10、Obj **+0.02~+0.08**；⑤ P0 go/no-go：绑定误差率 <5% → 负结果、移出。
- **F2a 局部位姿精修（P2a）**：① 场景孪生渲染-比对（轮廓 IoU+深度残差）局部位姿
  搜索，**±0.2 m / ±20°**，严格改善才接受，≤3 轮；不得移动 >0.2 m 的对象（那是 P2b）；
  ② 两态+护栏；③ 预注册：中心桶 **−2~−5**、OCD **−5~−18 cm**（数学上界 ≤20 cm）、
  Obj **+0.02~+0.05**；④ P0 go/no-go：摆位误差率 <5% → 负结果、移出。
- **F2b 重对应/重定位（P2b，主攻）**：① 实例↔观测掩码重绑定（候选=已观测掩码；
  禁止任意漂移），位姿落到新候选 3D 盒中心（位移可至场景尺度）；② 防 trust-drop
  硬规则；③ 两态+护栏；④ 预注册：交换+中心桶合计 **−5~−15**、Obj **+0.04~+0.12**；
  ⑤ 迁移矩阵必写。
- **F3 Blender 原生物化+几何丰富度（P3b，辅）**：① Blender 原生物化 + parity
  （bbox ≤5 mm / IoU ≥0.97）；② 防灌水硬检查（§1 第 7 条）；③ 两态+护栏；
  ④ 预注册：覆盖 +10~25pp、DINO +0.05~0.10、Obj +0~+0.03；parity 通过率 <60%
  （分母=本阶段重新物化的对象数）→ 回退；⑤ 预算：逐对象 ≤15 receipts、目标 12–25
  对象、共 100–250。
- **F4 终评与收官 v7（归档级）**：组合交付臂（净增量 >0 或护栏严格改善者；中性不
  采纳单列）+ 真实域不回归（C5 ≥4/5、lighting 5/5、ΔE ≤37.63；交付臂变更则重跑）
  + D1 全绿 + archive_checklist **24/24** + 收官 v7 + Phase 18 双建议 + 用户批准合并。

**档线（一字未改）**：`obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65`。
组合务实区间（§4.2 规则）：单机制对象换算 P1 +2~+7、P2a +2~+5、P2b +3~+12、P3b
+0~+3；组合区间 = [Σ下限×0.6, Σ上限×0.7] → +4~+19 对象 → Obj 0.3889–0.5556；
档线 +7（0.42222）落在区间内；下沿 0.3889 低于档线，**不承诺达档**；禁止求和外推。

## 3. 检查点

- **CP0（开工前，用户 2026-12-27 授权按 Plan 建议）**：预算 §10.1（典型 ~250 免重跑
  / ~590 重跑；最坏 1,000）；桥表 §4 冻结；P0 根因三分审计 go/no-go。
- **CP1a（P1+P2a+P2b 后，归 `p2s_design`）**：三线各自两态+护栏+失败判据处置；
  逐机制预注册下限达成仅披露，不改采纳判定；组合臂看净增量与护栏。
- **CP1b（P3b 后，归 `p2s_design`）**：P3b 两态+parity+防灌水+覆盖/DINO。
- **CP2（P4 前，归 `p2s_design`）**：交付臂组合与真实域参数确认。

## 4. 冻结文件清单（9 文件级，`docs/phase17/p0_freeze.json`）

| 类别 | 文件 |
| :--- | :--- |
| gate | `configs/gate_p17.yaml` |
| 协议 | `docs/phase17/protocol.md` |
| 终评 | `tools/phase17/final_gate.py` |
| 采集 | `tools/phase17/collect_gate_inputs.py` |
| 冻结校验 | `tools/phase17/verify_freeze.py` |
| 审计 | `tools/phase17/clean_render_audit.py`（包装 `tools/phase15/clean_render_audit.py` 五查 + 第六查） |
| 单测 | `tests/unit/metrics/test_phase17_gate.py` |
| 计划快照 | `tools/phase17/p0_freeze.py` |
| 仪器哈希 | `/mnt/E/pixel2sim/runs_p17/p0/instrument_hash.json` |

另：`docs/phase17/{bridge_table,specs}.md`（设计预注册稿誊入；机读
`runs_p17/p0/{bridge_table,specs}.json`）作为 attached_files 并入 `p0_freeze.json`；
`docs/phase17/plan_conformance_checklist.md` 为模板与交付记录。

## 5. 预算与熔断（`gate_p17.yaml::budget`）

| 项 | 典型 | 最坏 |
| :--- | ---: | ---: |
| P0 / P1 / P2a / P2b（确定性） | 0 | 0 |
| P3b 几何丰富度（逐对象 ≤15 receipts；12–25 对象） | 200 | 250 |
| P4 真实域（条件重跑：不变 0 / 典型 340 / 最坏 700） | 0–340 | 700 |
| 备用 | 50 | 50 |
| **合计** | **~250（免重跑）/ ~590（重跑）** | **≤1,000** |

熔断：修复轮 >3/场景 或 重跑 >1 批 或 P3b 逐对象 >15 receipts → 停并报量。

## 6. 执行纪律

- 每机制独立开关默认关：`P2S_IDENTITY_BINDING` / `P2S_LOCAL_POSE_REFINE` /
  `P2S_RECORRESPONDENCE` / `P2S_BLENDER_NATIVE`（沿 `phase8_arms.fit_enabled` 模式）；
  未开启时行为与 base_arm 逐位一致。
- 两态臂契约：off = `runs_p16/base_arm`；on = 复制 + 机制确定性重跑（零模型调用，
  P3b 除外）+ 复用 `tools/phase17/mechanism_eval.py` 的 per-arm 相机解析与 per-arm
  Umeyama + 外观层重注入（涉 scene.xml 重建时）+ 清洁审计。每场景确定性重算墙钟
  ≤10 min（GPU）。
- off 臂复现校验（硬）：复现 `base_arm` **全部 9 个非 DINO 指标** exact（delta=0；
  Obj full/same-set、Pair full/same-set、OCD full/same-set、邻接、残差份额、覆盖）；
  **DINO 复现 0.6613691568，容差 B8=1e-3**；超差 → 停走 det_guard 报设计。
- P2b 独立于 P2a（各自 off=base_arm；P2b 不引用 P2a-on 产物归因）；P3b 与 P1/P2 正交
  （几何/物化层；外观层沿用 base_arm 注入链）。合并序 P1→P2a→P2b→P3b。
- 看门狗：长命令 `tools/watchdog/watchdog.py run` 包装 + 后台通知/`watch` 告警；
  Stop hook 以台账机读行阻止非决策点停止。
- **臂构建防写穿（P0 事故预防，硬）**：`copy_run_hardlink` 已改为解引用物化新 inode；
  所有臂根独立物化、树内禁任何 symlink（含共享别名，如 `oven_microwave_stack_inst1`）；
  构建前 `assert_no_symlinks`、构建后源目录 `tree_digest` 未变断言（写进各 arm builder
  与 clean audit 第六查扩展）；archive_checklist 增 `arm_build_symlink_guard`（25 项）。
  P1/P2a/P2b 只写元数据不动 meshes；P3b 使用隔离拷贝。
