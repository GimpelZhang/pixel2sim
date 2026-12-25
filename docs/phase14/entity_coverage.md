# Phase 14 P1 · 实体覆盖攻坚（F1）

- 运行根：`/mnt/E/pixel2sim/runs_p14/p1/`（arms：`reproduce`、`split`、
  `merge_refine`、`adjacency`、`combination`）；基线 = Phase 13 终值
  （`runs_p13/p1`，`entity_summary.json` 0.3333/0.5263/0.0576/80.25/47.83%）。
- 代码：`src/p2s/scene/entity_split.py`（几何分裂物化）、
  `src/p2s/scene/entity_merge.py`（扩展：护栏上限 `max_shift_m`）、
  `src/p2s/scene/entity_adjacency.py`（实体级邻接模型）、
  `src/p2s/agents/plan_completeness.py`（图像证据+类别先验的规划完备性审计）+
  `scene_coordinator.PLAN_PROMPT` 通用完备性清单；
  `tools/phase14/gt_unmatched_audit.py`、`tools/phase14/entity_eval.py`；
  单测 `tests/unit/scene/test_phase14_split_adjacency.py`（4 passed）+
  `test_phase13_entity.py`（7 passed）+ gate 单测 11 passed。
- 零模型调用、确定性、GT-free 运行期（GT 只在评估侧读取；未把 GT 实体清单喂给
  规划器）；冻结仪器 `semantic_v2` + Umeyama；同集冻结列 57/58 + 全量列 90/134
  双列披露。

## 1. 实现（对应计划 P1 步骤 ①–⑤）

1. **规划完整性（GT-free）**：`p2s.agents.plan_completeness.audit_run` 以计划对象的
   感知证据掩码并集对照有效像素，逐场景统计未覆盖证据区域（9 场景均检出候选区域，
   报告 `runs_p14/p1/plan_completeness_report.json`）；候选仅按公开类别先验标注，
   **不读取 GT、不把 GT 清单喂给规划器**；`PLAN_PROMPT` 增加通用公开夹具类清单
   （base/wall cabinets、island、counter、fridge、oven/range、microwave、cooktop、
   hood、dishwasher、sink、coffee machine、toaster、小物件）。本阶段零规划补全调用
   （候选对象需后续预算授权后 authoring；如实披露）。
2. **几何分裂物化（`entity_split.py`，硬 F1⑤）**：对 Phase 13 的 5 个已采纳 split
   提案逐一提请：把父对象视觉网格在运行期世界系沿提案分裂轴按部件边界做**精确平面
   裁剪 + 断面封盖**（纯 numpy；按连通壳分别裁剪/封盖，避免壳间重合面；内部切面
   避让已有顶点坐标平面；输出网格经 `mesh_integrity.inspect_file` 校验闭合），生成
   独立子对象 `<parent>_p<i>`（闭合网格 + 碰撞盒 + inertial + facts/fit/program
   元数据），更新 `plan.json`（父项替换为子项、依赖重映射）、清理父子材质/RSI 记录、
   重新 `integrate` 生成 `scene.xml`；逐场景写 `scene/entity_split_log.json`，更新
   `entity_report.json`（`applied=true/materialized=true`）。**5/5 提案物化**为 12 个
   闭合子网格（layout02 `kitchen_island`→2、layout03 `side_wall_base_cabinets`→2、
   layout05 `return_cabinet_run`→2 + `upper_cabinets`→3、layout09
   `cooking_counter`→3），全部 `closed_part_mesh=true`。
3. **合并精化护栏版（`entity_merge.py` 扩展）**：`containment_refinement` 增加
   `max_shift_m=0.25 m` 上限（超限位移跳过并入日志）；`apply_entity_layer` 透传。
   运行期信号仅测量/包含证据（GT-free）；离线评估侧护栏核对。
4. **实体邻接模型（`entity_adjacency.py`）**：4 条规则 —
   `floor_align`（地板构件对齐公共地板高度，≤0.25 m）、
   `wall_cabinet_standard_height`（吊柜按公开标准中心高 1.80 m 挂墙，仅 clipped 或
   低于墙高时，≤1.80 m）、`countertop_attachment`（台面小件落于最近台面/岛台顶面，
   ≤0.30 m）、`run_front_align`（并排柜体/台面前后缘对齐，≤0.12 m/件）；全部为运行
   期竖直基准内平移（`delta_runtime = basisᵀ·delta_upright`），逐场景日志
   `scene/entity_adjacency_report.json`。支持规则子集消融。
5. **未匹配分解与迁移矩阵（F1④）**：`tools/phase14/gt_unmatched_audit.py` 逐 GT 对象
   输出（90 行，`runs_p14/p0/gt_unmatched_audit_baseline.json` 与
   `runs_p14/p1/gt_unmatched_audit_after.json`），状态/原因/修复动作可追溯；迁移矩阵
   `runs_p14/p1/gt_unmatched_migration.json` 与匹配集迁移
   `runs_p14/p1/migration_matrix.json`。

## 2. 臂结果（冻结仪器；同集 57/58 + 全量 90/134 双列）

| 臂 | 全量 Obj | 同集 Obj | 全量 Pair | 同集 Pair | 全量 OCD (cm) | 邻接中位 (m) | 份额 | 覆盖（含部件） | 护栏 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| reproduce（P13 终值） | 0.3333（30/90） | 0.5263（30/57） | 0.0576 | 0.1034 | 80.25 | 1.290 | 0.8269 | 47.83% | — |
| split（5/5 物化） | **0.3444**（31/90） | **0.5439**（31/57） | 0.0475 | 0.0862 | 80.64 | 1.292 | 0.8262 | 46.82% | **拒绝**（Pair 降 / OCD 升） |
| merge_refine（≤0.25 m） | 0.3333（30/90） | 0.5263（30/57） | 0.0576 | 0.1034 | **79.95** | 1.290 | 0.8263 | 47.83% | **采纳**（OCD −0.31 cm） |
| adjacency（全规则） | 0.3222（29/90） | 0.4737（27/57） | 0.0475 | 0.0862 | 86.61 | 1.310 | 0.8502 | 47.36% | **拒绝**（Obj/Pair/OCD 均退化） |
| combination（已采纳子集：merge_refine） | **0.3333**（30/90） | **0.5263**（30/57） | **0.0576** | **0.1034** | **79.95** | **1.290** | **0.8263** | **47.83%** | **通过**（交付臂） |

- **护栏判据（离线评估侧）**：全量 Obj、同集 Obj、Pair 不降；OCD（全量/同集）不升；
  未通过者回退并如实披露。`split` 带来 +1 Obj/同集 +1（layout09 `cooking_counter`
  三分后新增通过），但 layout09 Pair 0.091→0.0，触发护栏回退；`adjacency` 全规则
  退化（布局 05 因整场景错位/地板中位对齐扰动）被回退。
- **邻接模型规则消融**（`runs_p14/p1/arm_eval_abl_*.json`）：`run_front_align` 无可
  触发配对（无操作，0 变化，护栏通过）；`floor_align` 0.3222/0.5088/Pair 0.0475；
  `wall_cabinet_standard_height` OCD 78.77 但 Obj 0.3222 同集 0.5088（丢 1 通过）；
  `countertop_attachment` 同集 0.4912/OCD 87.19。结论：邻接模型在本测量底座上不成立。
- **交付臂** = `combination`（仅 `merge_refine` 通过护栏）：全量 Obj 0.3333、同集
  0.5263、Pair 0.0576、OCD 79.95、邻接中位 1.290、份额 0.8263、覆盖 47.83%。

## 3. GT 未匹配分解（基线，90 GT；F1④）

基线（P13 终值，`runs_p14/p0/gt_unmatched_audit_baseline.json`）：

| 状态 | 数量 | 原因归类 |
| :--- | ---: | :--- |
| matched_passed | 30 | — |
| wrong_assignment_center（已匹配但中心超容差） | 26 | 分配错误 |
| wrong_assignment_consumed（兼容预测被其他 GT 占用） | 30 | 分配错误 |
| unmeasured（已规划未交付） | 2（layout05/09 `p3_free_box`） | 未测量 |
| unplanned（无兼容交付/计划对象） | 2（layout06/08 `coffee_machine`） | 未规划 |
| unassigned | 0 | 未分配 |

原因计数：未规划 2、未测量 2、未分配 0、分配错误 56（共 60 个未通过 GT；四类分类法
齐备）。交付臂相对基线的迁移：`matched_passed` 30→30、其余逐一保持（无增减；迁移
矩阵 transitions 见 `gt_unmatched_migration.json`）。**分解解读**：主桶是分配错误
（56/60）——38 个为多 GT 共享少数交付盒被贪心分配占用（consumed 30 + center 26 中
多数源自跨场景测量/几何错位），2 个未规划为 `coffee_machine` 缺失，2 个未测量为
自由小件未交付；未分配 0。仅做实体分裂物化可回收 1 个 Obj（layout09），远不足以
补齐档线——与 P13「实体覆盖/几何测量误差为主」归因一致。

## 4. F1 两态判定（不改门槛）

| 判据 | 阈值 | P13 基线 | Phase 14 P1 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① 全量 Obj@25%（软 0.50） | 硬 ≥0.42 | 0.3333 | **0.3333**（同集 0.5263） | **未达** |
| ② 固定分母覆盖 | 硬 ≥60% | 47.83% | **47.83%**（不含部件 46.84%） | **未达** |
| ③ 测量残差份额 | 硬 ≤0.65 | 0.8269 | **0.8263** | **未达** |
| ④ GT 未匹配分解闭环（90 对象+迁移矩阵） | 硬 | — | 90/90 逐对象可追溯（四类齐备）+ 迁移矩阵 | **过** |
| ⑤ 实体分裂物化 ≥3/5（单测+日志+场景集成） | 硬 | 0/5（提案） | **已物化 5/5**（12 闭合子网格，场景集成、单测 4 passed、逐场景日志）；**已采纳 0**（交付臂护栏拒 split 臂：Pair 0.0576→0.0475） | **过**（CP1 判读：物化与采纳分列，5/5 物化计过、采纳回退如实） |
| ⑥ Pair ≥0.12 且邻接 ≤8cm 且降 ≥50% | 硬双条件 | 0.0576 / 1.290 | **0.0576 / 1.290** | **未达** |
| 实体层上线（单测/迁移/日志/归因/物化） | 硬 | 否（split 未物化） | 单测 4+7 passed、迁移/日志/归因/物化齐备 | **过** |

**F1 整体（硬）判定：未达**（①②③⑥ 未达；④⑤ 与上线项过）。

**CP1 判读（p2s_design，2026-12-27）**：确认 F1 两态判定；**已物化未采纳**必须显著
分列——split 臂 5/5 提案几何物化（能力已交付）但护栏拒绝采纳（Pair 0.0576→0.0475，
防取舍护栏正确执行）；护栏三拒（split/adjacency）+ 一收（merge_refine）。GT 未匹配
分解表价值高：**wrong_assignment 56/90 是最大桶**（兼容预测被其他 GT 占用 30 + 中心
超容差 26），精确锁定档线卡点，入收官。

机制结论：5 个分裂提案已几何物化并入场景（**已物化未采纳**：仅带来 1 个额外 Obj
通过且伤 Pair，被护栏回退）；合并精化仅 OCD −0.31 cm；邻接模型规则退化；规划完备性
审计与通用清单上线但本阶段零调用。
主桶仍为测量/几何误差与多 GT 共享少数交付盒的分配结构，需对象级重作者/网格重建
或测量底座改进（Phase 15 建议）。交付臂 = combination（仅 merge_refine），F1①–③⑥
两态如实未达。

## 5. 一致性

- §6 文件：`tools/phase14/gt_unmatched_audit.py`、`src/p2s/scene/entity_split.py`、
  `src/p2s/scene/entity_merge.py`（扩展）、`src/p2s/scene/entity_adjacency.py` 存在且
  为入口；`tools/phase14/entity_eval.py` 为评估入口；单测 4 passed + phase13 entity 7 passed + gate 11 passed。
- GT-free 运行期：所有机制只读运行期测量/实体/竖直基准/类别先验；GT 只在
  `gt_unmatched_audit.py` 与 `entity_eval.py` 评估侧读取；未把 GT 实体清单喂给规划器。
- 偏差披露：split 臂物化 5/5 但交付臂因护栏回退（Pair 降）；规划补全调用 0（候选
  待 authoring）；邻接模型被护栏回退并附规则消融；`split` 臂清理父对象 RSI 部件
  致覆盖 −1.0pp（交付臂未受影响 47.83%）。
