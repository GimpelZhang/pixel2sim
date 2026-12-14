# Phase 3 → Phase 4 交接

## 1. 本阶段产出的数据（Phase 4 工具沉淀的原料）

运行根目录：`/mnt/E/pixel2sim/runs_p3/`

- `p8_perceived_*` / `p8_gt_*`：物体端到端评估（C4/C8），每个物体一个子目录。
- `p8_scenes_*`：场景端到端评估（C5），每个场景一个子目录。
- `p5_smoke_*`：真实模型冒烟（单物体、双物体场景、预算熔断）。
- `p2_retrieval_eval.json`：检索评估；`collider_compare2.json`：P4 对比。

每个 run 目录：

```
traces/tool_receipts.jsonl      # 每调用一条：ordinal, verb, args_digest,
                                # elapsed_ms, record_bytes, images, error,
                                # budget_left, role
objects/<object_id>/            # program.py, evidence/, fit.json, report.json,
                                # author_summary.json, look/
scene/                          # plan.json, scene.xml, scene_report.json
summary.json                    # 协调器汇总（调用数、轮次、场景报告）
```

回执 schema：`docs/phase3/receipt_schema.md`。回执是 Phase 4「工具沉淀/类 RSI」的
唯一数据源：成功/失败的动词序列、参数摘要、耗时、预算余额都可直接聚合。

## 2. 工具面（Phase 4 复用）

- 注册表：`src/p2s/mcp_server/registry.py`，15 个动词，严格 pydantic 模式，
  类型化失败，逐调用回执，预算熔断。
- 角色表面（CP1）：`object_author` 11 个、`coordinator` 12 个；同注册表按角色过滤。
- FastMCP 绑定：`server.py`；`python -m p2s.mcp_server --list [--role ...]`。
- 后端：`backend.py`（build/fit/validate/look/measure/scene_planes/integrate/
  export_scene），测量在 `src/p2s/measurement/`，场景装配/扫描在 `src/p2s/scene/`。

## 3. Agent 编排

- `src/p2s/agents/llm_client.py`：Anthropic Messages API，多图、原生 tool use、
  重试与类型化错误；端点凭证只读环境变量。
- `budget.py`：角色预算/墙钟/收尾预留。
- `object_author.py`：单物体闭环（11 动词、系统提示注入编写指南）。
- `scene_coordinator.py`：计划 → 委派 → 集成 → 最多 3 轮修复；`plan_override`
  供冒烟/测试使用。
- 预算：物体 24 调用 / 30 min；协调器 64 调用 / 3 h；收尾预留 4/8 调用。

## 4. 已知限制

1. **感知前端**（继承 Phase 2）：SAM3 掩码 22/30、MoGe 深度 30/30；细长/薄件
   的掩码退化会把误差带入 C4。C8 的 gt 证据基线用于量化这部分损耗。
2. **拟合**（继承 Phase 2）：Framed IoU 达标但参数找回有限；不可识别常量保持
   先验/扰动值。编写指南要求结构常量用字面量，不交给拟合。
3. **P-Pen** 是工程化近似：`mj_geomDistance < -2 mm` 的 Link 对 / 全部 Link 对，
   含跨物体与父子对，遵守 `contact_exempt`；与论文数值不可直接比较。
4. **测试集刚体稀缺**：NeoWorld-10K 仅 2 个无关节物体，未见物体中只有 1 个；
   分层条件「刚体 ≥3」不可满足，已记录为数据集限制。
5. **场景是 fixture 为主**：RoboCasa 默认 Kitchen 无自由小件；本阶段显式生成了
   2 个（box/cylinder）用于交互测试。其余静态结构按论文 A.2.1 的测量方式压缩。
6. **C5 最终状态**：5/5 通过（收紧口径：P-Pen <3% 且 checked>0 且最大穿透
   ≤5 cm；每场景 6–9 实体、2 个自由件、交互全过）。最终 scene.xml 在
   `runs_p3/p8_scene_relax`（layout02）、`p8_scenes_relax4`（04/05）、
   `p8_scenes_relax79`（07/09）；证据与豁免见 `docs/phase3/c5_exemptions.md`。
   已知限制：fixture 局部簇回退可能测成 5–30 cm 的小盒，尺寸保真度有限。
7. **家具未锚定**：所有实体以 free body 集成，交互测试的 5 N 推力覆盖全部实体；
   建议 Phase 4 评估 anchored 导出（固定家具用 static/weld/equality），把推拉
   测试限定到可动件并补测锚定后的稳态。
8. **模型行为不确定性**：同一提示下工具序列会变化；回执落盘但不设复现门槛。
9. **RoboCasa 环境**：独立 venv（`/mnt/E/venvs/robocasa`，mujoco 3.3.1），
   与 p2s 容器环境（mujoco 4.1）隔离；场景渲染脚本在 `tools/phase3_render_scenes.py`。

## 5. 候选改进（Phase 4）

- 用回执数据做「动词序列 → 成功/失败」的挖掘，沉淀常用程序模板与错误修复策略。
- 为 `look`/`fit` 增加结构化视图残差（当前只有 per-view IoU），支撑轮次修复的
  自动问题归因。
- 场景侧：实现论文 A.2.1 的「同款成排」共享程序与台面/盒体的批量测量，
  降低每场景实体数。
- 场景侧：anchored 导出与锚定后稳态评估；fixture 局部簇回退加尺寸下限/形状先验，
  避免把柜体测成 5–30 cm 小盒。
- 感知：SAM-HQ 精修（Phase 2 可选路线）与细长件掩码改进。
- 拟合：按程序类型选择配置（conv2）、多候选 CEM + Adam（Phase 2 交接）。

## 6. 交付状态

- 分支 `phase3` 已推送到 `origin/phase3`（最新提交见台账），**按用户决定保留，
  未合并到 `main`**。
- C5 的跨场景感知缺口移交 Phase 4；C1–C4/C6/C7 通过，C5 1/5，C8 部分。
