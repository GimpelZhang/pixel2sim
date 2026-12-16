# Phase 5 P9 · 真实照片公开数据集与子集清单

## 数据集

- **主选**：YCB-Video（BOP 格式，`ycbv`），从 BOP/Hugging Face 下载：
  - `ycbv_base.zip`（`/mnt/E/pixel2sim/datasets/ycbv/ycbv_base.zip`）
  - `ycbv_test_bop19.zip`（`/mnt/E/pixel2sim/datasets/ycbv/ycbv_test_bop19.zip`，含 12 个真实测试场景、每场景 75 张 keyframe、深度与 `scene_gt`/`scene_camera`）
- 备选 HomebrewedDB、降级 MVImgNet 未启用（主选下载与位姿均完整）。
- 输入适配：`tools/phase5/ycbv_prepare.py`。BOP 每帧只给物体相对各自相机的位姿；以第 0 帧相机世界系为统一世界系，用首帧共同物体配准其余帧相机：
  `T_world_from_cam_f = T_world_from_obj @ inv(T_cam_f_from_obj)`，OpenCV 约定，平移由毫米换算为米。
  真值（物体清单与逐帧世界位姿）写入输入目录之外的 `ycbv_adapted/<scene>_gt/truth.json`；输入包只有 `rgb/`、`cameras.json`、`scene_meta.json`（观测深度由 MoGe-3 补，与 RoboCasa 场景输入口径一致）。
- 帧范围：每场景 75 张 keyframe 中**均匀取 12 帧**（`np.linspace(0,74,12)` 取整）。所有场景 12 帧配准一致性残差 < 1e-15 m（物体在场景中静止、相机移动）。

## 终选 5 组场景（设计会话 `p2s_design` 2026-12-15 终选）

| # | 序列 | 物体（YCB 类目） | 物体数 | 视角/帧数 | 位姿/深度 | 挑选理由 |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| 1 | 000050 | cracker_box, tomato_soup_can, mustard_bottle, banana, power_drill | 5 | 12 / 75 | 完整 / 完整 | 盒/罐/瓶/果蔬/工具，形状多样主选 |
| 2 | 000055 | master_chef_can, sugar_box, tomato_soup_can, bleach_cleanser, mug, wood_block | 6 | 12 / 75 | 完整 / 完整 | 6 物体上限，圆柱阵列 |
| 3 | 000049 | sugar_box, tuna_fish_can, potted_meat_can, bowl | 4 | 12 / 75 | 完整 / 完整 | 碗类曲面 + 密集罐体 |
| 4 | 000057 | tomato_soup_can, bleach_cleanser, large_marker, extra_large_clamp, foam_brick | 5 | 12 / 75 | 完整 / 完整 | 细长件（marker、clamp）压力测试 |
| 5 | 000051 | master_chef_can, sugar_box, tomato_soup_can, bleach_cleanser, scissors | 5 | 12 / 75 | 完整 / 完整 | 剪刀等薄片不规则件压力测试 |

备选合格序列：000048（5 物体）、000054（5 物体）、000056（4 物体）、000052/000053/000058/000059（3–6 物体）；候选全表见 `/mnt/E/pixel2sim/runs_p5/ycbv_candidates.json`。

## 适配结果

输入目录：`/mnt/E/pixel2sim/datasets/ycbv_adapted/<scene>/`；真值目录：`/mnt/E/pixel2sim/datasets/ycbv_adapted/<scene>_gt/`。
T-1 真值配准残差：5 场景均 < 1e-15 m。

| 序列 | 选帧（原帧号） |
| :--- | :--- |
| 000050 | 620, 651, 682, 751, 1058, 1125, 1192, 1280, 1593, 1695, 1719, 1874 |
| 000055 | 22, 205, 530, 610, 649, 1040, 1049, 1103, 1161, 1543, 1604, 1717 |
| 000049 | 1, 109, 526, 576, 669, 1102, 1172, 1568, 1615, 1677, 2089, 2196 |
| 000057 | 1, 88, 528, 575, 621, 1040, 1073, 1087, 1118, 1549, 1589, 1827 |
| 000051 | 1, 169, 546, 636, 681, 1045, 1092, 1220, 1588, 1650, 1699, 1927 |


## 调用预算预估（运行前报用户确认）

- 方案：tabletop plan prompt（同一 SceneCoordinator、预算与工具面，仅替换 plan prompt：按 12 视角列出桌面上可见的 3–6 个自由物体，free=true；不使用真值作输入；真值只在 `<scene>_gt/truth.json` 用于评分）。
- 预算：coordinator ≤64 calls/场景；每个物体作者 ≤24 calls；每场景 3–6 个物体 → 最坏 64+6×24=208 calls/场景，5 场景最坏 ≤1040 calls；典型估计约 300–600 calls。
- 状态：设计会话已转呈用户确认（2026-12-15）；确认后启动端到端运行。
