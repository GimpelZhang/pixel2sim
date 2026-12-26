# Phase 15 计划一致性检查清单（P0 模板，随任务交付逐项填写）

目的：落实 Phase 15 计划「一致性义务」，防止按旧版计划执行或门禁/文档与计划漂移。

- 计划：`~/robot/pixel2sim_phase15_plan.md`
- 计划 sha256：`18043265a232c8c95837812b928d3f2b668cad56812ddede9a589d78c3f54a2b`
- 计划 mtime：`2026-12-26 11:25:08 +0800`
- worker 启动时间：`2026-12-26T11:30:00+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase15_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间：计划 11:25:08，启动 11:30:00；
      P0 冻结采用该版本（sha256 `18043265…`）。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4 下表）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p15.yaml` +
      `docs/phase15/protocol.md` §1–§2）。
- [x] CP0 预算/交付物与 `gate_p15.yaml::budget` 一致（典型 562 / 最坏 ≤1,000；
      receipts 口径；P4 扫掠 ≤12 点、单点 ≤10 min、零模型调用；P5 v11 全管线重跑
      预算按 332 起）。
- [x] CP1（p2s_design 2026-12-26/27）：P0 细分/桥表通过；P1 严格 3 视图共识采纳、
      2 视图变体拒绝（「可分辨≠可物化」入档）；P2/P3 回退确认；组合交付臂
      `p15_combination` 确认；结构性结论固化（档线缺口现范式不可闭合）。
- [x] CP2（p2s_design 2026-12-26/27）：P4 判定树 floor_established 确认；v11 全管线
      参数与 F3 两态确认（C5 3/5 时点）；并发裁定修复 `solve_scene_distance` 对象对
      聚合缺陷并零模型调用重解/重评分既有 v11 场景（已执行：C5 3/5→4/5；000057
      恢复、000051 残留，缺陷入 Phase 16；P14 封存不改判）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 硬/软 | gate_p15.yaml 字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- | :--- |
| F1① 全量 Obj@25% ≥0.42（软 0.50） | 硬/软 | `F1.gates.obj_at_25` | P1/P2/P3 | `tools/phase15/assignment_eval.py` |
| F1② wrong_assignment ≤20（交换≤10、中心≤10）+细分表+迁移矩阵 | 硬 | `F1.gates.wrong_assignment` | P0/P1/P2 | `tools/phase15/assignment_bucket_audit.py` |
| F1③ 固定分母覆盖 ≥60% | 硬 | `F1.gates.closed_coverage_fixed_denominator_percent` | P3 | `tools/phase15/assignment_eval.py` + `src/p2s/scene/coverage_adjacency_v2.py` |
| F1④ Pair ≥0.12 且邻接 ≤8cm（降≥50%） | 硬 | `F1.gates.pair_and_adjacency` | P1/P2/P3 | `tools/phase15/assignment_eval.py` |
| F1⑤ 防回退 OCD ≤79.95、DINOv3 ≥0.6585（全量口径） | 硬 | `F1.gates.anti_regression` | P1/P2/P3 | 同上 |
| F1 交付臂组合与护栏（五项不劣） | 硬 | `F1.gates.delivery_arm_guardrail` | P1/P2/P3 | 同上 |
| F1 指纹边界（第五查） | 硬 | `F1.gates.fingerprint_boundary` | P1 | `tools/phase15/clean_render_audit.py` |
| F1 GT 未匹配分解（90 GT 四类）+迁移矩阵 | 硬 | `F1.gates.gt_unmatched_decomposition` | P0/P1 | `tools/phase14/gt_unmatched_audit.py` |
| F1 可行桥表（P0 预注册） | 硬 | `F1.gates.feasibility_bridge` | P0 | `docs/phase15/bridge_table.md` |
| F2 ΔE 地板探针判定树（≤12 点/≤10min/0 calls，一次） | 硬 | `F2.prereg` / `F2.gates` | P4 | `tools/phase15/delta_e_probe_eval.py` |
| F2 清洁审计五查 9/9 + RSI 9/9 | 硬 | `F2.gates.clean_render_audit_five_check` | P4 | `tools/phase15/clean_render_audit.py` |
| F3① YCB C5 ≥5/5 维持（碰撞求解修复链重跑） | 硬 | `F3.ycb_c5` | P5 | `tools/phase15/real_v11_eval.py` |
| F3② lighting 5/5 维持 | 硬 | `F3.lighting_boundary` | P5 | 同上 |
| F3③ 材质 ΔE ≤28（五场景色度/曝光标定+护栏） | 硬 | `F3.material_delta_e` | P5 | 同上 |
| F3④ 规划三列 + OBB 门控沿用 | 硬 | `F3.plan_stability` / `F3.obb_trust_gate` | P5 | `tools/phase15/real_v11_run.py` |
| F3 全管线重跑（非缓存免测量；预算按 332 起） | 硬 | `F3.full_pipeline_rerun` | P5 | 同上 |
| F4 归档级收官（archive_checklist 逐字段机读） | 硬 | `F4.archive_checklist` | P6 | `tools/phase15/final_gate.py` |
| F4 档线公式/五谱系/负结果索引/偏差链/预算/继承矩阵/封存声明/D1/五查/合并 | 硬 | `F4.archive_checklist` | P6 | `tools/phase15/closeout.py` |

## 3. §6 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `tools/phase15/assignment_bucket_audit.py` | P0 | 已完成（56 桶机读表：交换 30/中心 26，逐对象可追溯+证据链接+迁移衔接） |
| `src/p2s/measurement/instance_fingerprint.py` | P1 | 已完成（采纳：+1 Obj、OCD −0.65cm、覆盖 47.9124%；五查 9/9；2 视图变体拒绝） |
| `src/p2s/scene/placement_refine_v2.py` | P2 | 已完成（三变体 OCD 劣化→护栏拒绝，已实现未采纳；中心桶 26 残留） |
| `src/p2s/scene/coverage_adjacency_v2.py` | P3 | 已完成（覆盖记账 v2 等值修正；邻接重试拒绝；Pair/邻接/覆盖未达如实） |
| `src/p2s/appearance/joint_semantic_photo.py` | P4 | 已完成（12 点有界探针；floor_established；交付臂 DINO 0.6587/ΔE 24.30/lighting 9/9；F2 未达如实） |
| `tools/phase15/real_v11_run.py`、`real_v11_eval.py`、`resolve_v11_after_solver_fix.py` | P5 | 已完成（fresh 全管线 340+10 receipts；P2 迁入 13 对象；OBB 门控 12/13；聚合缺陷修复+重解：C5 4/5、ΔE 37.63 未达、lighting 5/5） |
| `src/p2s/scene/collision_solve.py`（P15 聚合修复） | P5 | 已完成（`_merge_object_pair_distance` 取同对象对全部 body 对最小；单测 2 passed 复现 000057 −0.0362） |
| `configs/gate_p15.yaml`、`docs/phase15/protocol.md`、`docs/phase15/p0_freeze.json` 等 9 文件冻结 | P0 | 冻结（verify ok；封存时 0 amended，调试修复期 +7 amendments 全为仪器修正/收紧，见 acceptance §9） |

## 4. 交付前（P6）

- [x] `tools/phase15/verify_freeze.py` ok（9 文件；封存 0 amended → 调试修复期
  +7 amendments，verify ok、n_amended=7）
- [x] 重跑 `collect_gate_inputs.py` + `final_gate.py`（F1/F2/F3 硬未达如实、**F4 过**；
  archive_checklist 25/25 全过——调试修复后 2026-12-26T18:12:50 复跑）
- [x] archive_checklist 全过（含最终 D1 compare ok、用户批准与合并 `c20d8bd`）
- [x] 偏差审计附录（验收报告 §7：CP1/CP2 判读、桥表预警、护栏回退披露、P4 探针、
      P5 全管线重跑/标定采纳/聚合修复重解、P6 合并）
- [x] 用户批准（2026-12-26/27 AskUserQuestion「批准合并并推送」）后合并（merge
      commit `c20d8bd`）并推送 `main` + `phase15`；台账机读项全勾选；
      watchdog `state=done`

## 5. 交付状态摘要（P6）

- F1 硬未达（Obj 0.3444<0.42、覆盖 47.9124%<60%、wrong 55>20（交换 29/中心 26）、
  Pair 0.0576<0.12、邻接 1.2898m>0.08；P1 采纳 +1 Obj、P2/P3 护栏回退）；
- F2 硬未达（P4 12 点有界探针 floor_established；交付臂 DINO 0.6587 过、ΔE 24.30
  未达、lighting 9/9 过；五查 9/9、RSI 9 过）；
- F3 硬未达（v11 fresh 全管线 C5 修复前 3/5→聚合缺陷修复重解后 4/5 回退 −1；
  lighting 5/5（0.0760）过、材质 ΔE 37.63>28 未达；规划三列/OBB 门控/全管线口径过；
  receipts 350≤1000）；
- F4 过（归档级收官：archive_checklist 25/25、9 文件冻结 ok（+7 amendments 调试
  修正）、封存时 D1 759 passed/30 skipped/0 failed compare ok、用户批准、merge
  `c20d8bd`、推送成功）；调试修复（代码审查）后 D1 `p15-debug-d1b` 784/30/0×2
  compare ok，debug→main 合并待用户批准；台账封存，watchdog `state=done`。
- 头条结论：档线缺口 0.0756 现范式结构性不可达（可达上界 0.3444–0.378<0.42）；
  五天花板谱系完备；Phase 16 建议封存（继续分支触发条件未触发）。
