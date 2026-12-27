# Phase 16 P2 · 拟合链补全（A.2.3 / A.2.1 / A.3.3）

- 任务：F2；机制 `p2_fit_chain`；零模型调用（确定性 optimizer + build）。
- 实现四件：
  1. **每修复轮 harness 重拟合 measured facts**（`src/p2s/agents/fit_chain.py`、
     `scene_coordinator.py`）：修复轮路径强制重入（`_ensure_pose(force=True)` 仅
     修复轮；首建路径不变）；每轮 ledger（对象/参数前后/耗时/parity）写入
     `scene/repair_round_refit_ledger.json`；默认关 `P2S_REPAIR_ROUND_REFIT`；
  2. **fitted facts 覆盖下次 build**（`src/p2s/scene/fitted_facts.py`）：harness
     独占 `fitted_facts.json`（`written_by=harness`、entries 带 value/previous/
     source/views_seen/admitted/admission_reasons/parity_bbox_delta_m）；
     `program.py` build 前后 sha256 不变断言；twin/Blender 共用 values 覆盖源
     （`blender_worker/client.py`）；parity 不过（bbox >5 mm 或 silhouette IoU
     <0.97）拒绝物化并回退默认值记 ledger；默认关 `P2S_FITTED_FACTS_OVERRIDE`；
  3. **搜索范围加宽**（`src/p2s/optimizer/widening.py` + `fit.py`）：2% 端带→区间
     加倍（×2 span，居中于所达边界）、不跨零、≤3 轮 + 末轮重定中；逐常量记录
     `search_widening`；默认关 `P2S_SEARCH_WIDENING`；
  4. **admission hinge 进 CEM 目标**（`src/p2s/optimizer/hinge.py` + `fit.py`）：
     squared hinge、权重等权 1.0（P0 冻结表：mean_iou_gain 0.002 / worst_view_drop
     0.02 / any_view_drop 0.05 / edge_growth 2.0 / pose bounds / param bounds），
     CEM 候选总损失=`total + 1.0 * sum(hinge)`；默认关 `P2S_ADMISSION_HINGE`。
- 上界预注册：拟合贡献 ≤ **+0.022** Obj（Phase 8 w/o fitting 0.122 vs full 0.144；
  论文消融 +0.045 外部参照）；失败判据：五项护栏任一劣化→回退并记「已实现未采纳」，
  或 parity 不过→拒绝物化。
- 臂构建（`runs_p16/p2/arms/p2_fit_chain`，基于组合基臂 `runs_p16/base_arm`；
  `runs_p16/p2/fit_chain_arm_build.json`）：
  - 91 对象重拟合（9 场景，含 layout04 指纹实例）：admitted **40**，failed 0；
  - fitted facts 写入 91；物化 parity 通过 **31**（bbox ~1.0 mm、silhouette IoU
    ≥0.97）；parity 拒绝 **1**（layout02 `island_dishwasher` IoU 0.945）；
  - 加宽应用对象 **4**（layout09）；hinge 目标启用；program.py sha256 全部不变；
  - 重建 `scene.xml`（integrate）后按组合基臂外观层重新注入结构/材质/纹理/光照
    （9/9 场景 reapplied）。
- 两态结果（全量列，9 场景等权；off=`runs_p16/p0/base_arm_eval.json`；on=
  `runs_p16/p2/arm_eval_p2_fit_chain.json`）：

| 指标 | P15 终值 / off 基线 | P2 ON | Δ vs 两态基线 | 护栏 |
| :--- | ---: | ---: | ---: | :---: |
| 全量 Obj@25% | 0.344444 | 0.333333 | **−0.011111** | ✗ |
| 同集 Obj@25% | 0.526316 | 0.508772 | −0.017544 | — |
| 全量 Pair@10cm | 0.057591 | 0.053760 | **−0.003831** | ✗ |
| 同集 Pair@10cm | 0.103448 | 0.086207 | −0.017241 | — |
| 固定分母覆盖 | 47.912415% | 47.861197% | **−0.051218 pp** | ✗ |
| 全量 OCD (cm) | 79.292509 | 79.018481 | **−0.274029** | ✓ |
| 测量残差份额 | 0.819270 | 0.737715 | −0.081556 | — |
| 邻接对偏移中位 (m) | 1.289822 | 1.298375 | +0.008553 | — |
| Scene DINOv3 | 0.6613692（组合臂新测值） | 0.6626877 | **+0.001319** | ✓ |

- 护栏判定：失败指标 `obj_at_25_full / pair_at_10cm_full /
  closed_coverage_fixed_denominator_percent`（OCD 与 DINOv3 改善未抵消三项劣化）
  → 回退，记「已实现未采纳」；F2 机制层**未达如实**。
- P1+P2 分列说明：「P1 单独（仅 pose）」见 `camera_correction.md`；F2 物化常数仅
  在 P2 ON 臂（上表）；P1+P2 组合臂仅在二者均采纳时交付——当前两者均未采纳，
  故无组合交付臂。
- 门禁输入：`runs_p16/p2/fit_chain_summary.json`（`program_sha256_unchanged_all_objects=true`
  → `fitted_facts_harness_only=true`；`two_state_baseline` 双基线；上界 0.022）。
