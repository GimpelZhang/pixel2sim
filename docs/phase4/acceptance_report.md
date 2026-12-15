# Phase 4 验收报告（D1–D11）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `/home/junchuan/robot/pixel2sim_phase4_plan.md` |
| 台账 | `/home/junchuan/robot/pixel2sim_phase4_Complete.md` |
| 分支 | `phase4`（自 `main` @ `6e6fd7a` 拉出） |
| 检查点 | CP0 已确认；CP1 默认语义冻结；CP2 补做五状态与 AOR 后冻结；CP3 8 个 helper 获批 |
| 日期 | 2026-12-15 |

## 1. 验收判定总表

| # | 判据 | 判定 | 证据 |
| :--- | :--- | :--- | :--- |
| D1 | 回归基线一条命令可重跑、两次一致；机制上线全绿 | **通过** | 确定性基线 `det1`/`det2` 比较 `ok=true`；最终机制上线后 `final/run1` `ok=true`（unit 408 passed/30 skipped、benchmark 30/30、scenes 5/5、objects 20/20，physics 10/20） |
| D2 | parsimony/门控/锚点三项实现+测试；参数找回提升、Framed 不降 | **机制通过；软目标未达（如实记录）** | 单元测试全过；B6：程序级 5→6/30、逐 seed 66→72/150（+9.1%）、Framed 均值 0.8116→0.8306 上升，但逐程序全 seed IoU≥0.75 计数 19→16 下降；未达 +2 或 +15% |
| D3 | 投票雕刻细则与深度退火对齐；深度 30/30、facts 来源/置信 | **通过** | 30 物体深度 30/30 维持（均值 0.0145→0.0157）；untrusted 0/30；facts 全部含 source+confidence；规则单测通过 |
| D4 | 帧检查/归因/台账/audit；故障注入 15/15、归因 ≥12/15 | **通过** | 检测 **15/15**，归因 **15/15**；小件删除附加例由清单核对检出；`docs/phase4/scene_loop.md` |
| D5 | 同款拷贝摆位；合成 3 用例达标、P-Pen=0 | **通过** | 同排/错落/部分遮挡 9 件：朝向 ≤5°、位置 ≤3 cm、摆位后 P-Pen 0%；`docs/phase4/copy_posing.md` |
| D6 | DINOv3/SigLIP-2/Uni3D、Closed%、AS-gIoU、轴误差、AOR；数字表 | **通过（按替代口径；CP2 冻结）** | `docs/phase4/metrics_table.md`：20 物体两栏 + 5 场景；SigLIP-2/Uni3D 用 DINOv3 替代并注明；五状态 AS-gIoU 与 AOR 已补做；`configs/metrics.yaml frozen: true` |
| D7 | 灯光/材质拟合；亮度/色差降 ≥50%（软）、DINOv3 不降 | **机制通过；软目标部分达成** | 亮度误差 5/5 下降、3/5 降幅 ≥50%；色差 5/5 下降；DINOv3 基本持平（±0.02）；材质一致性门控拒绝全部 5 个单材质候选；`docs/phase4/appearance.md` |
| D8 | 分级准入、生成凭证、进程组、第二消费者；类型化失败与测试 | **通过** | `docs/phase4/robustness.md`；新增单测与模拟集成测试全过 |
| D9 | 回执聚类/审核/≥2 helper 上线/回归全绿/真实回执 helper_used | **通过** | 2031 回执 + 96 程序聚类；8 个 helper 固化（CP3）；最终混合真实运行回执 9 条含 `helper_used`（`center_z`、`standing_cylinder`），见 `runs_p4/hybrid/hybrid_20261215_1050/*/traces/tool_receipts.jsonl`；`docs/phase4/rsi_report.md` |
| D10 | 混合资产复评；背景占比/调用下降（软）；D6/C5 硬门禁 | **通过** | 最终合集 `hybrid_final`：背景占比 50–70%（5/5 ≥50%）；调用 1053→464（−55.9%）；C5 5/5（P-Pen 0%、最大穿透 0 m、交互过）；场景 DINOv3 5/5 持平或上升（初轮 05/07 下降经带 region 计划补跑消除）；`docs/phase4/hybrid.md` |
| D11 | 前后对比报告、Phase 5 交接、合并封存 | **通过** | 本文件、`docs/phase4/phase5_handoff.md`；合并/推送见设计会话复核记录与台账 |

## 2. 每项机制的前后对比（三列）

| 机制 | 基线 | 改后 | 测试/证据 |
| :--- | :--- | :--- | :--- |
| P1 拟合可信度（B6 test_gt） | 5/30 程序；66/150 seed；Framed 均 0.8116 | 6/30 程序；72/150 seed；Framed 均 0.8306 | `docs/phase4/fit_trust.md`（软目标未达） |
| P2 深度对齐（30 物体） | 深度 ≤10% 30/30；均值 0.0145；untrusted 未标 | 30/30；0.0157；untrusted 0/30；facts 含置信 | `docs/phase4/measure_depth.md` |
| P3 场景修复闭环 | 无帧检查/台账/audit | 故障注入检测 15/15、归因 15/15 | `docs/phase4/scene_loop.md` |
| P4 同款拷贝摆位 | 无（静态压缩） | 3 合成用例 9 件全达标、P-Pen 0% | `docs/phase4/copy_posing.md` |
| P5 评测口径 | 仅 Framed/可执行/P-Pen | DINOv3/Closed%/轴/枢轴/AS-gIoU(5态)/AOR 全表 | `docs/phase4/metrics_table.md` |
| P6 外观拟合 | 亮度/色差原始误差 | 亮度 5/5 降（3/5 ≥50%）；色差 5/5 降 | `docs/phase4/appearance.md` |
| P7 工程健壮性 | AST 白名单、单消费者 | 五级准入、凭证、进程组、双消费者、记录上限 | `docs/phase4/robustness.md` |
| P8 类 RSI | 无 helper | 8 个纯函数上线；真实回执记录 helper_used | `docs/phase4/rsi_report.md` |
| P9 混合资产 | Phase 3 5 场景全量重建 | 见 `docs/phase4/hybrid.md` | 运行中/完成后记录 |

## 3. P9/D10 结果

最终合集：`/mnt/E/pixel2sim/runs_p4/hybrid/hybrid_final/`（layout02/04/09 来自
`hybrid_20261215_1050`，使用 `scenes_p3` plan.json；layout05/07 来自
`hybrid_20261215_region`，使用带 region 的 Phase 3 交付 plan 补跑）。真实
gpt-6-luna 协调器 + mimo-v2.6-pro 物体作者；dataset 实体零 Agent 调用。

| scene | 背景占比 | 调用 基线→混合 | 墙钟 s 基线→混合 | DINOv3 基线→混合 | C5 门禁 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| layout02 | 0.7 | 229→70 | 2994→2140 | 0.4303→0.4710 | 通过 |
| layout04 | 0.6 | 225→93 | 3270→2036 | 0.5316→0.5357 | 通过 |
| layout05 | 0.5 | 150→115 | 2532→1841 | 0.4952→0.5004 | 通过 |
| layout07 | 0.5 | 225→115 | 2844→2666 | 0.4853→0.5342 | 通过 |
| layout09 | 0.7 | 224→71 | 3363→1474 | 0.5138→0.5593 | 通过 |

- 软目标：背景物占比 50–70%（5/5 ≥50% 达标）；模型调用 1053→464（−55.9%，≥30% 达标）。
- 硬门禁：C5 5/5（P-Pen 0%、最大穿透 0 m、交互通过）；D6 场景 DINOv3 5/5 持平或上升。
- 过程说明：初轮 layout05/07 因 `scenes_p3` plan.json 的 `region` 为空导致观测未裁剪、
  背景测量盒失真，DINOv3 下降；按用户决定用带 region 的 Phase 3 交付 plan 补跑（10 个作者
  闭环，实计调用由 464 总数包含），两场景 DINOv3 均转正。确定性修复脚本
  `tools/phase4/repair_hybrid_placements.py` 将背景 dataset 碰撞体替换为测量盒盒体并重测
  超出 0.35 m 的自由件（零 Agent 调用）。

## 4. 未解决项与软目标

- D2：参数找回提升未达软目标（+1 程序 / +9.1% seed）；`iou_all` 计数下降；数据已交。
- D7：亮度误差 2/5 场景降幅未达 50%（layout05/07）；材质一致性门控使本批无材质被采纳。
- D6：SigLIP-2/Uni3D 不可用，DINOv3 替代；五状态 GT 掩码为本次按 FK 重渲染生成，
  AOR 用部件 PCA 主轴近似；1 个 GT 重建（med_electric_breast_pump）Phase 3 拟合被拒，指标记 —。
- 继承限制：场景 fixture 尺寸/位姿保真度、未锚定导出、B8 拟合非确定性（回归使用确定性
  CEM-only 配置并在文档说明）、SAM-HQ 精修未做。
- 完整 RSI 自动门禁、真机 Sim-to-Real 不在本阶段范围。
