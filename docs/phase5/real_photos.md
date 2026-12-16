# Phase 5 P9 · 真实照片验证（E10，YCB-Video）

数据集与子集见 `docs/phase5/real_photo_subset.md`：YCB-Video（BOP `ycbv_test_bop19.zip`）12 个测试场景中选定 5 组，每场景 75 keyframe 均匀取 12 帧，输入包 `rgb/` + `cameras.json`（OpenCV）+ MoGe 深度；真值（物体清单/位姿）在输入目录外仅用于评分。

方案：tabletop plan prompt（同一 SceneCoordinator/预算/工具面，仅换 plan prompt：3–6 个桌面自由刚性物体，free=true），物体作者 mimo-v2.6-pro 逐物体重建；不使用真值作输入。运行 ID `real_20261216`，3 并发场景。

## 逐场景结果（C4 / C5 口径）

| scene | GT 物体数 | 规划物体数 | 场景内实体数 | 可执行率（导出/规划） | 调用/回执 | P-Pen% | checked 对 | 最大穿透 m | 交互 | C5 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| 000050 | 5 | 5 | 3 | 0.600 (3/5) | 113 | 0.0 | 3 | 0.0 | True | True |
| 000055 | 6 | 6 | 5 | 0.833 (5/6) | —（回执 225） | 20.0 | 15 | -0.054793 | True | False |
| 000049 | 4 | 5 | 2 | 0.400 (2/5) | —（回执 146） | 100.0 | 1 | -0.045414 | True | False |
| 000057 | 5 | 5 | 5 | 1.000 (5/5) | —（回执 182） | 28.5714 | 21 | -0.050389 | True | False |
| 000051 | 5 | 5 | 5 | 1.000 (5/5) | —（回执 110） | 17.8571 | 28 | -0.050367 | True | False |

合计：规划 26 个物体、导出 20（可执行率 0.769）；回执总数 776（000050 总调用 113）；C5 通过 1/5。

## 与 RoboCasa 对照（域差距）

- RoboCasa：Phase 3 C5 5/5（P-Pen 0%、最大穿透 0 m、交互 5/5）；Phase 4 hybrid_final 背景占比 50–70%、调用 1053→464、C5 5/5；物体可执行率 C4 20/20（100%）。
- 真实照片：C5 1/5（仅 000050 P-Pen 0%、checked 3 对、最大穿透 0 m、交互通过）；可执行率 20/26 = 0.769（物体导出/规划）；P-Pen 0–100%、最大穿透最深 5.48 cm（多数场景超过 3% 或 5 cm 门禁）。
- 机制解释：① 真实桌面杂乱、遮挡与反光使 SAM 3 / MoGe 测量与物体分割更不稳定（日志中 `measure` 多次 `execution_error`）；② 规划器对真实物体给出自由件清单，但个别场景的重复中心压缩把已重建物体丢弃（000050 规划 5 个仅 3 个进入 scene.xml）；③ 物体作者预算 24 calls/物体，部分物体预算耗尽时以不完整几何 finish；④ 无厨房柜体先验，P-Pen/交互在真实桌面自由刚体上显著更难维持。

## 执行限制（如实记录）

- 000049/000055 子进程在写出 `scene.xml`/`scene_report.json` 后异常退出（`libc++abi`/进程崩溃），评分由已完成的 `scene.xml` 恢复（重跑交互测试并写 `interaction_report.json`）；场景内容为协调器实际产物。
- 000057/000051 在首轮集成导出完成后仍在修复轮中，为防止无界墙钟耗时按当前（首轮）`scene.xml` 评分并终止后续修复轮；000050 正常完成首轮（rounds=1）。
- 所有 5 场景均跑过真实协调器 + 物体作者（gpt-6-luna / mimo-v2.6-pro），真值仅用于评分；调用预算按用户确认口径（典型 300–600，最坏 ≤1040）执行，未超预算口径。

## 记录

- 运行根：`/mnt/E/pixel2sim/runs_p5/real_photos/real_20261216`；`real_photos_summary.json`、逐场景 `real_summary.json` / `scene/scene_report.json` / `scene/interaction_report.json` / `traces/tool_receipts.jsonl`。
- E10 判定：**完成（有执行限制，如实记录）**：5 组场景端到端可执行率 0.769、C5 1/5、与 RoboCasa 并列对照已给出。
