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
- [x] off 臂复现校验（`runs_p17/p0/off_arm_reproduction.json`）——**见 §5 偏差记录（P16 base_arm 污染）**。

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

（随实现逐项填写）

## 4. 交付前（P5）

（随收官逐项填写）

## 5. 偏差与外溢记录

（随执行记录；P0 off-repro 事件见 `docs/phase17/protocol.md`/验收报告）
