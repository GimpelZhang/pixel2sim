# Phase 12 P2 · OBB 补课（F1 ④）

- 运行根：`/mnt/E/pixel2sim/runs_p12/p2/`（起点 = P1 终值 `runs_p12/p1`）。
- 工具：`tools/phase12/run_obb.py`、`tools/phase12/obb_eval.py`；
  模块：`src/p2s/measurement/obb_fit.py`；接入 `src/p2s/measurement/precision.py`
  （`refit_object_precise` 输出新增 `obb` 字段）；零模型调用、确定性、GT-free。
- 汇总：`runs_p12/p2/obb_summary.json`、`obb_contribution.json`、
  `obb_refine_summary.json`；单测 `tests/unit/measurement/test_phase12_obb.py`
  （4 passed；`obb_eval.py` 复跑记录 `unit_test_passed=true`）。

## 1. 实现（替代 AABB 百分位）

`obb_fit.fit_obb`（docstring 与实现一致，`obb_eval` 自动校验）：
1. **旋转卡壳（rotating calipers）**：2-D 点云在 0–90° 以 0.5° 步长投影，取水平包络
   面积最小的偏航角；
2. **2–98% 鲁棒分位**沿偏航轴与竖直轴求尺寸/中心；
3. **类目先验约束**：方向尺寸经 `fixture_priors.constrain_box`（extent/height 上限
   底部锚定裁剪），返回 OBB（center/size/rotation/yaw）与其世界 AABB 等价；
4. `fit_obb_from_evidence`：复用 `precision.filtered_view_cloud` 逐视角反投影 +
   主导视图簇点云；`precision.refit_object_precise` 输出 `obb` 字段（接入输出）。
   运行器对非自由件、证据簇视图 ≥2 且 OBB 中心与当前 facts 盒差 ≥5 mm 的对象采纳
   OBB 世界 AABB 为 facts 盒并按中心差平移 facts/pose（保留装配朝向）。

## 2. 贡献表（F1 ④ 验收：对 Obj/Pair 的贡献）

| 项 | 数值 |
| :--- | ---: |
| 计算 OBB 的对象数 | 69 |
| 采纳 OBB 的对象数 | 45 |
| Obj@25% 通过新增 / 丢失对象 | 0 / 0 |
| Pair@10cm 通过新增对 | **1**（layout09 `stack_1-stack_2`） |
| Pair@10cm 通过丢失对 | 0 |
| 单元测试 / docstring 一致性 | 通过 / 一致（自动校验） |

逐对象 OBB 决策（yaw、中心差、先验裁剪、采纳标记）见 `obb_contribution.json`。

## 3. P1+P2 管道结果（F1 终值；修正仪器、9 场景等权）

| 指标 | 基线（P11 终值） | P1 | P1+P2（**F1 终值**） | 判据 | 判定 |
| :--- | ---: | ---: | ---: | :--- | :---: |
| Obj@25% | 0.3333（57 匹配） | 0.3333（56） | **0.3333**（56 匹配） | 硬 ≥0.42（软 ≥0.50） | **未达** |
| Pair@10cm | 0.0475 | 0.0475 | **0.0576** | （F3① 判据 ≥0.12） | — |
| OCD | 86.34 cm | 79.83 cm | **80.25 cm** | 硬 ≤55（软 ≤25） | **未达** |
| 测量残差份额（plan 公式） | 0.8396 | 0.8235 | **0.8269** | 硬 ≤0.65 | **未达** |
| OBB 补课（单测+贡献表+docstring） | — | — | **完成** | 硬 | **过** |

- 匹配对象 56/90（P1 相对 P11 丢失 layout06 `stack_2` 的匹配，P2 未改变；迁移矩阵
  已在 `docs/phase12/prior_scale.md` 与 `runs_p12/p0/matched_set_frozen.json` 披露）。
- F1 整体（硬）判定：**未达**（份额、Obj、OCD 三项硬指标均未达；OBB 补课与因果
  消融/纯度/前后对照完成）。如实记负结果：OBB 方向盒对已匹配对象的中心估计无实质
  改善，仅使 1 个邻接对进入 10 cm 容差；测量主桶仍是 GT 合并实体/语义分配/覆盖。

## 4. 一致性

- §6 文件：`src/p2s/measurement/obb_fit.py` 存在且为入口，`precision.py` 输出接入；
  `tools/phase12/obb_eval.py` 为评估入口；`run_obb.py` 为运行入口。
- 算法词一致：docstring=旋转卡壳+鲁棒分位+先验约束，实现一致（自动校验）。
- 计划偏差：无；F1 未达如实；阈值/仪器/比较集合未改。
