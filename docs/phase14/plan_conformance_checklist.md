# Phase 14 计划一致性检查清单（P0 模板，随任务交付逐项填写）

目的：落实 Phase 14 计划「一致性义务」，防止按旧版计划执行或门禁/文档与计划漂移。

- 计划：`~/robot/pixel2sim_phase14_plan.md`
- 计划 sha256：`5ace719afe37c1ca4b84f5faed267178ca23838df099c509f6b776fbc128896e`
- 计划 mtime：`2026-12-25 21:42:46 +0800`
- worker 启动时间：`2026-12-25T21:53:00+08:00`（晚于计划 mtime；开工后计划未变）
- 台账：`~/robot/pixel2sim_phase14_Complete.md`

## 1. 开工前（P0 冻结前）

- [x] 记录 plan `stat` mtime 与 worker 启动时间：计划 21:42:46，启动 21:53:00；
      P0 冻结采用该版本（sha256 `5ace719a…`）。
- [x] 条款 → 任务/门禁/文件 对照表（见 §2–§4 下表）。
- [x] 每个门禁字段写明公式/分母/聚合/双条件（`configs/gate_p14.yaml` +
      `docs/phase14/protocol.md` §1–§2）。
- [x] CP0 预算/交付物与 `gate_p14.yaml::budget` 一致（典型 552 / 最坏 1000；
      receipts 口径；熔断条件一致）。

## 2. §1 验收项 → 门禁字段映射

| 条款 | 硬/软 | gate_p14.yaml 字段 | 任务 | 工具/证据 |
| :--- | :--- | :--- | :--- | :--- |
| F1① Obj@25% ≥0.42 / ≥0.50（全量列） | 硬/软 | `F1.gates.obj_at_25` | P1 | `tools/phase14/entity_eval.py` |
| F1② 固定分母覆盖 ≥60% | 硬 | `F1.gates.closed_coverage_fixed_denominator_percent` | P1 | 同上 |
| F1③ 测量份额 ≤0.65 | 硬 | `F1.gates.measurement_residual_share` | P1 | 同上 |
| F1④ GT 未匹配分解闭环（90 对象+迁移矩阵） | 硬 | `F1.gates.gt_unmatched_decomposition` | P0/P1 | `tools/phase14/gt_unmatched_audit.py` |
| F1⑤ 实体分裂物化 ≥3/5（单测+日志） | 硬 | `F1.gates.entity_split_materialized` | P1 | `src/p2s/scene/entity_split.py` |
| F1⑥ Pair ≥0.12 且邻接 ≤8cm | 硬 | `F1.gates.pair_at_10cm`、`F1.gates.adjacency_pair_offset_median_m` | P1 | `tools/phase14/entity_eval.py` |
| F2① 清洁 Scene DINOv3 ≥0.65 | 硬 | `F2.gates.scene_dinov3` | P2 | `tools/phase14/texture_v2_eval.py` |
| F2② 合成 ΔE ≤20 | 硬 | `F2.gates.material_delta_e_synth` | P2 | 同上 |
| F2③ 合成 lighting 全场景过（同臂） | 硬 | `F2.gates.lighting_boundary_all_scenes_passed` | P2 | 同上 |
| F2 先验库留出 ≤0.15 + 四查/RSI/覆盖回退 | 硬 | `F2.gates.texture_prior_library` 等 | P2 | `src/p2s/appearance/texture_prior.py` |
| F3① YCB C5 ≥4/5（目标 000055/000057） | 硬 | `F3.ycb_c5` | P3 | `tools/phase14/real_v10_eval.py` |
| F3② lighting 5/5 维持 | 硬 | `F3.lighting_boundary` | P3 | 同上 |
| F3③ 材质 ΔE ≤28 | 硬 | `F3.material_delta_e` | P3 | 同上 |
| F3④ 规划三列纪律延续 | 硬 | `F3.plan_stability` | P3 | `tools/phase14/cold_start_plan_eval.py` |
| F3⑤ OBB 门控矩阵沿用 | 硬 | `F3.obb_trust_gate` | P3 | `src/p2s/scene/obb_gate.py` + 单测 |
| F4 方法臂净增益 ≥+0.05（全量列） | 硬 | `F4.gates.net_gain_full_obj_at_25` | P4 | `tools/phase14/method_arm_eval.py` |
| F5 终评/收官 v4/D1/冻结/合并 | 硬 | `F5.completion_checks` | P5 | `tools/phase14/closeout.py` |

## 3. §6 仓库文件 → 任务映射

| 路径 | 任务 | 状态 |
| :--- | :--- | :--- |
| `tools/phase14/gt_unmatched_audit.py` | P0/P1 | 已完成（90 GT 分解闭环、基线+交付臂、迁移矩阵） |
| `src/p2s/scene/entity_split.py` | P1 | 已完成（5/5 提案几何物化、12 闭合子网格、单测+日志） |
| `src/p2s/scene/entity_merge.py`（扩展） | P1 | 已完成（护栏 ≤0.25 m；merge_refine 臂护栏通过） |
| `src/p2s/scene/entity_adjacency.py` | P1 | 已完成（4 规则+消融；护栏回退如实） |
| `src/p2s/appearance/photometric_calib.py` | P2 | 已完成（逐场景色参+照明拟合 5 轮） |
| `tools/phase14/method_arm_eval.py` | P4 | 已完成（净增益 0.0000 < 0.05 未达如实） |
| `configs/gate_p14.yaml`、`docs/phase14/protocol.md`、`docs/phase14/p0_freeze.json` 等 9 文件冻结 | P0 | 冻结（verify ok，9 文件 0 amended） |

## 4. 交付前（P5）

- [x] `tools/phase14/verify_freeze.py` ok（9 文件，0 amended）
- [x] 重跑 `collect_gate_inputs.py` + `final_gate.py`，逐条核对 FAIL/PASS 理由：
      F1 未达（①②③⑥）、F2 未达（②④ + 覆盖冻结口径披露）、F3 未达（③ ΔE）、
      F4 未达（净增益 0.0000）、F5 过（最终 D1 已 ok=true：731 passed / 30 skipped /
      0 failed，collected 761，compare ok；user_approval_before_merge=true、
      merged_to_main=true、merge_commit=8814a85）
- [x] 偏差审计附录（验收报告 §7：CP1/CP2 判读、已物化未采纳、有界强度扫掠
      STOP、覆盖基线冻结披露、P3 外观护栏、v9 缓存+冷启动 10 calls、P4 0.0000）
- [x] 用户批准（2026-12-25 AskUserQuestion「批准合并并推送」）后合并（merge commit
      `8814a85`）并推送；终评 F1–F4 未达如实、F5 过；台账机读项全勾选；watchdog
      `state=done`

## 5. 交付状态摘要（P5）

- F1 硬未达（①②③⑥ 未达；④ 分解闭环过、⑤ 已物化 5/5 / 已采纳 0 过）；F2 硬未达
  （①③ 过；②④ 未达；⑤ 覆盖冻结口径披露）；F3 硬未达（①②④⑤ 过；③ ΔE 34.85
  未达；C5 5/5 里程碑）；F4 硬未达（净增益 0.0000<0.05）；F5 过（最终 D1 ok、用户批准、合并 `8814a85`）。
- 收官评估 v4：未达论文基线档（Obj 0.3333<0.42 未达；DINOv3 0.6585≥0.65 达标）。
- 预算实际 10 receipts（冷启动 10；规划 0；纹理扩样 +62 无调用）；典型 552 / 最坏
  ≤1,000。
