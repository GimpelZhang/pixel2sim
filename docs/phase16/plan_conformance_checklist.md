# Phase 16 计划一致性检查清单（P0 模板，随任务交付逐项填写）

目的：落实 Phase 16 计划「一致性义务」，防止按旧版计划执行或门禁/文档与计划漂移。

- 计划：`~/robot/pixel2sim_phase16_plan.md`
- 计划 sha256：`6bf5583e9bd9338927fde9b9b3c0cc1269f8bf853dc40e421e7ae4e3fabfb5a1`
- 计划 mtime：`2026-12-26 20:08:55 +0800`
- worker 启动时间：`2026-12-26T20:14:25+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase16_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间：计划 20:08:55，启动 20:14:25；
      P0 冻结采用该版本（sha256 `6bf5583e…`）。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4 下表）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p16.yaml` +
      `docs/phase16/protocol.md` §1–§2）。
- [x] CP0 预算/交付物与 `gate_p16.yaml::budget` 一致（典型 ~485 / 最坏 ≤1,000；
      receipts 口径；P1/P2/P4 零模型调用；P3 critic ≤45 calls + author 10–20；
      P5 真实域条件重跑 340/700；off 臂复现校验入协议）。
- [x] P0 冻结与设计复审：`93e313a` 通过（bridge_table/specs 逐字、20 条 archive_checklist、
      attached_files 哈希、freeze_verify ok、n_amended=0；设计会话 P0 冻结完毕确认）。
- [x] CP1（P1+P2 后送 `p2s_design` 2026-12-27）：P1/P2 两态+护栏如实（均护栏拒绝、
      已实现未采纳、F1/F2 未达如实）；off=组合基臂双基线语义确认。
- [x] CP2（P5 前送 `p2s_design` 2026-12-27）：P3/P4 两态如实（均拒绝）；交付臂
      =组合基臂（无机制采纳）；真实域不重跑（交付臂未变、v11 维持）确认。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 门禁字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- |
| F1① 相机校正实现（±2°/±3cm，同一 twin search） | `F1.gates.implementation` | P1 | `src/p2s/optimizer/{params,fit}.py` |
| F1② 两态（关/开）全量列五项护栏不劣于 P15 基线 | `F1.gates.two_state` + `guardrail` | P1 | `tools/phase16/mechanism_eval.py` |
| F1③ 如实报告 Obj/Pair/OCD/份额/覆盖增量 | `F1.gates.honest_reporting` | P1 | `runs_p16/p1/camera_correction_summary.json` |
| F1④ 上界预注册 +0.0444 | `F1.prereg.upper_bound_obj_gain` | P0 | `docs/phase16/bridge_table.md` |
| F2① 每修复轮重拟合/fitted facts 覆盖/加宽/hinge | `F2.gates.implementation` | P2 | `src/p2s/optimizer/fit.py`、`src/p2s/agents/scene_coordinator.py` |
| F2② 两态+五项护栏 | `F2.gates.two_state` + `guardrail` | P2 | `runs_p16/p2/fit_chain_summary.json` |
| F2③ 上界预注册 +0.022 | `F2.prereg.upper_bound_obj_gain` | P0 | `docs/phase16/bridge_table.md` |
| F3① shape discovery/escapes/camera check/horizontal top/repeated kind | `F3.gates.implementation` | P3/P4 | `src/p2s/scene_loop/*`、`src/p2s/measurement/*` |
| F3② 两态+五项护栏（P3/P4 独立开关） | `F3.gates.two_state` + guardrail | P3/P4 | `runs_p16/{p3,p4}/*_summary.json` |
| F3④ 上界预注册 +0.022（unplanned 2 件） | `F3.prereg.upper_bound_obj_gain` | P0 | `docs/phase16/bridge_table.md` |
| F4 交付臂组合护栏 | `F4.delivery_arm_combination` | P5 | `runs_p16/p5/mechanism_summary.json` |
| F4 真实域不回归（C5≥4/5、lighting 5/5、ΔE≤37.63） | `F4.real_domain_non_regression` | P5 | `runs_p16/p5/real_domain_non_regression.json` |
| F4 D1 全绿 + archive_checklist + 收官 v6 + 合并 | `F4.archive_checklist` / `completion_checks` | P6 | `tools/phase16/final_gate.py` |

## 3. §6 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `src/p2s/optimizer/{camera_correction,params,fit}.py` | P1 | 已实现（默认关；单测 7 passed；两态待评） |
| `src/p2s/optimizer/{hinge,widening}.py`、`src/p2s/scene/fitted_facts.py`、`src/p2s/agents/fit_chain.py`、`scene_coordinator.py` | P2 | 已实现（默认关；单测通过；两态待评） |
| `src/p2s/scene_loop/issue_discovery.py`、`monitor.py`、`copy_pose.py`、`scene_fixtures.py` | P3 | 已实现（接线：untrusted 视图排除 copy fit/frame check；escapes owner=room 入修复轮分派；critic ≤5 calls/scene；两态待评） |
| `src/p2s/measurement/measure_modes.py`、`backend.py` | P4 | 已实现（horizontal_top mask 扫掠；repeated_kind 全视图清点；measure_mode 三值+降级；两态待评） |
| `configs/gate_p16.yaml`、`docs/phase16/protocol.md`、`p0_freeze.json` | P0 | 冻结（93e313a；verify ok，n_amended=0） |
| `tools/phase16/` | 评估/收官工具 | P0/P1–P4 评估/臂构建/汇总工具已建 |

## 4. 交付前（P6）

- [x] 最终 D1：watchdog `p16-d1-final` rc=0（3331.4 s），run1/run2 各 811
      passed/30 skipped/0 failed（collected 841），benchmark 30/30、scenes 5/5、
      objects 20/20，compare ok=true（`regression_p16/final/comparison.json`）
- [x] `tools/phase16/verify_freeze.py` ok（9 文件；5 amended 全为澄清/收紧，无
      阈值放宽；amendment #1 双基线语义/collector 接线/单测同步）
- [x] 重跑 `collect_gate_inputs.py` + `final_gate.py`（F1/F2/F3 未达如实、F4 过）
- [x] archive_checklist 全过（含最终 D1 compare ok、用户批准与合并）
- [x] 偏差审计（验收报告 §7）：P15 勘误、组合基臂、P1 诊断、P2 parity、P3 对齐/
      容差/author、P4 一致性、双基线 amendment、真实域不重跑
- [x] P5 产物全备（mechanism_summary/negative_results_index/execution_deviations/
      inheritance_matrix/budget_receipts/real_domain_non_regression/
      phase17_recommendations）
- [x] 用户批准（AskUserQuestion「批准合并并推送」）后合并 `phase16` → `main`
      （--no-ff，merge commit `648cba2`，author GimpelZhang）并推送 main+phase16；
      终评 `runs_p16/final_gate.json`：F1/F2/F3 未达、F4 过、archive_checklist 20/20；
      台账机读项全勾选；watchdog `state=done`

## 5. 交付状态摘要（P6）

- F1/F2/F3 机制层全部未达如实：P1（已实现未采纳，Obj −0.0444/OCD +6.37/DINO
  −0.0046）、P2（已实现未采纳，Obj −0.0111/Pair −0.0038/覆盖 −0.051pp）、
  P3（已实现未采纳，覆盖 −0.180pp/OCD +0.178/DINO −0.00004/Obj 0）、P4（已实现未采纳，
  Obj −0.0111/Pair −0.0101/覆盖 −0.417pp/OCD +4.71）。
- 交付臂=组合 P15 终态基臂（几何四指标 delta=0；DINO 新测 0.6613692 过地板；
  清洁五查 9/9；manifest 双侧 sha256 齐）。
- F4 过（归档级）：真实域不回归（C5 4/5、lighting 5/5、ΔE 37.627≤37.63）；
  最终 D1 全绿（见 acceptance §6）；archive_checklist 全过；P15 勘误只读注记
  （用户裁定）；档线未达（Obj 0.3444<0.42；DINO 0.66137≥0.65）。
- 预算 receipts=25 ≤ 典型 485/最坏 1000；Phase 17 双建议：继续未触发、建议封存。
