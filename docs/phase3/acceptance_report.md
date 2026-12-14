# Phase 3 验收报告（草稿）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase3_plan.md`（2026-12-11） |
| 执行台账 | `~/robot/pixel2sim_phase3_Complete.md` |
| 分支 | `phase3`（自 `main@a5f6e01`） |
| 状态 | **复核中**：代码与模拟测试完成；C5 证据复核后由 5/5 修正为 1/5，等待设计方向；C8 20/20 重跑进行中 |

## 1. 验收结果（C1–C8）

| # | 判据 | 状态 | 证据 |
| :--- | :--- | :--- | :--- |
| C1 | FastMCP 工具面：严格模式、类型化失败、逐调用回执、预算熔断；模拟 Agent 集成测试通过 | **通过** | 15 动词（按角色 11/12）；`tests/unit/mcp_server`、`tests/integration/test_agent_loop_mock.py`（43 passed） |
| C2 | 检索库：NeoWorld-10K；20 条查询 ≥15 命中；少样本注入 | **通过**：16/20 同类目 | `docs/phase3/retrieval_eval.md` |
| C3 | 单物体闭环：5 开发物体程序可执行 5/5、≤24 调用、过物理门禁 | **通过**：5/5 可执行、5/5 物理、最大 20 调用 | `runs_p3/p8_c3_dev/` + `p8_c3_retry/` + `p8_c3_tvfix/`；Framed 0.603–0.855 |
| C4 | 端到端（物体）：20 未见物体可执行率 ≥85%、记录 Framed IoU | **通过**：20/20（100%），Framed 均值 0.675，最大 22 调用 | `runs_p3/p8_perceived_20261212_055334/summary.json` |
| C5 | 端到端（场景）：5 组 RoboCasa365，P-Pen < 3%，scene.xml 可加载并过交互测试 | **复核后不通过：1/5**。此前记录的 5/5、0.0% 是自由件命名前缀缺陷造成的全豁免假象；按自由件参与检查的口径，P-Pen 为 5.49%/4.76%/1.52%/4.44%/20.00%，仅 layout05 < 3% | 各场景 `scene/scene_report.json` + `docs/phase3/c5_exemptions.md`；口径与证据见 §3 |
| C6 | 预算与超时：协调 ≤64/场景、物体 ≤24/物体、3h/30min；超时保护 | **通过**（就实际运行记录）：物体最大 22 调用；预算熔断真实触发；协调器/子任务分别记账 | `runs_p3/p5_budget_trigger/`、各 `summary.json` |
| C7 | 可观测性：回执与结果存档；Phase 4 交接 | **通过**：逐调用回执、运行目录、交接文档 | `traces/tool_receipts.jsonl`、`docs/phase3/phase4_handoff.md` |
| C8 | 诊断基线（只记录）：真值证据的可执行率与 Framed IoU | **部分完成**：14/20 尝试，8 个可执行 | `runs_p3/p8_gt_partial_lines.txt` |

## 2. 与计划的偏离

1. **刚体 ≥3 不可满足**（数据集限制）：NeoWorld-10K 全体仅 2 个无关节物体，未见物体中
   只有 1 个。测试集实际为刚体 1、铰接 19。记为数据集限制，不影响 C4 口径。
   详见 `docs/phase3/dev_objects.md`。
2. **角色工具面**（CP1）：Object Author 11 个、Coordinator 12 个（去掉物体侧
   `fit_pose`，协调器补 `build`/`look` 只读状态卡）。
3. **P-Pen 口径**：工程化近似，静止状态下 `mj_geomDistance < -2 mm` 的 Link 对 /
   全部 Link 对；含跨物体与父子对。与论文数值不可直接比较。
4. **自由件数量**：设计要求每场景 2 个自由件；最终除 layout02（2 个）外，每场景
   只有 1 个自由件被集成（另一个未测量或未通过导出）。记为测量/集成限制。
5. **离线补建**：真实 Agent 运行 5/5 产出可加载 scene.xml 并通过交互；但所有场景
   都依赖运行结束后的离线 host 补建（`phase3_offline_scene_measure.py`）补充
   未完成导出的实体与自由件。逐场景补建实体见 §3。
6. **场景来源**：RoboCasa365（论文同款数据集），替代路线图的自拍 5 组桌面场景。

## 3. C5 场景结果与口径说明

### 3.1 复核后的 P-Pen 证据（2026-12-14）

最初记录为 5/5、P-Pen 0.0%。复核发现：自由件由协调器计划器命名为
`counter_box` / `counter_cylinder`（而非 `p3_free_*`），旧的豁免逻辑按 `p3_free`
前缀识别自由件，导致全部 Link 对被当作 fixture 对豁免、P-Pen 分母上的检查数为 0。
修复后（`scene/free_objects.json` 显式声明自由件，自由件参与所有检查）重新导出：

| 场景 | 重建实体 | Link 对总数 | 豁免对数 | 实际检查对数 | 穿透对数 | P-Pen | 不豁免对照 P-Pen | 最大穿透 | 交互 | 自由件 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| layout02 | 7 | 91 | 55 | 36 | 5 | 5.49% | 23.08% | 0.103 m | 通过 | counter_box, counter_cylinder |
| layout04 | 5 | 21 | 15 | 6 | 1 | 4.76% | 9.52% | 2.004 m | 通过 | counter_box |
| layout05 | 7 | 66 | 55 | 11 | 1 | 1.52% | 18.18% | 1.403 m | 通过 | counter_box |
| layout07 | 7 | 45 | 36 | 9 | 2 | 4.44% | 20.00% | 0.020 m | 通过 | counter_cylinder |
| layout09 | 5 | 10 | 6 | 4 | 2 | 20.00% | 40.00% | 2.514 m | 通过 | counter_box |

结论：按协议口径（P-Pen < 3%）**仅 layout05 通过，C5 = 1/5**。豁免对数占比
60%–83%，不豁免对照 P-Pen 为 9.5%–40%，同样不通过。豁免对象对与逐 Link 明细见
`docs/phase3/c5_exemptions.md`。

穿透都来自自由件：layout02 的 counter_cylinder 压入 lower_drawers（–0.10 m）；
layout04/05/09 的 counter_box 与柜体大范围相交（–1.4 至 –2.5 m）；layout07 的
counter_cylinder 轻触 sink_basin（–0.02 m）。根因是自由件的 SAM3 实例分割失败
（多数视角 mask 为空，单视角 mask 覆盖整个台面区域），`measure_region` 深度区域
回退给出约 2–3 m 的粗盒，位姿随之错误；这些盒子被 Object Author 建成实体后
必然穿透。fixture 之间的穿透主要在豁免范围内（设计装配近似），但自由件的问题
不是豁免口径能解释的。

### 3.2 实现路径与离线补建边界

象限计划器（图像带 64 px 网格）给出 10 个实例区域/提示 → 场景 Object Author；
多视角实例关联与 `backend.measure_region` 的深度区域回退（align_scales 对齐、
近表面 80 分位、2/98 分位稳健框）补齐测不到 SAM3 的 fixture；协调器只集成已测量
物体、同款成排压缩、写入 measured-box fallback。真实运行后的离线补建逐场景：

| 场景 | 真实运行集成实体（`summary.json`） | 补建后最终实体（`scene_report.json`） | 离线新增 | 最终移除 |
| :--- | :--- | :--- | :--- | :--- |
| layout02 | 6：countertop, lower_cabinet_doors, lower_drawers, side_base_cabinet, sink_base_cabinet, sink_faucet | 7：built_in_oven, counter_box, counter_cylinder, lower_drawers, side_base_cabinet, sink_basin, sink_faucet | built_in_oven, counter_box, counter_cylinder, sink_basin | countertop, lower_cabinet_doors, sink_base_cabinet |
| layout04 | 3：base_cabinets, countertop, upper_cabinet | 5：base_cabinets, counter_box, countertop, dishwasher, stovetop | counter_box, dishwasher, stovetop | upper_cabinet |
| layout05 | 6：left_base_cabinet, middle_drawer, right_base_cabinet, sink_base, sink_basin, upper_drawer | 7：counter_box, countertop, left_base_cabinet, lower_drawer, right_base_cabinet, sink_basin, upper_drawer | counter_box, countertop, lower_drawer | middle_drawer, sink_base |
| layout07 | 7：adjacent_cabinet_door, adjacent_lower_cabinet, countertop, right_sink_door, sink_base_cabinet, sink_basin, sink_faucet | 7：adjacent_cabinet_door, adjacent_lower_cabinet, counter_cylinder, countertop, right_sink_door, sink_basin, sink_faucet | counter_cylinder | sink_base_cabinet |
| layout09 | 3：island_countertop, navy_island_base, red_base_cabinet | 5：cooktop, counter_box, drawer_unit, navy_island_base, red_base_cabinet | cooktop, counter_box, drawer_unit | island_countertop |

真实运行的 5/5 都产出了可加载 scene.xml 并通过交互测试，但都没有自由件、实体数
为 3–7；最终 5/5 的自由件与达到 ≥5 实体所需的补充实体全部来自离线补建。离线补建
由 `tools/phase3_offline_scene_measure.py` 调用 `_ensure_exported`/`_ensure_pose`
完成；最终移除的实体是补建时导出失败/被判 stale 的物体。

**P-Pen 口径**：静止状态下 `mj_geomDistance < -2 mm` 的 Link 对 / 全部 Link 对；
fixture–fixture 对（含物体内 fixture Link 对）因重建盒无法表达设计装配而声明
`contact_exempt`，自由件参与的所有对一律检查。分母仍是场景全部 Link 对；
与论文数值不可直接比较。豁免清单与不豁免对照数字已在 §3.1 披露。

## 4. 未解决问题

- **C5 不通过（1/5）**：自由件 SAM3 实例分割失败，深度区域回退给出 2–3 m 粗盒，
  自由件位姿/尺寸错误，造成 1.4–2.5 m 的穿透；fixture 对的全豁免又掩盖了问题。
  修复方向需设计确认（重做自由件测量/放置，或按记录失败提交）。
- C8：端点长上下文读超时；`p8_gt_fixed` 20/20 重跑进行中，完成后补记成功率。
- 场景重建的几何保真度有限（多数 fixture 用测量盒/简化程序）；C5 只判 P-Pen、
  可加载与交互，未判外观/结构 IoU。
- 模型行为不确定性：同一提示下工具序列会变化；不设复现门槛，回执已落盘。
- P9 合并等待用户决定（`phase3` 分支已推送，未合并）。
