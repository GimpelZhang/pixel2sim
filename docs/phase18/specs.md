# Phase 18 · P0 规格附录（机读 `runs_p18/p0/specs.json`）

## 1. P1 逐实例几何重建（`src/p2s/perception/instance_fusion.py`）

- **输入**：运行期 SAM3 逐实例可见掩码（`objects/<oid>/evidence/mask/*.npy`）、MoGe 深度
  （`runtime_input/depth` 已由 P8 pairwise scale 对齐，P1 再做 ≤2% 逐视图中位一致性校正）、
  估计相机（运行期 `cameras.json` / `estimated_cameras.json`）。GT 永不进入本模块。
- **尺度对齐**：逐视图跨视图深度中位一致性校正，硬限 ±2%。
- **相机微校正**：目标=仅跨视图深度一致性；逐视图旋转界 ±1.0°/轴、平移界 ±1.5 cm/轴、
  固定尺度；无轮廓/形状/常量/位姿项；逐视图严格改善才接受；独立评测侧相机误差
  before/after 诊断，逐视图劣化（中心或光轴旋转误差升高）即回退该视图；融合一致性劣化
  同样回退。P16 联合拟合不重开。
- **表示**：逐实例可见性加权 TSDF，体素 2 cm（网格超限时自适应 ×1.25 逐步粗化，
  上限 1.6M 体素），截断距离 5 cm；边界带 0.5 m（观测鲁棒 bbox p1–p99 ±0.12 m，
  边界体素强制为正以闭合等值面）；网格边界层强制 outside。
- **可见性加权**：`w_v = mask_pixel_area_v / Σ mask_pixel_area`。
- **遮挡内部填充**：可见面后方（inside mask 且 raw < −trunc）累计 in 票；前方/背景
  自由空间累计 out 票；无表面权重体素按 `w_in > w_out` 填为内部负值（实心化），
  消除薄壳并保持闭合。
- **网格化**：marching cubes（立方体 6 四面体 Kuhn 分解等值面），场做 σ=1.0 体素
  高斯正则化（TSDF 数值细节）；连通域保留 ≥5% 最大域的所有域（CP0b 诊断 A 后
  bug 修正，设计 2026-12-27 批准）；≤64 边界边用 trimesh.fill_holes 封孔。
- **补全**：观测面判定=面质心重投影到 ≥1 视图的有效掩码深度且 |z−depth| ≤6 cm；
  其余面标 `completed`（可视化外壳未见边界）；补全占比上限 30%、总表面积 ≤1.5×
  观测面表面积（门限 35%）。超限→仅保留观测面并记 `untrusted=completion_exceeds_cap`；
  按 §8 untrusted 保留原测量。空掩码/融合失败同样 untrusted 保留原测量。
- **F1 双硬门**：A（≥70%）=合格 GT 实例（GT 可见视图数≥2 且可见率 V≥20%）中语义分配
  映射到成功产出重建网格（ok）的比例；B（≥60%）=合格实例中可见表面重投影覆盖 ≥0.5
  的比例（GT 可见掩码与重建投影轮廓并集加权）；另披露残差中位 ≤5 cm、补全 ≤35%/对象。
- **类别先验**：`fixture_priors`（`src/p2s/measurement/fixture_priors.py`，无监督校准），
  禁 GT 尺寸表。

## 2. P2 事实取自几何（`src/p2s/measurement/facts_from_geometry.py`）

- 从重建网格导出可见率加权 AABB/OBB（中心/尺寸/朝向），写入 `facts.json`
  （`source.kind=inferred, method=reconstruction_geometry`），`fitted_facts.json` 由
  harness 写入（P16 基础设施复用，不重开 P16 机制）。
- **交付链条件修**（P0 三诊断触发：22 对象 |measured−delivered|>0.2 m ≥10）：独立两态
  off=base / on=base+现有 facts 修正 delivered pose（测/交中心一 致化），与 P1+P2 主臂分列。
- 事实来源一致性审计：运行期 facts/程序/scene 产物 GT 标记扫描零命中。

## 3. P3 程序归纳（`src/p2s/dsl/program_from_geometry.py`）

- 程序 S 对重建几何拟合（CEM/Adam 几何损失=Chamfer + 多视图轮廓 IoU + 深度残差，
  可见率加权）；Blender 物化 + twin parity（bbox ≤5 mm、IoU ≥0.97）。
- 防灌水四断言：可见表面重投影 IoU ≥0.90；表面积增幅 ≤1.5×；隐藏内壳/重复面/自交 =0；
  补全面积占比 ≤35%。

## 4. 敏感性 schema（bridge_table.json）

`sensitivity_rows.{loose_union_frozen_formula, strict_cond2_unrecoverable_only,
causal_extent_limited_and_visible_box_biased}` 各含 `n_extent/r_extent_range/
r_extent_obj_value_range/combo_obj_gain_range/combo_obj_value_range/branch`；
`causal_criterion1_only_visible_box_biased = "0/31"`；`n_assign=12`。
