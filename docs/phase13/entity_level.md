# Phase 13 P1 · 实体级重建（F1）

- 运行根：`/mnt/E/pixel2sim/runs_p13/p1/`（交付臂 `entity_layer`）、
  `p1_baseline/`、`p1_refine/`（containment refinement 臂）；起点 =
  Phase 12 F1 终值 `runs_p12/p2`。
- 代码：`src/p2s/measurement/semantic_assign.py`（竖直基准、语义先验键修复、
  containment/拓扑实体组聚合、按实体组覆盖记账）、
  `src/p2s/scene/entity_merge.py`（证据门控 split/merge 推理、containment
  修订、实体层应用与日志）；评估 `tools/phase13/entity_eval.py`；单测
  `tests/unit/scene/test_phase13_entity.py`（7 passed）。
- 零模型调用、确定性、GT-free 运行期（GT 只在评估侧读取）。冻结仪器
  `semantic_v2` + Umeyama，零切换；同集冻结列 57/58 + 全量列 90/134 双列。

## 1. 实现（对应计划 P1 步骤 ①–④）

1. **语义分配层**（`semantic_assign.py`）：
   - `upright_basis_from_cameras`：由估计相机 rig 均值 up（`-T_world_to_cam[1]`）
     构造竖直基准；实测 9 场景运行时世界坐标并非 +z-up（例如 layout03 up ≈
     `[0,-0.905,-0.426]`），因此所有水平/包含关系判决都在竖直基准内进行；
   - `resolve_prior_category_key`：语义先验键修复——只有真正的平面类
     （countertop/backsplash/counter/wall/floor/ceiling）才用平面先验；
     `"wall cabinets"`/`"upper_wall_cabinets"` 等柜类类别解析到 `cabinet`
     先验（旧匹配把 "wall cabinets" 误判为 counter 平面先验，厚度/高度被压到
     0.1/0.2 m）；
   - `build_entity_groups`：containment（体积包含 ≥0.80 且中心在水平足迹内）/
     footprint attachment（小附件中心在父足迹内且体积 ≤15%）/ 声明的 plan
     依赖边 → 并查集聚合为组合实体组；自由件（`p3_free*`/`free`）永不并入
     固定实体；输出 `entity_id`（`entity::<root>`）、成员、union box 与关系；
   - `group_coverage_accounting`：元素级固定分母覆盖（P12 口径：每 GT 元素
     `min(delivered, GT demand)` 封顶；含 RSI 部件/不含部件双列）与**实体组级
     记账**（每实体组的已交付闭合面积、匹配 GT 元素、GT 需求）双列披露。
2. **合并/分裂推理**（`entity_merge.py`）：
   - **merge**：组合实体组的合并在实体清单中上线（`merge_group`，逐场景日志）；
   - **split**：证据门控 =（竖直基准下最长水平边 ≥1.20 m）且（测量证据
     `3D components ≥ 2`）且（非 untrusted）且（类别属柜体/台面/岛台/柜列）；
     通过时给出按公开标准柜体模数 1.0 m 的分裂提案（k = round(L/1.0)，上限 4）。
     9 场景共 **11 个合并组**、**5 个 split 提案**（例：layout02 `kitchen_island`，
     L=1.97 m、2 分量 → k=2）。**几何级 split 未物化**（需重写/重切已生成网格，
     超出 P1 零模型调用预算）：提案与 `applied=false` / `withheld_reason` 全部
     入日志，并在归因表报告分裂反事实；CP1 判读：split 未物化 → F1⑥ 记未达；
   - **containment refinement**（防取舍护栏臂）：对组合组内中心落在父足迹之外
     的部件做最小水平位移（9 场景 25 处），重新 integrate；
   - 每场景写 `scene/entity_report.json`（实体组、关系、merge/split 决策、
     证据、位移日志）。
3. **覆盖按实体组记账**：`group_coverage_accounting` 在每个评估场景中同时输出
   元素级（冻结口径）与实体组级（每实体组闭合面积/匹配 GT/需求）两套账本；
   P1 臂覆盖基线重测 47.83%（含 RSI 部件）/46.84%（不含部件），结构项沿用
   P12 P3 full 结构交付面积（常量披露）；与 P12 冻结 47.58% 的差 +0.25pp 来自
   P1 臂对象集（P12 P3 full 为外观臂），双值披露。
4. **迁移矩阵 + 归因表 + 桥表对照**：见 §2–§3；`runs_p13/p1/entity_summary.json`
   与 `entity_logs.json`。

## 2. 臂结果（冻结仪器，同集 57/58 + 全量 90/134 双列）

| 臂 | 全量 Obj@25% | 同集 Obj@25% | 全量 Pair | 同集 Pair | 全量 OCD (cm) | 同集 OCD (cm) | 邻接中位 (m) | 份额 | 覆盖（含部件） |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline（P12 终值 + RSI 部件） | 0.3333（30/90） | 0.5263（30/57） | 0.0576 | 0.1034 | 80.25 | 82.10 | 1.290 | 0.8269 | 47.83% |
| entity_layer（交付臂） | **0.3333** | **0.5263** | **0.0576** | **0.1034** | **80.25** | **82.10** | **1.290** | **0.8269** | **47.83%** |
| containment_refine（护栏臂） | 0.3444（31/90） | 0.5088（29/57） | **0.0475** | 0.0862 | 75.94 | 76.99 | 0.984 | 0.8239 | 48.18% |

- **防取舍护栏正确执行（负结果）**：containment refinement 虽使全量 Obj +0.011、
  OCD −4.3 cm、邻接 −0.306 m，但 Pair 0.0576→0.0475、同集 Obj 0.5263→0.5088
  （丢失 5 个冻结匹配、新增 2 个），违反无取舍护栏 → **回退**；交付臂为
  `entity_layer`（几何未变，指标与基线相同）。
- 迁移矩阵：交付臂相对 P12 终值无变化（丢失 0 / 新增 0）；`containment_refine`
  臂的迁移记录保留在评估 JSON 中（丢失 5：layout03 `stack_1`、layout04 `cab_main`
  / `stack_3`、layout07 `cab_1` / `stack_4`；新增 2：layout07 `cab_2` / `stack_2`），
  说明简单包含修订会扰动匹配集，护栏回退正确。
- **分裂反事实**（仅归因，不交付）：对 5 个 accepted 提案做 GT 框内均匀分区
  的离线模拟 → 全量 Obj 0.3222、OCD 89.35 cm、Pair 0.0475（均未优于基线）。
  结论：即便物化模式分裂，也无法逼近 F1① 0.42；瓶颈在每条实体的测量/几何
  尺寸误差（P12 已固化）与 authored 网格面积不足，而非实体分组粒度。

## 3. F1 两态判定（不改门槛）

| 判据 | 阈值 | P12 基线 | Phase 13 P1 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① Obj@25%（全量列；软 0.50） | 硬 ≥0.42 | 0.3333 | **0.3333** | **未达** |
| ② 固定分母覆盖（GT 组合体需求） | 硬 ≥60% | 47.58% | **47.83%**（含部件）/46.84%（不含） | **未达** |
| ③ 测量份额（plan 公式） | 硬 ≤0.65 | 0.8269 | **0.8269** | **未达** |
| ④ Pair ≥0.12、邻接 ≤8cm 且降 ≥50% | 硬双条件 | 0.0576 / 1.290 | **0.0576 / 1.290** | **未达** |
| ⑤ OCD ≤55 cm（全量）且同集 ≤80.25 | 硬双条件 | 80.25 / 82.10 | **80.25 / 82.10** | **未达** |
| ⑥ 实体合并/分裂/语义分配上线 | 硬：单测+迁移矩阵+日志+归因表 | — | 单测 7 passed、迁移矩阵/日志/归因表齐备；**几何 split 提案 withheld（未物化）**；CP1 设计判读：未物化不算上线 | **未达（从严，如实）** |

**F1 整体（硬）判定：未达**（①②③④⑤ 未达；⑥ 语义分配/合并/实体组覆盖记账
上线但 split 仅提案入日志、未物化 → CP1 判读从严记 **未达**）。机制结论：实体层（含简单 containment
修订）不能在 authored 几何/测量误差不变的前提下回收主桶；全量 Obj 不变、
覆盖仍 47.8%、份额仍 0.827，主桶根因与 P12 一致（测量框误差 + 每实体尺寸/
网格面积不足）。

## 4. 桥表对照（中间披露档）

| 桥表项 | 预期 | 中间档（实测） | 结论 |
| :--- | :--- | :--- | :--- |
| 实体语义分配 | 同集 Obj +0..+0.06 | 0.000（交付臂） | 无增益（实体清单上线，匹配未变） |
| 实体合并/分裂 | 覆盖 +0..+8pp；份额 −0..−0.10 | 覆盖 +0.00pp；份额 0.000 | 无增益；split 反事实亦负 |
| 继承门槛 | Pair ≥0.12；邻接 ≤0.08 降 ≥50%；OCD ≤55 | 未达（保持 P12 终值） | 护栏回退保持不恶化 |
| 提前停止规则 | 同集 Obj <0.42 且覆盖 <60% 且份额 >0.65 → 停止空转 | 全满足未达 | 已触发：保留诚实结果与归因 |

## 5. 一致性

- §6 文件：`src/p2s/measurement/semantic_assign.py`、`src/p2s/scene/entity_merge.py`、
  `tools/phase13/entity_eval.py` 存在且为入口；单测
  `tests/unit/scene/test_phase13_entity.py` 7 passed。
- 算法词一致：实体合并 = containment/拓扑/依赖聚合；分裂 = 证据门控（水平
  长边 + 多分量证据 + 非 untrusted + 类别）；覆盖 = 固定分母 + 每 GT 元素封顶 +
  实体组记账双列；未声称修复 authored 网格。
- 计划偏差：计划经设计侧修订（18:09:58）后判定列为全量列、OCD 双条件；
  本任务按修订后计划执行；几何 split 未物化已如实记录（CP1 判读 F1⑥ 未达）；
  覆盖在 P1 臂（+RSI 部件）重测并双值披露（47.83% vs 冻结 47.58%）。
