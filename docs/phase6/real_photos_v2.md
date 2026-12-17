# Phase 6 P3 · 真实照片复评（YCB-Video + HomebrewedDB）

口径：输入包仅 RGB + 相机 + MoGe 深度（无传感器深度、无真值）；真值仅在输入外用于
评分。每场景同时记录**记录口径**（规划/导出物体数、调用、墙钟、修复轮/预算停止）
与 **C4/C5 门禁口径**（可执行率、P-Pen%、checked 对、最大穿透、交互、C5 通过）；
不达标如实报告，阈值不变。

## 三列汇总对照

| 数据列 | 场景数 | 规划物体 | 导出物体 | 可执行率 | C5/场景门禁通过 | 交互通过 |
| :--- | ---: | ---: | ---: | ---: | :---: | ---: |
| YCB 复评 v2 | 5 | 25 | 25 | 1.000 | 0/5 (0/5 scene) | 5/5 |
| HomebrewedDB v2 | 5 | 22 | 22 | 1.000 | 0/5 (0/5 scene) | 5/5 |
| YCB 首轮（Phase5） | 5 | 26 | 20 | 0.769 | 1/5 (1/5 scene) | 5/5 |

| 数据列 | 调用合计（有记录场景） | 墙钟合计 s（有记录场景） | 崩溃恢复场景 |
| :--- | :---: | ---: | ---: |
| YCB 复评 v2 | 710 (5 场) | — (0 场) | 5 |
| HomebrewedDB v2 | 732 (5 场) | — (0 场) | 5 |
| YCB 首轮（Phase5） | 113 (1 场) | 4498.7 (1 场) | 0 |

## YCB-Video Phase 6 复评 v2

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | 交互 | 场景门禁 | C5 | 恢复 | 修复轮 | 备注/预算停止 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | :--- |
| 000050 | 5 | 5 | 1.000 | 147 | — | 10.714 | 28 | -0.072 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000055 | 6 | 6 | 1.000 | 174 | — | 52.381 | 21 | -0.133 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000049 | 5 | 5 | 1.000 | 144 | — | 100.000 | 10 | -0.061 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000057 | 5 | 5 | 1.000 | 143 | — | 22.222 | 36 | -0.033 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000051 | 4 | 4 | 1.000 | 102 | — | 6.667 | 15 | -0.007 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## HomebrewedDB Phase 6 扩展

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | 交互 | 场景门禁 | C5 | 恢复 | 修复轮 | 备注/预算停止 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | :--- |
| 000001 | 3 | 3 | 1.000 | 103 | — | 33.333 | 3 | -0.037 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000003 | 4 | 4 | 1.000 | 121 | — | 10.000 | 10 | -0.008 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000004 | 5 | 5 | 1.000 | 169 | — | 27.273 | 66 | -0.843 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000007 | 5 | 5 | 1.000 | 172 | — | 60.000 | 10 | -0.096 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000008 | 5 | 5 | 1.000 | 167 | — | 40.000 | 10 | -0.104 | ✓ | ✗ | ✗ | ✓ | — | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## YCB-Video Phase 5 首轮

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | 交互 | 场景门禁 | C5 | 恢复 | 修复轮 | 备注/预算停止 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | :--- |
| 000050 | 5 | 3 | 0.600 | 113 | 4499 | 0.000 | 3 | 0.000 | ✓ | ✓ | ✓ | ✗ | 1 | — |
| 000055 | 6 | 5 | 0.833 | — | — | 20.000 | 15 | -0.055 | ✓ | ✗ | ✗ | ✗ | — | scoring recovered from completed scene.xml after child exit |
| 000049 | 5 | 2 | 0.400 | — | — | 100.000 | 1 | -0.045 | ✓ | ✗ | ✗ | ✗ | — | scoring recovered from completed scene.xml after child exit |
| 000057 | 5 | 5 | 1.000 | — | — | 28.571 | 21 | -0.050 | ✓ | ✗ | ✗ | ✗ | — | scoring recovered from first-round scene.xml/report; repair rounds stopped after first export |
| 000051 | 5 | 5 | 1.000 | — | — | 17.857 | 28 | -0.050 | ✓ | ✗ | ✗ | ✗ | — | scoring recovered from first-round scene.xml/report; repair rounds stopped after first export |

## F2 判定（YCB 5 组复评，双口径）

- 可执行率（硬 ≥0.85）：1.000 -> 通过
- 场景门禁 C5（硬 ≥3/5）：0/5 -> 未达（如实记录）
- 场景循环 scene_passed：0/5；软目标 5/5 未达

## 域差距分析

- YCB-Video：物体为 21 类家用 YCB 道具，桌面摆放在单一工作台，MoGe 深度无传感器绝对尺度，
  真实光照与反光/遮挡强；Phase 6 增加桌面分割（颜色种子+SAM-HQ）、固定场景物体尺度先验、
  修复轮预算（≤3 轮/1200s）与崩溃恢复（从 scene.xml 恢复评分），避免 Phase 5 的 OOM/原生崩溃丢数据。
- HomebrewedDB：BOP 验证集真实桌面序列，物体为 33 类玩具/家居/工业件，材质反光与杂乱背景更重；
  采用相同输入适配（BOP 帧位姿配准世界系、MoGe 深度、无传感器深度）与相同预算/门禁口径，
  用于观察跨数据集域差距；结果不设门槛、与 YCB 三列对照。
- 局限：两数据集真值物体名称/位姿仅用于外部评分；场景内自由物体无关节，交互口径只推拉自由件；
  调用预算按 CP2 确认（每 5 场景批次典型 300–600、最坏 ≤1040 calls；两批合计典型 600–1200、最坏 ≤2080）。

## 运行口径补充与机制分析

- **崩溃恢复**：YCB 5/5、HomebrewedDB 5/5 场景的子进程均在完成 `scene.xml` 后发生
  原生 SIGABRT（`rc=-6`，`libc++abi` 静态初始化/收尾崩溃）；P2 恢复路径 10/10 从已完成
  `scene.xml` 与回执恢复评分（`recovered_from_scene_xml=true`），无数据丢失，并记录
  `child_returncode=-6` / `recovery_reason`。双口径同时报告：记录列（规划/导出/调用/
  恢复）与 C4/C5 门禁列（可执行率/P-Pen%/穿透/交互/C5）。
- **调用数**：YCB v2 710 calls（5 场景 102–174）、HomebrewedDB v2 732 calls（5 场景
  103–172），两批合计 1442 calls，处于 CP2 确认的最坏 ≤2080 内，高于典型上限 1200
  （+242）如实记录；单场景均未超 coordinator≤64 + 物体≤24×规划数 上限，场景顺序运行
  （GPU 串行）。
- **墙钟（近似，按运行日志心跳时间）**：YCB v2 约 337 min（单场景 32–89 min），
  HomebrewedDB v2 约 243 min（单场景 37–60 min），两批合计约 580 min；因原生崩溃走
  恢复路径，`real_summary.json` 的 `time` 字段为 null，此处按运行时间线记录近似值。
- **F2 机制说明**：P2 修复后 YCB 可执行率 25/25=100%（硬 ≥85% 通过，Phase 5 为
  20/26=76.9%）；但场景门禁 C5 0/5（硬 ≥3/5 未达；Phase 5 为 1/5）。直接原因：
  ① P2 按要求不再因重复测量中心丢弃已重建实例（全部实例保留），同中心/相邻重复实例
  在场景扫描中产生重叠穿透（P-Pen 6.7–100%）；② 真实桌面 MoGe 深度无绝对尺度锚点、
  桌面分割/尺寸先验仍有偏，物体位置/尺寸误差导致非预期接触；③ 交互测试 10/10 通过
  仅说明自由件可被推拉，不代表静态无穿透。阈值未改，按硬门槛 F2 如实判未全过
  （可执行率通过、场景门禁未通过）；软目标 5/5 未达。
- **F3 结论**：HomebrewedDB 5 组（3–6 物体，BOP 验证集）全部跑通并可执行 22/22=100%，
  C5 0/5（无门槛，仅记录）；同一套崩溃恢复/预算/双口径适用于第二真实数据集，
  与 YCB、Phase 5 首轮三列对照如上；域差距体现在 HB 的 P-Pen%（10–60%）与调用数
  略高（732 vs 710），但可执行率同为 100%。
