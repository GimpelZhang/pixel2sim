# Phase 16 P4 · 测量模式补全（论文 A.2.1）

- 任务：F3 的测量模式子机制 `p4_measurement_modes`；零模型调用（确定性测量）。
- 实现（`src/p2s/measurement/measure_modes.py` + `backend.measure` 分派 +
  `scene_coordinator` 规划声明归一化）：
  - `measure_mode ∈ {object, horizontal_top, repeated_kind}`；legacy `perceived`→
    `object`（写 `measure_mode_raw`）；规划声明为主（A.2.1 字面），确定性校验可降级
    并记原因（`repeated_kind_count_lt_2` / `horizontal_top_not_supported`）；
  - **horizontal top**：`measure_horizontal_top` 对每视图取顶部 slat 的 mask 点云
    （沿 camera rig up；top band 0.04 m），按跨视图一致性过滤（top 高度差 ≤0.15 m、
    footprint 面积在 0.3–3× 中位内）后对投影 footprint 取中位扫掠，输出新 bbox，
    经 `_shift_facts_and_pose` 更新 facts 与 pose（位移上限 0.5 m，越界降级）；
  - **repeated kind**：`inventory_repeated_kind` 全视图清点同类副本 → 行分组
    （水平间隙 ≤1.5 m，主方向 PCA）→ count / spacing_m / facing_deg / positions /
    yaws / yaw_sources（有 `yaw_rad+views` 标 measured，否则朝向行中心推断并标
    inferred）；inferred yaw 写回 pose rpy[2]；
  - 臂场景维护使用 `tools/phase16/arm_scene.py::update_scene_object_poses`，保留
    组合基臂 room 结构 + F2 外观/纹理/光照层。
- 臂构建（`runs_p16/p4/arms/p4_measurement_modes`；`measurement_modes_arm_build.json`）：
  - 确定性适用集：类别关键词 + mask 支持 top → 各场景 horizontal_top 应用
    3–7 对象；repeated_kind 行 EOI：layout03（2 柜 inferred 1）、layout04（2 柜
    inferred 1）、layout05（3 柜 measured）、layout06（2 柜 inferred 1）→ 3 个
    inferred yaw 应用；其余场景无同行副本；
  - 降级：不合规声明记原因（deterministic validation）。
- 两态结果（全量列；off=`runs_p16/p0/base_arm_eval.json`；on=
  `runs_p16/p4/arm_eval_p4_measurement_modes.json`）：

| 指标 | P15 终值 / off 基线 | P4 ON | Δ vs 两态基线 | 护栏 |
| :--- | ---: | ---: | ---: | :---: |
| 全量 Obj@25% | 0.344444 | 0.333333 | **−0.011111** | ✗ |
| 同集 Obj@25% | 0.526316 | 0.508772 | −0.017544 | — |
| 全量 Pair@10cm | 0.057591 | 0.047490 | **−0.010101** | ✗ |
| 同集 Pair@10cm | 0.103448 | 0.086207 | −0.017241 | — |
| 固定分母覆盖 | 47.912415% | 47.495294% | **−0.417121 pp** | ✗ |
| 全量 OCD (cm) | 79.292509 | 84.002684 | **+4.710175** | ✗ |
| 测量残差份额 | 0.819270 | 0.818164 | −0.001106 | — |
| 邻接对偏移中位 (m) | 1.289822 | 1.277098 | −0.012723 | — |
| Scene DINOv3 | 0.6613692 | 0.6624511 | +0.001082 | ✓ |

- 护栏判定：失败指标 `obj_at_25_full / pair_at_10cm_full /
  closed_coverage_fixed_denominator_percent / ocd_cm_full` → 回退，记「已实现未采纳」；
  F3 测量模式子机制**未达如实**（DINO 微升与邻接略降未抵消四项几何劣化）。
- 门禁输入：`runs_p16/p4/measurement_modes_summary.json`。
