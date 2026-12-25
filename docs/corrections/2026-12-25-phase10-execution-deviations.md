# 更正记录：Phase 10 执行与最终计划偏差（2026-12-25 事后审计）

- 性质：**执行偏差与文档口径更正**；Phase 10 封存判定**不追溯改判**，不重算数字、
  不改阈值、不动 `runs_p10`/`regression_p10` 旧证据。
- 审计背景：`p2s_worker10` 会话首条记录 2026-12-24 **12:27:35 +08**，而
  `~/robot/pixel2sim_phase10_plan.md` 最终修订 mtime **12:52:18**（晚 25 分钟）。
  worker 在 P0 冻结（13:00:01）前适配了 v2 的 P0 门禁内容，但以下最终计划条款未完整
  执行或存在文档不一致。

## 1. 偏差清单

| # | 最终 plan 条款 | 实际执行 | 处理 |
| :--- | :--- | :--- | :--- |
| 1 | **P1 步骤 2** 邻接/copypose（Pair 专项）：按测量证据+类别先验校正邻接相对偏移 | `docs/phase10/placement_refine.md` §1 明写“未新增无证据邻接偏移规则，作为遗留如实记录” | 已披露；**未实现**（无追溯改判） |
| 2 | **P1 步骤 3** 点云有向盒拟合替代 AABB | `src/p2s/measurement/box_refit.py::_robust_bbox` 为逐轴 2–98% 百分位 AABB；无 OBB 实现；docstring “orientation-aware” 表述过强 | 口径更正：docstring 描述不表示已实现 OBB；**未实现 OBB** |
| 3 | **P2 步骤 2** 对象 RSI 语义部件（Phase 8 P6(i) 口径 + 补件后 F3 地板复跑护栏） | `docs/phase10/room_structure.md` §1.4：“Phase 10 未新增对象程序补件……如实记录为该子项未扩展”；追加“护栏复跑无对象几何变化” | 已披露；**未扩展** |
| 4 | **§6 表 / F4** `configs/critic_model.yaml` 输入证据白名单须含 **RGB/掩码/深度**（GT 禁入） | 实际 yaml allowed 仅 `runtime_rgb_views`、plan 对象表、测量盒/交付中心；无 masks/depth；`docs/phase10/model_critic_pilot.md` 开头写“白名单 RGB/掩码/深度/测量盒摘要”，但 §1 实记模型只看 4 张 runtime RGB+对象表 → 文档与配置不一致 | **配置口径更正**：实际证据输入=RGB 视图+对象/测量/交付表；无掩码/深度。4 calls、GT-free 校验与负结果不受影响 |
| 5 | **P5 步骤 1** P1/P2/P3 改进迁入真实域 | `docs/phase10/real_photos_v6.md` 管线仅含 Phase 9 P1 关联/回炉 + **P3 扩类目先验** + Phase 9 P4 材质参数化 v2；Phase 10 P1 摆位精化与 P2 结构几何未迁入（tabletop 无结构/夹具，适用性未在文档说明） | **部分迁移**：实际迁入=P3 priors + 材质迁移；P1/P2 未迁；F5 判定（C5 0/5 未达、material/lighting/exe 过、HB 已跑）不变 |
| 6 | **§6 表** 新增 `tools/phase10/partnet_sample_eval.py` | 仓库无此文件（`tools/phase10/` 仅 phase10 其它工具；部分任务为软项且本地无 PartNet 数据未跑，已在 `judge_artic.md` 如实记录） | 文件缺失记录；F6③ 软未达如实，不追溯 |
| 7 | **P0 步骤 1** “建议平面锚定主仪器、Umeyama 对照列” | `configs/gate_p10.yaml` 冻结 **Umeyama 主仪器**、平面锚定对照（RMS 0.130 vs 0.056；平面锚定 OCD 101.59 vs 98.40，证据支持） | 偏离“建议”（非硬条款）；证据与选择已在 `placement_residual.md`/验收报告披露 |
| 8 | P1/P2/P3/P4/P7 完成判据含“D1 全绿” | 只跑 P0 基线 D1（与 P5 长跑并发）与最终 D1（首次最终并发失败归档、空闲机重跑干净）；未每任务后各跑一次 D1 | 完成判据字面偏差；最终 D1 干净 ok=true（`regression_p10/final`） |

## 2. 合规确认与影响评估

- **验收终态不变**：F1 未达、F2 未达、F3 过、F4 过、F5 未达、F6 过、F7 过
  （`/mnt/E/pixel2sim/runs_p10/final_gate.json`）。未发现阈值放宽、比较集合修改或
  因上述偏差造成的假通过。
- 偏差 1/2/3 所在 P1/P2 均为已如实记录的负结果/未达项；偏差 4 的 F4 试点结论
  （4 calls 返回空修正、Obj +0.0 不扩展）与 GT-free 校验不变；偏差 5 的 P5 F5①
  C5 0/5 未达结论不变；偏差 6 为软项；偏差 7 为有证据的仪器选择；偏差 8 最终 D1 干净。
- **后续轮次要求**：plan 最终修订后，worker 必须重新读取 final plan 并产出“条款→
  任务/门禁/文件”逐条对照表（模板见 `docs/plan_conformance_checklist.md`），
  文档中不得声明未实现的算法/输入（本次偏差 2/4 类型）。
- 本文件仅追加更正说明，不改 Phase 10 封存文档与旧运行数字；对外复述引用 Phase 10
  结论时须同时披露上述偏差范围（尤其 critic 输入不含掩码/深度、P1 无 OBB/邻接规则、
  P2 无 RSI 补件、P5 未迁 P1/P2）。
