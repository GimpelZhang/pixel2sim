# Phase 3 验收报告（草稿）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase3_plan.md`（2026-12-11） |
| 执行台账 | `~/robot/pixel2sim_phase3_Complete.md` |
| 分支 | `phase3`（自 `main@a5f6e01`） |
| 状态 | **草稿**：代码与模拟测试完成；真实模型端到端评估待 P8 运行 |

## 1. 验收结果（C1–C8）

| # | 判据 | 状态 | 证据 |
| :--- | :--- | :--- | :--- |
| C1 | FastMCP 工具面：严格模式、类型化失败、逐调用回执、预算熔断；模拟 Agent 集成测试通过 | **代码与模拟测试通过** | 15 动词（按角色 11/12）；`tests/unit/mcp_server`、`tests/integration/test_agent_loop_mock.py` |
| C2 | 检索库：NeoWorld-10K；20 条查询 ≥15 命中；少样本注入 | **通过**：16/20 同类目 | `docs/phase3/retrieval_eval.md` |
| C3 | 单物体闭环：5 开发物体程序可执行 5/5、≤24 调用、过物理门禁 | **通过**：5/5 可执行、5/5 物理、最大 20 调用 | `runs_p3/p8_c3_dev/` + `p8_c3_retry/` + `p8_c3_tvfix/`；Framed 0.603–0.855 |
| C4 | 端到端（物体）：20 未见物体可执行率 ≥85%、记录 Framed IoU | **通过**：20/20（100%），Framed 均值 0.675，最大 22 调用 | `runs_p3/p8_perceived_20261212_055334/summary.json` |
| C5 | 端到端（场景）：5 组 RoboCasa365，P-Pen < 3%，scene.xml 可加载并过交互测试 | 输入就绪；待 P8 场景运行 | `scenes_p3/`、`runs_p3/p8_scenes_*/summary.json` |
| C6 | 预算与超时：协调 ≤64/场景、物体 ≤24/物体、3h/30min；超时保护 | 熔断已在真实运行触发 | `runs_p3/p5_budget_trigger/`（2 调用后 budget_exhausted） |
| C7 | 可观测性：回执与结果存档；Phase 4 交接 | 回执/运行目录就绪 | `traces/tool_receipts.jsonl`、待写 `docs/phase3/phase4_handoff.md` |
| C8 | 诊断基线（只记录）：真值证据的可执行率与 Framed IoU | **部分完成**：14/20 尝试（端点长上下文读超时），约 10 个可执行 | `runs_p3/p8_gt_partial_lines.txt` |

## 2. 与计划的偏离

1. **刚体 ≥3 不可满足**（数据集限制）：NeoWorld-10K 全体仅 2 个无关节物体，未见物体中
   只有 1 个。测试集实际为刚体 1、铰接 19。记为数据集限制，不影响 C4 口径。
   详见 `docs/phase3/dev_objects.md`。
2. **角色工具面**（CP1）：Object Author 11 个、Coordinator 12 个（去掉物体侧
   `fit_pose`，协调器补 `build`/`look` 只读状态卡）。
3. **P-Pen 口径**：工程化近似，静止状态下 `mj_geomDistance < -2 mm` 的 Link 对 /
   全部 Link 对；含跨物体与父子对。与论文数值不可直接比较。
4. **场景来源**：RoboCasa365（论文同款数据集），替代路线图的自拍 5 组桌面场景。

## 3. 未解决问题

_随 P8 结果填写。_
