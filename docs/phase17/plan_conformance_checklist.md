# Phase 17 计划一致性检查清单（P0 模板，随任务交付逐项填写）

- 计划：`~/robot/pixel2sim_phase17_plan.md`（v2）
- 计划 sha256：`16bbd12645cdad20848b462c49d19aea07249bf616dfc5995de81b756b56f56e`
- 计划 mtime：`2026-12-27 10:52:28 +0800`
- worker 启动时间：`2026-12-27T10:59:30+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase17_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间；P0 冻结采用该版本（sha256 `16bbd1…`）。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p17.yaml` + `docs/phase17/protocol.md`）。
- [x] CP0 预算/交付物与 `gate_p17.yaml::budget` 一致（典型 ~250 免重跑 / ~590 重跑；最坏 1,000；
      P0/P1/P2a/P2b 确定性零模型调用；P3b 逐对象 ≤15、12–25 对象、100–250；P4 条件 0/340/700；备用 50/50）。
- [x] P0 9 文件冻结（`docs/phase17/p0_freeze.json`；bridge_table/specs attached 哈希；verify ok）。
- [x] P0 根因三分审计（55 桶；`runs_p17/p0/identity_binding_audit.json`；go/no-go 判定写入）。
- [x] off 臂复现校验（`runs_p17/p0/off_arm_reproduction.json`）通过（修复臂全列 exact；见 §5 事故记录）。
- [x] P0 D1 基线两次：`p17-d1-baseline` rc=0，827 passed/30 skipped/0 failed ×2，
      benchmark 30/30、scenes 5/5、objects 20/20，compare ok（`docs/phase17/p0_d1.md`）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 门禁字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- |
| F1① 身份绑定重建（2D 跨视图绑定先于升 3D/雕刻） | `F1.gates.implementation` | P1 | `src/p2s/measurement/identity_binding.py` |
| F1② 两态+五项护栏 | `F1.gates.two_state` + `guardrail` | P1 | `tools/phase17/mechanism_eval.py` |
| F1③ required_delta_fields（6 项含 DINO） | `F1.gates.honest_reporting` | P1 | `runs_p17/p1/identity_binding_summary.json` |
| F1④ 预注册（交换桶 −3~−10；Obj +0.02~+0.08） | `F1.prereg` | P0 | `docs/phase17/bridge_table.md` |
| F2a① 场景孪生渲染-比对局部位姿搜索（±0.2 m/±20°；≤3 轮；严格改善） | `F2a.gates.implementation` | P2a | `src/p2s/scene/global_pose_local.py` |
| F2a② 两态+护栏；③ 预注册（中心桶 −2~−5；OCD −5~−18；Obj +0.02~+0.05） | `F2a.prereg` + guardrail | P2a | `runs_p17/p2a/local_pose_summary.json` |
| F2b① 实例↔观测掩码重绑定（候选=已观测掩码） | `F2b.gates.implementation` | P2b | `src/p2s/scene/recorrespondence.py` |
| F2b 防 trust-drop 硬规则 | `F2b.prereg.anti_trust_drop` | P2b | `runs_p17/p2b/recorrespondence_summary.json` |
| F2b④ 预注册（合计 −5~−15；Obj +0.04~+0.12） | `F2b.prereg` | P0 | `docs/phase17/bridge_table.md` |
| F3① Blender 原生物化+parity（≤5 mm / ≥0.97） | `F3.gates.implementation` | P3b | `src/p2s/physics_export/blender_native.py` |
| F3② 防灌水硬检查（GT-free 选择/无隐藏壳/mesh integrity/面积一致率） | `F3.prereg.anti_inflation` | P3b | `runs_p17/p3b/blender_native_summary.json` |
| F3③ 两态+护栏；④ 预注册（覆盖 +10~25pp；DINO +0.05~0.10；Obj +0~+0.03） | `F3.prereg` + guardrail | P3b | `runs_p17/p3b/blender_native_summary.json` |
| F4 交付臂+真实域+D1+archive_checklist 24/24+收官 v7+双建议+批准合并 | `F4` | P4/P5 | `tools/phase17/final_gate.py` |

## 3. §7 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `tools/phase17/identity_binding_audit.py` | P0 | 完成（55 行；binding 46/55=83.6% → P1 go；placement 4/55=7.3% → P2a go） |
| `src/p2s/measurement/identity_binding.py`、`backend.py` 接线 | P1 | 已实现（默认关 `P2S_IDENTITY_BINDING`；`identity_binding.json` 契约） |
| `src/p2s/scene/global_pose_local.py` | P2a | 已实现（默认关 `P2S_LOCAL_POSE_REFINE`；±0.2 m/±20°；≤3 轮；严格改善） |
| `src/p2s/scene/recorrespondence.py` | P2b | 已实现（默认关 `P2S_RECORRESPONDENCE`；观测掩码候选；防 trust-drop；迁移矩阵） |
| `src/p2s/physics_export/blender_native.py`、`src/p2s/dsl/blender_native_impl.py`、`src/p2s/blender_worker/native_entry.py` | P3b | 已实现（默认关 `P2S_BLENDER_NATIVE`；原生 bmesh 物化+parity；GT-free 选择；防灌水） |
| `tools/phase17/{mechanism_eval,mechanism_summary,summarize_mechanisms,*_arm}.py` | P1/P2a/P2b/P3b | 臂构建/评估/汇总工具（独立物化拷贝+无 symlink+源 digest 断言） |
| `configs/gate_p17.yaml`、`docs/phase17/{protocol,bridge_table,specs}.md`、`docs/phase17/p0_freeze.json` | P0 | 冻结（e2c43f5；amendment #1：事故恢复/25 项 checklist/无 symlink 审计；verify ok n_amended=4） |
| `tools/phase17/{final_gate,collect_gate_inputs,verify_freeze,clean_render_audit,p0_freeze,p0_baseline,repair_off_arm,closeout,closeout_p5}.py` | P0/P5 | 完成/待终评 |
| `tools/phase17/symlink_guard.py`、`tests/unit/scene/test_phase17_copy_guard.py` | P0 预防 | 完成（copy_run_hardlink 写穿修复回归） |

## 4. 交付前（P5）

- [x] P1 v1 两态（护栏 5/5 拒）→ CP1a 归因 **implementation_defect** → 用户/设计批准
      一次性 bug 修复复测；v1 归档 `runs_p17/p1/v1_archive/`。
- [x] P1 v2 复测（delta-transplant 近似披露）：护栏 [Obj,Pair,OCD] 拒 → 机制类死亡封存，
      不再修复/复测；`runs_p17/p1/identity_binding_summary.json`。
- [x] P2a 两态：护栏 [Obj,Pair,覆盖,OCD] 拒；边界 max 0.175m/17.5°、bound_violation 0；
      轻量归因（lost 1 layout07 p3_free_box）。
- [x] P2b 两态：护栏 [Obj,Pair,OCD] 拒；8 rebound/3 untrusted/79 kept；trust-drop 9/9；
      迁移矩阵；wrong_assignment +4。
- [x] P3b 两态：parity 10/15=66.7%；防灌水 3/15（12 回退，逐对象审计 `anti_inflation_audit.json`）；
      护栏 [覆盖,OCD,DINO] 拒；检测器修复 0cbaaa7 + 单测 4 passed；receipts 124、max/obj 13。
- [x] CP1b/CP2 送审 `p2s_design`：判读确认；交付臂=离线基臂 `off_arm_repaired`（采纳集 ∅）；
      真实域沿用 v11 免重跑（0 receipts）。
- [x] P4 产物：`runs_p17/p4/delivery_arm_manifest.json`、`docs/phase17/delivery_arm.md`、
      `runs_p17/p5/real_domain_non_regression.json`。
- [x] 最终 D1：`p17-d1-final` rc=0 3535.6 s，run1/run2 各 827 passed/30 skipped/0 failed，
      benchmark 30/30、scenes 5/5、objects 20/20、compare ok；最终工作树单测 831 passed。
- [x] P5 终评（`runs_p17/final_gate.json`）：F1/F2a/F2b/F3 未达如实、F4 待合并项；
      archive_checklist 除 user_approval_and_merge 外全过（合并后 25/25）。
- [x] 收官 v7（`docs/phase17/closeout_assessment_v7.md`，含证伪链四段/负结果 7 链/
      天花③改写判定）、验收报告、Phase 18 交接文档。
- [x] 设计终审 10 项通过 → 用户批准合并（2026-12-27）→ `phase17` → `main`
      `--no-ff` merge commit **`5b285d3`**（author GimpelZhang），推送 `origin/main`
      （`17cf7de..5b285d3`）与 `origin/phase17` 成功。
- [x] 终评 `runs_p17/final_gate.json`：F1/F2a/F2b/F3 未达如实、**F4 PASS**；
      archive_checklist **25/25**；closeout_summary merged=true merge_commit=5b285d3。
- [x] 台账结项（`~/robot/pixel2sim_phase17_Complete.md`）；设计终审结论已回执。

## 5. 偏差与外溢记录

1. **P0 off 臂复现事故（det_guard → 精确恢复，design 裁定 A + 用户裁定）**：
   - 现象：off-repro 4/9 非 DINO 非精确 + DINO +0.001123 > B8 1e-3。
   - 根因：P16 P2 臂构建经 symlink 写穿 `runs_p14/p1/arms/combination`（294 文件/
     33 实例，23:29–00:46）+ inst1 共享别名 symlink；`runs_p16/base_arm` 同源受害。
   - 恢复：`runs_p17/p0/off_arm_repaired`（全树 0 symlink，8231 文件 sha256 manifest）；
     源目录不改写（事故证据；用户裁定 P14 不恢复只披露）；修复后 off-repro 全列
     exact（9 项 delta=0，DINO delta=0）。
   - 勘误：`docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`；
     P16 closeout 只读回链注记；P16 P2 污染不确定性记已知限制、不重开。
   - 预防：`copy_run_hardlink` 物化修复 + 单测；臂树禁 symlink（含别名）+ 源
     digest 断言；clean audit symlink-free；archive_checklist 25 项。
2. **P0 冻结 amendments #1**（4 文件：gate/protocol/clean audit/gate 单测；事故恢复/
   收紧，无阈值放宽）；verify ok n_amended=4。
3. **P0 审计判定确认（p2s_design）**：binding 46/55=83.6% → P1 go；placement
   4/55=7.3% → P2a go。
