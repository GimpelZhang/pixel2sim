# Phase 16 验收报告（论文机制补漏轮；归档级）

- 日期：2026-12-26/27；执行：`p2s_worker16`；设计判读：`p2s_design`；用户授权：
  按 Plan 建议全部批准（CP0），范围全量。
- 依据：`~/robot/pixel2sim_phase16_plan.md`（sha256 `6bf5583e…`）；桥表
  `docs/phase16/bridge_table.md`；规格 `docs/phase16/specs.md`；
  `runs_p16/{p0,p1,p2,p3,p4,p5}`、`final_gate.json`；P15 勘误
  `docs/corrections/2026-12-26-p15-arm-attribution-dinov3.md`。

## 1. 总判定

| 验收项 | 判定 | 说明 |
| :--- | :---: | :--- |
| F1 相机校正联合拟合（A.3.3） | **未达如实**（已实现未采纳） | 护栏失败 [Obj/Pair/OCD/DINO]；ΔObj −0.0444，OCD +6.37；上界 +0.0444 预注册 |
| F2 拟合链补全（A.2.3/A.2.1/A.3.3） | **未达如实**（已实现未采纳） | 护栏失败 [Obj/Pair/覆盖]；ΔObj −0.0111，OCD −0.274；上界 +0.022 预注册 |
| F3 问题发现与测量模式（A.2.3/A.2.1） | **未达如实**（两子机制均未采纳） | P3 护栏失败 [覆盖/OCD/DINO]（ΔObj 0）；P4 护栏失败 [Obj/Pair/覆盖/OCD]；critic 9 + author 16 = 25 calls ≤45 |
| F4 终评与收官 v6 | **过**（归档级；见 §6） | 交付臂组合护栏（无采纳→基臂）；真实域不回归；D1 全绿；archive_checklist 全过；用户批准合并后结项 |

**档线（公式一字不动）**：全量 Obj@25% ≥0.42 **且** 交付臂 Scene DINOv3 ≥0.65。
P16 交付臂 = 组合 P15 终态基臂（无 P16 机制通过护栏）：全量 Obj **0.3444**（<0.42，
未达）、DINOv3 **0.6613692**（≥0.65 过）→ **未达论文基线档（预期内；P15 结构性
不可达结论不追溯改判）**。机制层过 ≠ 档线达；本轮四机制全部被护栏拒绝（如实）。

## 2. 三列终表（P15 终值 → P16 终值 → 论文锚点）

| 指标 | P15 终值（全量/同集） | P16 终值（全量/同集） | 论文锚点 |
| :--- | ---: | ---: | :--- |
| Obj@25% | 0.3444（31/90）/ 0.5263 | **0.3444（31/90）/ 0.5263**（交付臂=基臂；四机制均拒） | 0.197 / **0.419** / 0.583 / 0.685 |
| Pair@10cm | 0.0576 / 0.1034 | **0.0576 / 0.1034** | 0.005 / 0.176 / 0.284 |
| OCD (cm) | 79.2925 / 81.7818 | **79.2925 / 81.7818** | 56.9 / 22.5 / 15.6 |
| 测量残差份额 | 0.8193 | **0.8193** | — |
| 邻接对偏移中位 (m) | 1.2898 | **1.2898** | 阈值 ≤0.08 |
| 固定分母覆盖 | 47.9124% | **47.9124%** | ≥60% |
| Scene DINOv3 | 0.6584620916（P15 勘误：F2 外观臂族常数，非 combo 实测） | **0.6613691568**（组合基臂新测值；过地板 0.658462；与 F2 源 0.6587149 差 +0.00265 已归因） | 0.761 / 0.863 |
| 合成 ΔE / lighting | 24.3037 / 9/9 | **24.3037 / 9/9**（P4 交付臂，P16 未改外观） | ≤20 / 全过 |
| 真实域 YCB C5 | 4/5 | **4/5**（不回归维持，沿用 v11） | ≥3/5 |
| 真实域 lighting / ΔE | 5/5（0.0760）/ 37.6273 | **5/5（0.0760）/ 37.6273** | all-pass / ≤28 |
| 规划三列（管线/冷启/裸） | 1.0 / 0.5417 / 0.352 | **1.0 / 0.5417 / 0.352** | 管线 ≥0.9；裸披露 |
| D1 回归 | 784 passed/30 skipped | **811 passed/30 skipped/0 failed ×2** | compare ok |

## 3. 逐机制两态表（off=组合 P15 终态基臂；五项护栏 vs 两态基线）

| 机制 | 判据 | off 基线 | ON 臂 | Δ vs 基线（Obj / Pair / 覆盖 / OCD / 残差份额 / DINO） | 护栏 | 采纳 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| P1 相机校正 | 五项护栏均不劣 | 基臂实测 | `runs_p16/p1/arms/p1_camera_correction` | **−0.0444** / **−0.0374** / +0.2737pp / **+6.3720** / −0.1218 / **−0.00460**（DINO 0.656772 <绝对地板） | 失败 [Obj,Pair,OCD,DINO] | **拒绝**（已实现未采纳） |
| P2 拟合链 | 同上 | 基臂实测 | `p2_fit_chain` | **−0.0111** / **−0.00383** / **−0.0512pp** / −0.2740 / −0.0816 / +0.00132 | 失败 [Obj,Pair,覆盖] | **拒绝**（已实现未采纳） |
| P3 问题发现 | 同上 | 基臂实测 | `p3_issue_discovery` | 0.0000 / 0.0000 / **−0.1802pp** / **+0.1779** / −0.00027 / −0.00004 | 失败 [覆盖,OCD,DINO] | **拒绝**（已实现未采纳） |
| P4 测量模式 | 同上 | 基臂实测 | `p4_measurement_modes` | **−0.0111** / **−0.0101** / **−0.4171pp** / **+4.7102** / −0.00111 / +0.00108 | 失败 [Obj,Pair,覆盖,OCD] | **拒绝**（已实现未采纳） |

- 交付臂组合：采纳集合 = ∅ → 交付臂 = 组合基臂 `runs_p16/base_arm`（零 P16 改动）；
  `delivery_arm_guardrail_passed=true`（基臂自身五项等于两态基线）。
- 上界预注册与实测：P1 预注册 +0.0444 / 实测 ΔObj −0.0444；P2 预注册 +0.022 /
  实测 −0.0111；P3 预注册 +0.022 / 实测 0；P4 预注册 +0.022 / 实测 −0.0111。
- 预算：实际 receipts = **25**（P3 critic 9 + Object Author 16；P1/P2/P4 0；
  P5 真实域不重跑 0）≤ 典型 485 / 最坏 ≤1,000；修复轮 0（>3 熔断未触）、重跑 0。

## 4. 机制实现与证据索引

- P1：`docs/phase16/camera_correction.md`；`runs_p16/p1/camera_correction_summary.json`、
  `arm_eval_p1_camera_correction.json`、`camera_correction_diag.json`、
  `camera_correction_arm_build.json`。
- P2：`docs/phase16/fit_chain.md`；`runs_p16/p2/fit_chain_summary.json`、
  `arm_eval_p2_fit_chain.json`、`fit_chain_arm_build.json`、各对象
  `fitted_facts.json` / `repair_round_refit_ledger.json`。
- P3/P4：`docs/phase16/issue_discovery.md`、`docs/phase16/measurement_modes.md`；
  `runs_p16/p3/issue_discovery_summary.json`、`arm_eval_p3_issue_discovery.json`、
  `issue_discovery_arm_build.json`；`runs_p16/p4/measurement_modes_summary.json`、
  `arm_eval_p4_measurement_modes.json`、`measurement_modes_arm_build.json`。
- 基臂与 off 臂复现：`runs_p16/p0/base_arm_manifest.json`、`base_arm_eval.json`、
  `base_arm_reproduction.json`、`base_arm_clean_audit.json`、
  `base_arm_dino_attribution.json`；`runs_p16/p1/off_arm_reproduction.json`
  （passed；旧 combo_p15 失败记录保留 `off_arm_reproduction_combo_p15_failed.json`）。
- 组合基臂材料化：`combination_p15` 几何（四几何指标 delta=0）+ F2
  `delivered_arm` room 结构 + 逐 geom procedural 材质/纹理 + 校准光照；清洁五查
  9/9（含指纹边界与 P16 boundary）；映射 0 未映射；两侧 sha256 入 manifest。

## 5. 负结果索引与 P5 产物

- `runs_p16/p5/negative_results_index.json`：四机制护栏拒绝（已实现未采纳）、
  机制增量（含 0 增量）、档线未达预期；全部链接 execution_deviations/corrections。
- `runs_p16/p5/mechanism_summary.json`（result_table + guardrail_adoption_log）、
  `inheritance_matrix.json`、`real_domain_non_regression.json`（passed=true，
  C5 4/5、lighting 5/5、ΔE 37.627≤37.63；交付臂未变→不重跑）、
  `budget_receipts.json`（total 25）、`phase17_recommendations.json`。
- 负结果披露（如实）：四机制全部未达护栏门槛——P1 相机校正劣化摆放；
  P2 fitted-facts 物化改变几何导致 Obj/Pair/覆盖轻微劣化（OCD/DINO 改善未抵消）；
  P3 新对象（critic 命名的 countertop_red_pot / potted_plant，非 coffee_machine）
  入场景带来覆盖/OCD/DINO 轻微劣化、unplanned 2 件未修复；P4 mask 扫掠 footprint 与
  inferred yaw 调整带来摆放劣化。相关实现保留在分支（默认关）供后续范式参考。

## 6. 终评、D1、冻结与合并证据

- 终评：`runs_p16/final_gate.json`（由 `tools/phase16/final_gate.py` 读取冻结
  `configs/gate_p16.yaml` 与 `runs_p16/final_gate_inputs.json` 生成）→
  **F1 未达、F2 未达、F3 未达（硬，如实）、F4 过**。
- 最终 D1：watchdog `p16-d1-final`（worktree@最终代码 commit；两跑 + compare
  `regression_p16/final/comparison.json`，rc=0，3331.4 s）：
  - run1/run2 各 **811 passed / 30 skipped / 0 failed**（collected 841；790 +
    21 P16 新单测）；benchmark 30/30、scenes 5/5、objects 20/20（physics 10/20）；
    compare **ok=true**（notes 空）。
- 冻结校验：`docs/phase16/freeze_verify.json` → ok=true，9 文件，5 amended
  （amendment #1：双基线语义澄清/收紧 + F3 collector 接线 + 单测同步；无阈值放宽）。
- 用户批准与合并（2026-12-27）：AskUserQuestion 用户选择「批准合并并推送」；
  `phase16` → `main` `--no-ff` merge commit **`648cba2`**（author GimpelZhang）；
  推送 `origin/main`（`0f17c34..648cba2`）与 `origin/phase16` 成功。
- 终评结果（`runs_p16/final_gate.json`）：**F1 未达、F2 未达、F3 未达（硬，如实）、
  F4 过**（archive_checklist 20/20 全过；closeout_paper_tier=not_achieved；
  user_approval_before_merge=true；merged_to_main=true）。
- P15 记录勘误（用户裁定只读勘正注记）：`docs/corrections/2026-12-26-p15-arm-attribution-dinov3.md`；
  P15 closeout/acceptance/gate_p15 只追加只读注记；P15 判定/档线不变。
- **Phase 8–15 封存判定不追溯改判**：本阶段不改变 P8–P15 任何既有判定与终值；
  P16 四机制均未采纳，交付臂为组合 P15 终态基臂；P15 结构性不可达结论维持。

## 7. 执行偏差与补正

1. **P15 DINOv3 取数错臂 + 五臂护栏常数钉死假过（勘误）**：off 臂复现校验失败仅
   DINO 一项（combo_p15 fresh 0.5654023 vs 0.6584620916；几何 9 项精确复现）。
   根因：`ef683a2` `assignment_eval.py::_guardrail` 把基线常数灌入候选臂 DINO，
   `collect_gate_inputs` 回喂封存值。补正：用户裁定只读勘误（§6）；裁定 A 材料化
   组合 P15 终态基臂（几何 delta=0、清洁五查 9/9、DINO 新测 0.6613692 过地板、
   与 F2 源 +0.00265 已归因）；裁定 (i) 双基线语义 amendment（绝对地板不变 +
   两态对照基线 off 臂实测）。
2. **P1 相机误差诊断**：初版直接比较运行时/GT 相机矩阵（跨帧系 135°）→ 修正为
   各侧自身 Umeyama 对齐后计角差/平移差（0.35–1.5° / 0.018–0.058 m 与 Phase 8
   一致）；仅评测侧披露，未回喂。
3. **P2 parity 检查**：初版用证据相机+深度阈值（MuJoCo 背景深度≈45.2<50）导致
   轮廓 IoU 误低；修正为 canonical 相机（由 twin bbox 生成 4 视角）+ MuJoCo 分割
   视觉 geom 掩码 + twin 精确顶点 bbox（~1 mm）→ 31/32 物化通过、1 例真实拒绝
   （island_dishwasher IoU 0.945）；同时修正 fitted 数值 float64→float32 栅格。
4. **P3 issue discovery 对齐**：初版未区分模型覆盖（远背景深度）且未处理 MoGe
   尺度gauge（中位残差 ~0.26–0.63 m）→ 修正为分段覆盖 + 逐视图稳健仿射对齐 +
   自适应深度不一致容差、floor/wall 相对阈值；Object Author 导入修复（Budget 在
   registry），2 新对象真实 authored；receipts 25。
5. **P4 horizontal_top**：加入跨视图 top 高度/footprint 面积一致性滤波；评估适用
   集由确定性类别+mask 支持选出；inferred yaw 仅用于无 measured yaw 的副本。
6. **基线/阈值**：绝对地板 DINOv3 0.6584620916108925、档线公式 0.42/0.65 一字
   未动；`gate_p16.yaml`/`protocol.md` 仅澄清 amendment（双基线），记录在
   `docs/phase16/p0_freeze.json::amendments`（5 amended，verify ok）。
7. **真实域**：交付臂无机制采纳、P1–P4 默认关，真实域 v11 管线默认路径未变 →
   不重跑（CP2 确认），沿用 v11 终值（C5 4/5、lighting 5/5、ΔE 37.6273）。
