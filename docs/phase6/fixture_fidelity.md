# Phase 6 P1 · fixture 位置/尺寸保真复测（F1）

## 1. 口径（沿用 CP2 / Phase 5 定义）

- 预测 fixture：`scene.xml` 中非 free 对象的 world AABB；存在 `scenes_p3/<scene>/plan.json`
  的非 free object 数 8/场景，共 40。
- GT 实例：`scenes_p3/_gt/<scene>/fixture_boxes.json` 中 `group` 属于 plan 的实例
  （62 个）；bbox IoU ≥0.3 贪心一对一匹配；匹配对的尺寸误差为三边最大相对误差，
  匹配对 <5 时的中位数只作附注；覆盖率 = 匹配对数 / 预测 fixture 数，
  同时报告绝对匹配数。
- 输入：修复后的 `scenes_p3`（重渲染 RGB/cameras、重跑 MoGe 深度）；旧输入保存在
  `scenes_p3_broken_baseline/`，旧数字只作参考。

## 2. 基线 / before / after 对照

| 运行 | 输入 | 测量/摆位 | predicted | matched | 覆盖率 | 尺寸误差中位数 | 证据 |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| Phase 5 基线（历史） | 旧（标定损坏） | Phase 5 | 47 | 1 | 2.1% | 0.2024（1 对，附注） | `runs_p5/fixture_baseline_hybrid_final_v2.json` |
| P1 legacy | 新 | Phase 5 旧 fallback + 旧 `SIZE_CAPS` | 40 | 0 | 0.0% | — | `runs_p6/p1/eval_legacy.json` |
| **P1 fixed** | 新 | `scene_fixtures.py`（自由物标定 + 面 run/拷贝摆位 + priors）+ replay | **40** | **13** | **32.5%** | **0.2269** | `runs_p6/p1/eval_fixed.json` |

F1 判定：硬门禁覆盖率 ≥30% **通过**（13/40=0.325）；尺寸误差中位数 ≤0.25 **通过**
（0.2269）；软目标覆盖率 ≥60% **未达（如实记录）**。

## 3. 逐场景（new fixed）

| scene | predicted | matched | coverage | 匹配对 IoU | 尺寸误差中位数 | 未匹配预测 |
| :--- | ---: | ---: | ---: | :--- | ---: | :--- |
| robocasa_layout02_style01 | 8 | 4 | 0.500 | 0.76, 0.73, 0.63, 0.40 | 0.257 | cab_2, cab_main, fridge_top, stack_4 |
| robocasa_layout04_style03 | 8 | 1 | 0.125 | 0.39 | 0.047 | bottom, cab_main, fridge_cab, stack_1/2/3, top |
| robocasa_layout05_style05 | 8 | 2 | 0.250 | 0.86, 0.56 | 0.113 | cab_1/2/3/main, stack_1/4 |
| robocasa_layout07_style07 | 8 | 2 | 0.250 | 0.37, 0.34 | 0.227 | cab_1/2, island_stack_1, stack_1/2/4 |
| robocasa_layout09_style09 | 8 | 4 | 0.500 | 0.58, 0.50, 0.37, 0.32 | 0.238 | cab_1/2, side_bottom, stack_3 |

匹配对明细（部分尺寸误差略高于 0.25，中位数按 CP2 汇总口径为 0.2269）：
- layout02 stack_3→stack_3_main IoU0.763 err0.257；stack_5→stack_4_main 0.728/0.257；
  island_stack_1→island_stack_1_island 0.63/0.189；top→cab_main_main 0.401/0.306。
- layout04 oven→stack_2_left 0.39/0.047。
- layout05 stack_3→stack_3_left 0.859/0.119；stack_2→stack_3_main 0.557/0.107。
- layout07 stack_3→stack_4_main 0.375/0.227；stack_5→stack_2_main 0.343/0.227。
- layout09 stack_2→stack_1_left 0.578/0.238；stack_5→stack_2_main 0.497/0.226；
  stack_1→stack_2_left 0.374/0.238；stack_4→stack_3_left 0.320/0.826。

## 4. 机制与局限

- 每个非 free plan 条目均由 `measure_plan_fixtures` 产生：自由物锚点做逐视角公制深度
  标定 → 竖直面 runs → 支撑谷底切分 → 去墙面双带 run → `copy_pose.row_initial_poses`
  生成同类拷贝 tile → `fixture_priors.yaml` 补全尺寸/高度 → 按 base/island/upper
  分类择优分配；无候选的条目用 prior fallback 盒（`untrusted=true`）保留在预测中。
- 未达软目标（60%）的直接原因：上柜在本批相机仰角下仅露出底部窄条，上柜面 run
  难以区分；无观测掩码时不能可靠分清同一壁面 run 中被遮挡/未计划柜体；个别柜体
  （如 layout09 stack_3_left 宽 0.35m）与平铺宽 0.85m 的尺寸先验偏离大。
- 静态审计：模块与单测随 D1 回归通过；box-proxy replay 无 SAM 观测掩码，故该次
  回放不产生 silhouette/edge issue 数字（不造观测掩码）；Phase 5 旧输入审计基线
  （6+7 issues）保留在 `docs/phase5/fixture_fidelity.md`。
- 故障注入复测：15/15 检测、15/15 归因、3/3 小件删除，见
  `docs/phase6/fault_injection.md`。
