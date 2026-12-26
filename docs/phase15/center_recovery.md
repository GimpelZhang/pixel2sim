# Phase 15 P2 · 中心精度回收（F1 中心型桶，仅攻可修层）

- 运行根：`/mnt/E/pixel2sim/runs_p15/p2/`（臂：`arms/p2_center_recovery`、
  `arms/p2_recheck_only`、`arms/p2_support_only`；臂评估
  `arm_eval_p2_*.json`）；基线 = Phase 14 交付臂 `combination`。
- 代码：`src/p2s/scene/placement_refine_v2.py`（有界测量重查 + 支撑接触约束）；
  评估入口 `tools/phase15/assignment_eval.py`。
- 零模型调用、确定性、GT-free；不强行移动难修层对象（防 trust-drop/防取舍优先）。

## 1. 实现（对应计划 P2 步骤 ①–②）

1. **定向测量重查（`measurement_recheck`）**：对每个对象调用 Phase 12 精度重查
   （`refit_object_precise`：多视图不确定性加权盒 + 假设保留）。仅当
   (a) 多视图共识 `n_views >= 3`、(b) 重查得分 `score >= 50`、(c) 中心位移
   `||delta|| <= 0.10 m` 且非零时，才把对象 facts/fit 平移至重查盒（新 bbox +
   平移 + 重建 scene.xml）；超界/低分/少视图一律拒绝（不信任降级）。
2. **邻接/支撑约束（`support_contact`）**：对 plan 声明 support dependency 的对象，
   在运行期竖直基准（`upright_basis_from_cameras`）下计算对象底面与支撑顶面的
   有符号间隙；仅当 `0 < |gap| <= 0.12 m` 时把对象沿竖直轴平移贴合（接触余量
   0.002 m）；超过界限的间隙（含难修层）保持测量值并如实记残留。
3. **独立开关 + 逐对象日志**：两机制可独立开关，逐对象记录 adopted/reason/
   shift_m/n_views/score/gap_m，写入 `scene/placement_refine_v2_report.json`。

## 2. 臂结果（冻结仪器；五项护栏对照 P14 基线）

| 臂 | 全量 Obj | 同集 Obj | 全量 Pair | OCD (cm) | 覆盖 | 五项护栏 | 失败指标 |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | :--- |
| P14 基线 | 0.3333 | 0.5263 | 0.0576 | 79.9455 | 47.8253% | — | — |
| `p2_center_recovery`（双开） | 0.3333 | 0.5263 | 0.0576 | 80.1575 | 47.8253% | **拒绝** | OCD 劣化 |
| `p2_recheck_only` | 0.3333 | 0.5263 | 0.0576 | 80.1351 | 47.8253% | **拒绝** | OCD 劣化 |
| `p2_support_only` | 0.3333 | 0.5263 | 0.0576 | 79.9679 | 47.8253% | **拒绝** | OCD 劣化 |

- 三个变体在全量 Obj、同集 Obj、Pair、覆盖上均持平（无新增通过对象），但全量 OCD
  均劣于基线 79.9455（+0.02～0.21 cm）→ **按五项组合护栏全部回退，记「已实现未采纳」**。
- P0 中心型分层（26 桶）：可修层（<0.5 m）5 桶 + 边界（0.5–0.6 m）1 桶 + 难修层
  （>0.6 m）20 桶；中位误差 1.111 m。有界精修（≤0.10 m / ≤0.12 m）对近阈值层
  未产生足以越过容差的中心改善（重查位移多数 <0.02 m，其余超界被拒），且引入
  微小 OCD 劣化；难修层按纪律保持残留，未强行移动（符合设计侧提醒）。
- 交付臂组合（P1+P2+P3）中 P2 未采纳；最终交付臂仅含 `instance_fingerprint`。

## 3. F1 中心型桶两态（不改门槛）

| 判据 | 阈值 | P14 基线 | Phase 15 结果 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| 中心型桶 | 硬 ≤10（56→≤20） | 26 | **26（未变）** | 未达 |
| 可修子集（<0.5 m） | — | 5 | 5（残留） | 如实记录 |
| 难修层（>0.6 m） | — | 20 | 20（残留，不强移） | 如实记录 |
| 五项组合护栏 | 硬 | — | **拒绝回退**（OCD 劣化） | **未采纳** |

**P2 两态判定：机制实现完成并通过单测，但三项变体均未通过五项护栏（OCD 轻微
劣化）→ 已实现未采纳；中心型桶 26 未消解，F1 硬未达如实。** 与 P0 桥表预警一致：
仅 6/26 中心行误差 ≤0.6 m，有界偏位精修不足以把中心型桶压到 ≤10。

## 4. 一致性

- §6 文件：`src/p2s/scene/placement_refine_v2.py` 存在且为入口；
  `tools/phase15/assignment_eval.py` 为评估入口；单测
  `tests/unit/scene/test_phase15_placement_refine_v2.py`（3 passed）。
- GT-free：重查只用对象 evidence masks/depth/相机；支撑约束只用 plan dependencies
  与运行期 upright basis；未读取 GT。
- 偏差披露：三项 P2 臂均因 OCD 劣化被护栏拒绝（已实现未采纳）；难修层 20 桶保持
  残留，未做凑数式移动；重查位移上限 0.10 m、支撑间隙上限 0.12 m 与得分为固定
  确定性阈值。
