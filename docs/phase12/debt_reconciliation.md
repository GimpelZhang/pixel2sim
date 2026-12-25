# Phase 12 · 偏差债清偿对账表（计划 §3.2 逐项）

| 审计项 | 计划状态 | 清偿/闭环 | 证据 |
| :--- | :--- | :--- | :--- |
| P10-P1 邻接/copypose 未实现 | 开债 | **清偿（实现完成）**：`src/p2s/scene/copypose_full.py` 实现同类平铺/贴墙/贴台面规则；规则单测 4 passed；9/9 场景摆位日志 `scene/copypose_full_report.json`；与 P4 布局 v2 求解器集成（`layout_optimize.optimize_scene_v2`） | `docs/phase12/layout_v2.md`；`runs_p12/p4/layout_v2_summary.json`（copypose_rules_unit_test_passed=true、per_scene_placement_log_recorded=true、integrated_with_layout_v2=true） |
| P10-P1 OBB 未实现（AABB docstring 过强） | 开债 | **清偿**：`src/p2s/measurement/obb_fit.py`（旋转卡壳+鲁棒 2-98 分位+先验约束）替代 AABB 百分位；接入 `precision.py` 输出；单测 4 passed；docstring 与实现一致自动校验=true；贡献表成文 | `docs/phase12/obb.md`；`runs_p12/p2/obb_summary.json`、`obb_contribution.json` |
| P10-P2 RSI 语义部件未扩展 | 开债 | **清偿**：`src/p2s/scene/parts_enrich.py` 生成面板/门缝/倒角/台沿视觉部件，9/9 场景共 199 部件（世界 AABB 校验，预测盒零变化）；接入 `dsl/helpers.py` | `docs/phase12/parts_textures.md`；`runs_p12/p3/parts_textures_summary.json`（parts_scenes_with_rsi=9） |
| P10-P0 主仪器 Umeyama | 已闭（合规） | **归档确认**：F5① `instrument_archive.json` 记录证据（RMS 0.056 vs 0.130；OCD 98.40 vs 101.59）；本阶段零切换（gate_p12 instrument.frozen=true） | `docs/phase12/instrument_benchmark.md §1`；`runs_p12/p6/instrument_archive.json` |
| P10-P5 仅迁 P3（P1/P2 未迁） | 已闭（P1 负结果、CP2 批准；P2 未迁适用性说明按偏差档补注） | **闭环（补注适用性）**：P1（precision.py）在 P11 合成域持平/负且本阶段 P1 消融显示 scale_refit 负贡献，不引风险；P2 材质迁移在 P11 v7 已验证（ΔE 28.58→26.98）并本阶段 v8 继续迁移；适用性说明入档 | `docs/phase12/real_photos_v8.md`；本表 |
| 逐任务 D1 缺跑 | 已裁定可接受（终态 D1 承担） | **机制化**：`docs/phase12/plan_conformance_checklist.md §5` 新增「D1 义务范围」声明（P0 基线 D1 双跑 + 集成 D1 + 终态 D1 双跑+compare；逐任务 D1 由终态 D1 承担保护意图）；冻结清单经 amendments 记录 | `docs/phase12/plan_conformance_checklist.md §5`；`docs/phase12/p0_freeze.json::amendments` |
| P11 critic_model 白名单文档偏差 | 已修（RGB=白名单子集） | 无新债（延续） | Phase 11 封存文档 |
| P11 份额/F3/档线口径 | 已补正（539f24b） | 无新债（延续；Phase 12 gate 直接采用最终口径） | Phase 11 封存文档 |
| PartNet pilot-500 非官方 77 | 开债 | **清偿**：F5② 论文基准 77 清单（SINGAPO test split）落盘 manifest+sha256+申请/响应记录；确定性前 12 对象 E.6 实测 12/12；官方 SAPIEN gated 不可得如实记录；GT 资产 vs 论文重建资产限定与 pilot-500 sha256 差异脚注随数字携带 | `docs/phase12/instrument_benchmark.md §2`；`runs_p12/p6/partnet77_summary.json`；`/mnt/E/pixel2sim/datasets/partnet_mobility/singapo77/` |
| range_oven sweep 1→7 | 开债 | **清偿（定性入档）**：根因=零范围关节 `range="0 0"` 被 MuJoCo 视为无限（3 个伪 sweep 对）+ 脚柱嵌入 body（4 个 authored rest 重叠）；复现 7 对→编码 4 个零范围关节后 4 对；range IoU 0.453 由 door_hinge 可行区间导出，**指标可信**；不追溯改 Phase 9/11 | `docs/phase12/instrument_benchmark.md §3`；`runs_p12/p6/range_oven_summary.json`；`tools/phase12/range_oven_eval.py` |
| P12 v1 自身错误（仪器方向反转、ΔE 删弱） | 本次审查发现，v2 已修 | **已闭**：按 v2 计划执行（`p0_freeze.json` 记录 v2 计划 sha256/mtime；ΔE 硬门槛 ≤20 保留） | `docs/phase12/p0_freeze.json`；`configs/gate_p12.yaml` |

## 未清偿项说明

本表偏差债全部闭环；F1/F2/F3 硬指标未达为**如实未达结果**（非偏差债），已按两态判定
记入 `docs/phase12/acceptance_report.md` 与 `docs/phase12/closeout_assessment.md`。
