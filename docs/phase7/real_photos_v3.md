# Phase 7 P5 · 真实照片 C5 复评 v3（YCB + HomebrewedDB + 扩展）

口径：P2 传感器深度绝对尺度锚点 + P3 场景穿透/重叠治理 + **统一 C5 谓词**（`src/p2s/metrics/c5.py`：`ppen_percent < 3.0 and checked_pairs > 0 and abs(max_penetration_m) <= 0.05 and interaction.ok`）。真实照片结果同时报告「记录口径」（规划/导出/调用/墙钟/崩溃恢复/修复动作）与「C4/C5 门槛口径」（可执行率 ≥85%、C5 ≥3/5 硬门禁）。阈值未改。
- 扩展场景（CP0① 批准，剩余 7 场景中取 5 组）：['000048', '000054', '000056', '000058', '000059']
- 预算（CP2 确认）：三批合计典型 ~2200、最坏 ≤3120 calls；单场景协调器 ≤64、物体作者 ≤24 calls/物体；修复轮 ≤3 轮/单轮 ≤1200s/场景 ≤10800s/物体 ≤1800s。

## 1. 汇总对照

| 数据列 | 场景数 | 规划物体 | 导出物体 | 可执行率 | C5 通过 | 交互通过 | 崩溃恢复 | 调用合计（有记录场景） |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| YCB v2 (Phase 6) | 5 | 25 | 25 | 1.000 | 0/5 | 5/5 | 5 | 710 (5 场) |
| YCB v3 | 5 | 27 | 27 | 1.000 | 0/5 | 5/5 | 5 | 859 (5 场) |
| HB v2 (Phase 6) | 5 | 22 | 22 | 1.000 | 0/5 | 5/5 | 5 | 732 (5 场) |
| HB v3 | 5 | 22 | 22 | 1.000 | 1/5 | 5/5 | 4 | 738 (5 场) |
| YCB 扩展 v3 | 5 | 26 | 26 | 1.000 | 0/5 | 5/5 | 5 | 776 (5 场) |

已跑 v3 批次合计调用：2373 calls（预算 CP2 典型 ~2200、最坏 ≤3120）。

## 2. YCB-Video v3（000050/000055/000049/000057/000051）

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 000049 | 5 | 5 | 1.000 | 167 | 4018.6 | 40.000 | 10 | -0.055 | 40.000 | -0.055 | 是 | 否 | 否 | 是 | 1/0/5 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000050 | 6 | 6 | 1.000 | 184 | 6383.8 | 33.333 | 15 | -0.064 | 33.333 | -0.064 | 是 | 否 | 否 | 是 | 0/0/5 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000051 | 5 | 5 | 1.000 | 151 | 4368.8 | 40.000 | 15 | -0.241 | 40.000 | -0.241 | 是 | 否 | 否 | 是 | 0/0/5 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000055 | 6 | 6 | 1.000 | 186 | 4763.3 | 6.667 | 15 | -0.039 | 6.667 | -0.039 | 是 | 否 | 否 | 是 | 1/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000057 | 5 | 5 | 1.000 | 171 | 4368.6 | 20.000 | 10 | -0.019 | 20.000 | -0.019 | 是 | 否 | 否 | 是 | 1/0/3 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## 3. HomebrewedDB v3（000001/000003/000004/000007/000008）

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 000001 | 3 | 3 | 1.000 | 71 | 1638.5 | 0.000 | 3 | 0.000 | 0.000 | 0.000 | 是 | 是 | 是 | 否 | 0/0/0 |  |
| 000003 | 4 | 4 | 1.000 | 145 | 3086.3 | 60.000 | 10 | -0.031 | 60.000 | -0.031 | 是 | 否 | 否 | 是 | 0/0/4 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000004 | 5 | 5 | 1.000 | 176 | 3031.2 | 5.556 | 36 | -0.022 | 5.556 | -0.022 | 是 | 否 | 否 | 是 | 0/0/3 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000007 | 5 | 5 | 1.000 | 184 | 3264.5 | 40.000 | 10 | -0.051 | 40.000 | -0.051 | 是 | 否 | 否 | 是 | 0/0/4 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000008 | 5 | 5 | 1.000 | 162 | 3168.5 | 21.429 | 28 | -0.021 | 21.429 | -0.021 | 是 | 否 | 否 | 是 | 0/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## 4. YCB-Video 扩展 v3（CP0① 批准 5 组）

| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 000048 | 6 | 6 | 1.000 | 179 | 6907.3 | 16.667 | 36 | -0.068 | 16.667 | -0.068 | 是 | 否 | 否 | 是 | 1/0/3 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000054 | 5 | 5 | 1.000 | 148 | 5517.1 | 20.000 | 15 | -0.033 | 20.000 | -0.033 | 是 | 否 | 否 | 是 | 1/0/3 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000056 | 4 | 4 | 1.000 | 125 | 4145.3 | 40.000 | 10 | -0.039 | 40.000 | -0.039 | 是 | 否 | 否 | 是 | 0/0/4 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000058 | 5 | 5 | 1.000 | 156 | 6086.9 | 6.667 | 15 | -0.074 | 6.667 | -0.074 | 是 | 否 | 否 | 是 | 1/0/2 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |
| 000059 | 6 | 6 | 1.000 | 168 | 6431.1 | 40.000 | 15 | -0.115 | 40.000 | -0.115 | 是 | 否 | 否 | 是 | 0/1/6 | worker killed by SIGABRT (6); scoring recovered from completed scene.xml |

## 5. F4 判定（YCB 5 组复评，双口径）

- 可执行率（硬 ≥0.85）：1.000 -> 通过
- 场景门禁 C5（硬 ≥3/5，统一谓词）：0/5 -> 未达（如实记录，不改阈值）
- 软目标 5/5：未达如实

## 6. 运行口径与机制说明

- 表中 `P-Pen%`/`最大穿透 m` 按 checked 对计算（非自由 fixture 对之间按 `cross_object_fixture_contact_exempt` 豁免）；`P-Pen%（no_exempt）` （`ppen_percent_no_exempt`）与 `max_penetration_all_m` 两列由各场景 `scene/scene_report.json` 的 scan 读取，披露豁免对间穿透/重叠（与 RoboCasa F1 对照表口径一致）。`checked_pairs` 与 `exempt_pairs` 见 scan；真实桌面场景无 fixture，通常 exempt=0。
- 崩溃恢复：子进程在写出 `scene.xml` 后原生 SIGABRT 时父进程从已完成 `scene.xml` 恢复评分（双口径同时报告记录列与门槛列）。
- P2 锚点接入：协调器 `_prepare_object` 在存在 `sensor_depth_meta.json` 时经 `real_runner.scene_depth_entry` 使用传感器深度对齐后的度量深度并落盘 `scene/depth_anchor.json`。
- P3 治理接入：`run_real_photos.py` 在协调器完成后、评分前执行 `penetration_repair.repair_scene`（重复实例去重/分摆/unmeasured + 信任区间内平移/盒体收缩 + 支撑优先 + issue ledger），结果写入 `real_summary.json.repair`；修复判定走 `scene_scan` + 统一 C5 谓词；崩溃恢复路径 `score_scene_artifacts` 同样先执行治理再评分。
- 交互口径：真实桌面场景无关节，`interaction.joints_checked = 0`；表中「交互=是」仅表示自由体推移测试全部通过（各场景 `free_bodies_pushed` 均通过、无失败），**非门/抽屉开合测试**。
- 逐场景墙钟按 `scene/plan.json` 生成到 `real_summary.json` 落盘的 mtime 差近似；调用数来自 `traces/tool_receipts.jsonl` 回执计数。
