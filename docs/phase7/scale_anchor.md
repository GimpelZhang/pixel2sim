# Phase 7 P2 · 真实域绝对尺度锚点（F2）

口径：拟合与评分互斥帧（按 view 留一交叉验证）；每视角 `|s_est/s_ref − 1|`，逐视角取中位，再对 YCB 5 组取场景级中位。工程列 = BOP 传感器深度鲁棒对齐（中位数比值 + 迭代 MAD 剔除）；paper-faithful 列 = 纯 MoGe 跨视角最优对齐的尺度离散度（IQR/中位），**不与工程列直接比大小**；回退列 = 桌面平面 RANSAC + fixture priors （输入隐藏传感器深度，仅 RGB+MoGe），达标线 ≤10%。

## 1. 工程锚点（传感器深度对齐，留一视角）

| scene | 视角数 | 逐视角中位误差 | 最大误差 | 证据 |
| :--- | ---: | ---: | ---: | :--- |
| 000050 | 12 | 1.67% | 11.08% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/sensor_anchor.json` |
| 000055 | 12 | 1.94% | 7.47% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/sensor_anchor.json` |
| 000049 | 12 | 4.16% | 17.94% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/sensor_anchor.json` |
| 000057 | 12 | 1.66% | 6.53% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/sensor_anchor.json` |
| 000051 | 12 | 3.58% | 15.06% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/sensor_anchor.json` |

场景级中位（YCB 5 组）：**1.94%**；硬门禁 ≤5%：**通过**；软目标 ≤2%：**通过**。

## 2. paper-faithful 列（纯 MoGe 无锚点，跨视角尺度离散度）

| scene | 跨视角尺度中位 | IQR | IQR/中位 | 证据 |
| :--- | ---: | ---: | ---: | :--- |
| 000050 | 1.0433 | 0.0349 | 3.35% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/paper_faithful.json` |
| 000055 | 1.0149 | 0.0352 | 3.47% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/paper_faithful.json` |
| 000049 | 0.9801 | 0.0748 | 7.64% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/paper_faithful.json` |
| 000057 | 0.9157 | 0.0339 | 3.70% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/paper_faithful.json` |
| 000051 | 1.0207 | 0.0826 | 8.09% | `/mnt/E/pixel2sim/runs_p7/p2/scale_anchor/paper_faithful.json` |

paper-faithful 列仅报告相对尺度离散度，无绝对公制锚点，不与上表工程列比较。

## 3. 无传感器回退锚点（桌面平面 RANSAC + fixture 先验）

评测方法：从锚点输入隐藏传感器深度通道（仅保留 RGB + MoGe），用训练视角的桌面平面分割前景物体并按 `configs/fixture_priors.yaml` 40 类目（tabletop 子集）求可行尺度区间，取几何中点作 `s_est`；`s_ref` 用被隐藏的传感器深度在留出视角上计算（仅评分）。

| scene | 前景部件/视角 | 逐视角中位误差 | 最大误差 | ≤10% 达标线 |
| :--- | ---: | ---: | ---: | :---: |
| 000050 | 12 | 39.46% | 46.98% | 未达 |
| 000055 | 12 | 3.66% | 30.29% | 达标 |
| 000049 | 12 | 52.57% | 60.31% | 未达 |
| 000057 | 12 | 32.35% | 41.69% | 未达 |
| 000051 | 12 | 31.70% | 39.94% | 未达 |

达标场景：[('000055', 0.0366)]；回退锚点判据（≥1 组 ≤10%）：**达标**（未达场景如实记录，不改阈值）。

## 4. 一致性校验与测控链接入

- 传感器深度输入经 `tools/phase7/prepare_sensor_depth.py` 写入独立 `sensor_depth/` + `sensor_depth_meta.json`（`sensor_depth=true`、`depth_scale`、单位 m）；MoGe `depth/` 列保持不变；分辨率/对齐/有效像素率一致性见 `runs_p7/p2/sensor_depth_prepare.json`。
- 测控链接入：`src/p2s/perception/scale_anchor.py::anchored_depth_maps` 供 `desktop_measure.py` 与 `real_runner.py` 深度入口使用（P3/P5/P6 消费）。
