# Phase 7 P5 · 真实照片 C5 复评 v3/v4 双代际（YCB + HomebrewedDB + 扩展）

口径：P2 传感器深度绝对尺度锚点 + P3 场景穿透/重叠治理 + **统一 C5 谓词**（`src/p2s/metrics/c5.py`：`ppen_percent < 3.0 and checked_pairs > 0 and abs(max_penetration_m) <= 0.05 and interaction.ok`）。真实照片结果同时报告「记录口径」（规划/导出/调用/墙钟/崩溃恢复/修复动作）与「C4/C5 门槛口径」（可执行率 ≥85%、C5 ≥3/5 硬门禁）。阈值未改。
- 扩展场景（CP0① 批准，剩余 7 场景中取 5 组）：['000048', '000054', '000056', '000058', '000059']
- 预算（CP2 确认）：三批合计典型 ~2200、最坏 ≤3120 calls；单场景协调器 ≤64、物体作者 ≤24 calls/物体；修复轮 ≤3 轮/单轮 ≤1200s/场景 ≤10800s/物体 ≤1800s。

## 1. 汇总对照

| 数据列 | 场景数 | 错误场景 | 规划物体 | 导出物体 | 可执行率 | C5 通过 | 交互通过 | 崩溃恢复 | 调用合计（有记录场景） |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| YCB v2 (Phase 6) | 5 | 0 | 25 | 25 | 1.000 | 0/5 | 5/5 | 5 | 710 (5 场) |
| YCB v3（pose-z 缺陷代际） | 5 | 0 | 27 | 27 | 1.000 | 0/5 | 5/5 | 5 | 859 (5 场) |
| YCB v4（pose-z 修复） | 5 | 0 | 27 | 26 | 0.963 | 2/5 | 5/5 | 4 | 700 (5 场) |
| HB v2 (Phase 6) | 5 | 0 | 22 | 22 | 1.000 | 0/5 | 5/5 | 5 | 732 (5 场) |
| HB v3（pose-z 缺陷代际） | 5 | 0 | 22 | 22 | 1.000 | 1/5 | 5/5 | 4 | 738 (5 场) |
| HB v4（pose-z 修复） | 5 | 0 | 22 | 22 | 1.000 | 2/5 | 5/5 | 3 | 655 (5 场) |
| YCB 扩展 v3（pose-z 缺陷代际） | 5 | 0 | 26 | 26 | 1.000 | 0/5 | 5/5 | 5 | 776 (5 场) |
| YCB 扩展 v4（pose-z 修复） | 5 | 0 | 26 | 26 | 1.000 | 0/5 | 5/5 | 5 | 707 (5 场) |

已跑 v3（pose-z 缺陷代际） 批次合计调用：2373 calls（单批预算 CP2 典型 ≤1040、最坏 ≤3120 三批总）。

已跑 v4（pose-z 修复） 批次合计调用：2062 calls（单批预算 CP2 典型 ≤1040、最坏 ≤3120 三批总）。

## 2. YCB-Video v4（pose-z 修复；000050/000055/000049/000057/000051）

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 000050 | 5 | 5 | 1.000 | 150 | 5678.8 | 13.333 | 15 | -0.047 | 13.333 | -0.047 | 是 | 否 | 否 | 是 | 0/0/4 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000055 | 6 | 5 | 0.833 | 137 | 6660.1 | 40.000 | 10 | -0.026 | 40.000 | -0.026 | 是 | 否 | 否 | 是 | 0/1/5 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml; 未导出: small_food_can（budget_exhausted） |
| 000049 | 6 | 6 | 1.000 | 186 | 4377.3 | 26.667 | 15 | -0.061 | 26.667 | -0.061 | 是 | 否 | 否 | 是 | 1/0/6 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000057 | 5 | 5 | 1.000 | 111 | 2693.3 | 0.000 | 10 | 0.000 | 0.000 | 0.000 | 是 | 是 | 是 | 否 | 1/0/0 |  |
| 000051 | 5 | 5 | 1.000 | 116 | 16176.5 | 0.000 | 15 | 0.000 | 0.000 | 0.000 | 是 | 否 | 是 | 是 | 0/1/0 | worker exit 1; scoring recovered from completed scene.xml (deterministic mesh sanitize rescore); 网格消毒移除 lying_food_can__v_body（Error: mesh surface area is too small: lying_food_can__v_body） |

## 3. HomebrewedDB v4（pose-z 修复；000001/000003/000004/000007/000008）

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 000001 | 3 | 3 | 1.000 | 68 | 1729.0 | 0.000 | 3 | 0.000 | 0.000 | 0.000 | 是 | 是 | 是 | 否 | 0/0/0 |  |
| 000003 | 4 | 4 | 1.000 | 93 | 1863.7 | 0.000 | 6 | 0.000 | 0.000 | 0.000 | 是 | 是 | 是 | 否 | 0/0/0 |  |
| 000004 | 5 | 5 | 1.000 | 157 | 3268.5 | 4.762 | 21 | -0.043 | 4.762 | -0.043 | 是 | 否 | 否 | 是 | 0/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000007 | 5 | 5 | 1.000 | 157 | 3243.5 | 10.000 | 10 | -0.019 | 10.000 | -0.019 | 是 | 否 | 否 | 是 | 0/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000008 | 5 | 5 | 1.000 | 180 | 3063.2 | 50.000 | 10 | -0.857 | 50.000 | -0.857 | 是 | 否 | 否 | 是 | 1/0/5 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## 4. YCB-Video 扩展 v4（pose-z 修复；CP0① 批准 5 组）

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 000048 | 6 | 6 | 1.000 | 173 | 5303.1 | 7.143 | 28 | -0.005 | 7.143 | -0.005 | 是 | 否 | 否 | 是 | 0/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000054 | 5 | 5 | 1.000 | 82 | 2327.9 | 30.000 | 10 | -0.061 | 30.000 | -0.061 | 是 | 否 | 否 | 是 | 1/1/3 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000056 | 4 | 4 | 1.000 | 132 | 4418.7 | 50.000 | 6 | -0.056 | 50.000 | -0.056 | 是 | 否 | 否 | 是 | 0/0/4 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000058 | 5 | 5 | 1.000 | 157 | 4732.0 | 20.000 | 15 | -0.035 | 20.000 | -0.035 | 是 | 否 | 否 | 是 | 2/0/5 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000059 | 6 | 6 | 1.000 | 163 | 4801.3 | 6.667 | 15 | -0.040 | 6.667 | -0.040 | 是 | 否 | 否 | 是 | 0/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## 5. F4 判定（YCB 5 组复评，双口径）

- 判定代际：v4（pose-z 修复后，F4 重判）
- 可执行率（硬 ≥0.85）：0.963 -> 通过
- 场景门禁 C5（硬 ≥3/5，统一谓词）：2/5 -> 未达（如实记录，不改阈值）
- 软目标 5/5：未达如实

## 6. 运行口径与机制说明

- 表中 `P-Pen%`/`最大穿透 m` 按 checked 对计算（非自由 fixture 对之间按 `cross_object_fixture_contact_exempt` 豁免）；`P-Pen%（no_exempt）` （`ppen_percent_no_exempt`）与 `max_penetration_all_m` 两列由各场景 `scene/scene_report.json` 的 scan 读取，披露豁免对间穿透/重叠（与 RoboCasa F1 对照表口径一致）。`checked_pairs` 与 `exempt_pairs` 见 scan；真实桌面场景无 fixture，通常 exempt=0。
- 崩溃恢复：子进程在写出 `scene.xml` 后原生 SIGABRT 时父进程从已完成 `scene.xml` 恢复评分（双口径同时报告记录列与门槛列）。
- P2 锚点接入：协调器 `_prepare_object` 在存在 `sensor_depth_meta.json` 时经 `real_runner.scene_depth_entry` 使用传感器深度对齐后的度量深度并落盘 `scene/depth_anchor.json`。
- P3 治理接入：`run_real_photos.py` 在协调器完成后、评分前执行 `penetration_repair.repair_scene`（重复实例去重/分摆/unmeasured + 信任区间内平移/盒体收缩 + 支撑优先 + issue ledger），结果写入 `real_summary.json.repair`；修复判定走 `scene_scan` + 统一 C5 谓词；崩溃恢复路径 `score_scene_artifacts` 同样先执行治理再评分。
- 代际说明：v3 为发现并修复 pose-z（优化器位姿 z 固定 0）缺陷前的代际，v4 为修复后管线（measured initial z 作为放置偏移，5D 搜索与 D1 基线不变）重跑的代际；v3 数字保留为「pose-z 缺陷代际」单列不覆盖，v4 为 F4 重判代际。debug 修复差异仅在真实域 initial_pose 路径；RoboCasa D1 回归零差。
- 交互口径：真实桌面场景无关节，`interaction.joints_checked = 0`；表中「交互=是」仅表示自由体推移测试全部通过（各场景 `free_bodies_pushed` 均通过、无失败），**非门/抽屉开合测试**。
- 退化网格消毒（v4 修复）：000051 的 `lying_food_can__v_body` 在导出时被 MuJoCo 以 `mesh surface area is too small` 拒绝；`mesh_sanitize.py` 确定性移除该视觉 geom（保留碰撞 body），修复后重评分 000051 的 C5 通过（P-Pen 0%、maxpen 0 m、interaction 通过）。该物体渲染无视觉网格，P6 材质/域迁移维度据此披露。
- 未导出物体：000055 的 `small_food_can` 因物体作者预算耗尽 （`unmeasured.json`: `budget_exhausted`，24/24 calls）未导出；YCB v4 可执行率 26/27 = 0.963 ≥ 0.85 硬门禁，未改预算/阈值。
- 请求限流重试：扩展 v4 首轮 000056/000058/000059 在规划阶段遇 HTTP 429 （0 calls、无 scene.xml），经 watchdog 单独重跑补齐；重试结果并入扩展 v4 汇总，首轮失败记录保留在进程日志与 `exp_v4_retry` 目录。
- 逐场景墙钟按 `scene/plan.json` 生成到 `real_summary.json` 落盘的 mtime 差近似；调用数来自 `traces/tool_receipts.jsonl` 回执计数。
- 统一谓词前后差异：Phase 6 旧口径使用 `max_pen <= 0.05`（负穿透恒满足，符号方向缺陷）且各工具实现分散；Phase 7 统一为 `abs(max_penetration_m) <= 0.05`（`src/p2s/metrics/c5.py`）。本报告 v3/v4 所有场景按统一谓词重判；旧谓词仅在 `max_penetration_m < -0.05` 且 P-Pen < 3% 时会多报通过——v3/v4 批次无此类场景，故通过数差异为 0；v2（Phase 6）栏保留为旧口径对照。真实域光照/材质/域差距分析见 `docs/phase7/sim2real_boundary.md`。
- 双代际口径：v3 与 v4 调用分开统计；v3 总计 2373 calls，v4 总计见 §1 行内（每代际三批分别对照 CP2 预算最坏 ≤3120 calls）；v3 返工代际与 v4 修复代际合计成本如实并列，不再以 v3 覆盖 v4 或反之。
