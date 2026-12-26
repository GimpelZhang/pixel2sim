# Phase 15 P1 · 实例指纹分配（F1 交换型桶）

- 运行根：`/mnt/e/pixel2sim/runs_p15/p1/`（臂：`arms/p1_fingerprint`；臂评估
  `arm_eval_p1_fingerprint.json`）；基线 = Phase 14 交付臂 `combination`
  （`runs_p14/p1/arms/combination`）。
- 代码：`src/p2s/measurement/instance_fingerprint.py`（观测统计指纹 + 运行期实例
  消歧 + 物料化子实例）；评估入口 `tools/phase15/assignment_eval.py`；清洁第五查
  `tools/phase15/clean_render_audit.py`（包装 phase9 四查 + 指纹边界断言）。
- 零模型调用、确定性、GT-free 运行期（GT 只在评估侧）；指纹特征**只进分配决策与
  实例消歧评分**，写入诊断报告 `scene/instance_fingerprint_report.json`（非渲染
  资产），绝不进入 scene.xml / 纹理资产 / 材质参数（第五查断言 9/9 全真）。

## 1. 实现（对应计划 P1 步骤 ①–③）

1. **指纹特征提取（观测统计）**：对每个非 free 交付对象，逐视图从运行期 RGB +
   该对象 `evidence/mask` 提取归一化 4×4×4 RGB 颜色直方图、亮度/梯度纹理统计与
   掩码像素数，并用该视图 `evidence/depth` 反投影得到稳健观测中心（5–95 分位盒
   中心）；全部为纯 numpy/确定性，无模型调用。
2. **运行期实例消歧（重建实例唯一化）**：按颜色直方图交集 ≥0.80 对同一对象的
   多视图观测做并查集聚类（观测外观一致 = 同一实例）；仅当次级外观簇满足
   **多视图共识 ≥3 视图**（`MIN_SECONDARY_VIEWS=3`，沿用 Phase 10 自由探针
   "多视图共识 ≥3" 先例）、像素数 ≥400、簇内视中心离散 ≤0.35 m、与主簇空间
   间隔 ≥0.40 m 且外观可分时，才在运行期物料化一个额外子实例
   `<parent>_inst<k>`（复制父对象几何/元数据 + 将 facts/fit 平移至观测子簇中心、
   写入 plan.json、重跑 `integrate` 重建 scene.xml）。未满足者不回退预测、不强移。
3. **第五查（指纹边界）**：`tools/phase15/clean_render_audit.py` 在 Phase 9 四查
   之上新增指纹边界扫描（scene.xml / 纹理资产名与定义 / appearance_params 等
   材质参数中不得出现指纹特征向量或哈希；`instance_fingerprint_report.json`
   为允许的诊断文件）。负例单测覆盖「指纹数据被误写入渲染参数」「scene.xml/
   纹理资产带指纹 token」与干净诊断报告不误报。
4. **逐对象消歧日志可追溯**：每个对象记录视图数、簇数、稳定簇数、是否消歧、
   主簇中心、已物料化子实例（views、separation、fingerprint_similarity、delta、
   子对象 id）；评估侧物化记录与迁移矩阵衔接（`runs_p15/p3/gt_unmatched_migration.json`）。

## 2. 臂结果（冻结仪器；同集 57/58 + 全量 90/134 双列）

| 臂 | 全量 Obj | 同集 Obj | 全量 Pair | OCD (cm) | 邻接 (m) | 份额 | 覆盖 | 五项护栏 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| P14 基线（`combination`） | 0.3333（30/90） | 0.5263 | 0.0576 | 79.9455 | 1.2898 | 0.8263 | 47.8253% | — |
| **P1 `p1_fingerprint`（共识≥3）** | **0.3444（31/90）** | 0.5263 | 0.0576 | **79.2925** | 1.2898 | **0.8193** | **47.9124%** | **通过（采纳）** |

- **物料化**：9 场景共检出 1 个满足多视图共识的次级实例
  （`robocasa_layout04_style03 / oven_microwave_stack_inst1`，来源视图
  `orbit01/orbit02/top00` 3 视图，与主簇间隔 3.26 m，颜色直方图交集 0.237）。
- **迁移矩阵**（`runs_p15/p3/gt_unmatched_migration.json`）：`wrong_assignment_consumed
  -> matched_passed` **+1**（`robocasa_layout04_style03::oven`），其余 89 GT 状态
  不变；wrong_assignment **56→55**（交换型 30→29、中心型 26→26）。
- **失败/回退披露**：放宽到「次级簇 ≥2 视图」的未采纳变体在 9 场景物料化 4 个
  子实例（t04/t05/t09/t10），全量 Obj 同为 0.3444 但 OCD 79.9455→80.4701 劣化
  → 护栏拒绝，故采用更严格的 ≥3 视图共识阈值（预注册于模块常量与报告
  `thresholds.min_secondary_views=3`）。该变体如实记为「已实现未采纳」。

## 3. F1 交换型桶两态（不改门槛）

| 判据 | 阈值 | P14 基线 | Phase 15 P1 交付臂 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| 交换型桶 | 硬 ≤10（56→≤20） | 30 | **29** | 未达 |
| 全量 Obj@25% | 硬 ≥0.42（软 0.50） | 0.3333 | **0.3444** | 未达（+1 对象） |
| 固定分母覆盖 | 硬 ≥60% | 47.8253% | **47.9124%** | 未达 |
| Pair / 邻接 | 硬 ≥0.12 / ≤0.08 m | 0.0576 / 1.2898 | 0.0576 / 1.2898 | 未达（持平） |
| 防回退 OCD / DINOv3 | ≤79.95 / ≥0.6585 | 79.9455 / 0.6585 | **79.2925** / 0.6585 | **过** |
| 交付臂组合护栏（五项不劣） | 硬 | — | **通过**（仅采纳 `instance_fingerprint`） | **过** |
| 指纹第五查 | 硬 9/9 | — | **9/9 过**（四断言 + fifth=true） | **过** |

**P1 两态判定：机制本身通过五项护栏并采纳（Obj +1、OCD −0.65 cm、覆盖 +0.09pp），
但交换型桶 29 仍远超 ≤10，全量 Obj 0.3444 远低于 0.42 → F1 硬未达如实。**
与 P0 桥表预警一致（指纹可分辨 24 桶，实际可被多视图共识物料化的仅 1 个，转换率远低）。

## 4. 一致性

- §6 文件：`src/p2s/measurement/instance_fingerprint.py` 存在且为入口；
  `tools/phase15/assignment_eval.py` 为评估入口；单测
  `tests/unit/measurement/test_phase15_instance_fingerprint.py`（4 passed）。
- GT-free 运行期：机制只读运行期 RGB/DEPTH/证据掩码/估计相机；未把 GT 喂给运行期；
  GT 仅用于评估侧臂评估与迁移矩阵。
- 指纹边界：指纹特征只写入 `scene/instance_fingerprint_report.json`；第五查断言
  9/9 场景 `fingerprint_features_absent_from_scene_xml/texture_assets/material_params/
  no_fingerprint_hashes_in_render/fifth_check_passed` 全真；单测含误写入负例。
- 偏差披露：≥2 视图变体因 OCD 劣化未采纳（已实现未采纳）；≥3 视图共识为正式
  采纳阈值。
