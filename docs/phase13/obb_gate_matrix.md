# Phase 13 P0 · OBB 信任门控矩阵（硬，P0 冻结）

冻结日期：2026-12-25。实现：`src/p2s/scene/obb_gate.py`；日志 schema 同步冻结。
背景：Phase 12 真实域迁移 OBB 为负结果（`docs/phase12/real_photos_v8.md §2.1`：
OBB 中心在遮挡/单侧可见的真实桌面对象上大幅偏移，最大 0.775 m；C5 1/5→0/5）。
本阶段从 pre-OBB 状态重新采纳，消除负迁移单独计入归因。

## 1. 分域 × 替换类型 → 决策矩阵

| 域（domain） | 替换类型（replacement） | 判定指标（metric） | 对照状态（control） | 容差（tolerance） | 决策 | 回退对象（fallback） |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| synthetic_9 | obb_box_fit | 多视图共识中心差（m）/ 尺寸一致性 | 已测量证据盒（pre-OBB） | 中心差 ≥0.005 m 且 视图数 ≥2 且 中心离散 ≤0.12 m 且 尺寸一致 | 采纳 | 否 |
| synthetic_9 | obb_box_fit | 上述任一不满足 | pre-OBB 证据盒 | 同 | 拒采纳 | 保留 pre-OBB |
| real_ycb | obb_box_fit | 对象类别先验一致性 + 视图数 ≥2 + 中心差 ≤0.05 m + 尺寸一致 | pre-OBB 状态（measure 迁移前基线） | ≤0.05 m；遮挡/单侧可见（可见视图占比 <0.5）→ 拒绝 | 采纳/拒绝（逐对象日志） | 保留 pre-OBB 状态 |
| real_ycb | obb_box_fit | 遮挡/单侧可见（可见视图占比 <0.5） | pre-OBB | 视图占比 <0.5 | 拒绝（不得采纳） | 保留 pre-OBB |
| real_ycb | measure_box_refit | 已由 prior_calibration 采纳 | pre-OBB | 与 P12 prior 相同 | 采纳 | — |
| real_ycb | structural/program | 非 OBB（结构/程序几何） | — | — | 不适用 | — |

规则：
- **从 pre-OBB 状态重新采纳**：真实域以 measure 迁移前（pre-OBB）状态作为对照基线，
  OBB 仅在通过门控时采纳；被拒绝对象保持 pre-OBB 中心/尺度。
- 候选枚举：`accept`, `reject_center_shift`, `reject_occluded`,
  `reject_low_views`, `reject_size_inconsistent`, `not_applicable`。
- 日志 100% 覆盖采纳候选（每个候选至少一条日志，`log_coverage_fraction == 1.0`）。

## 2. 日志 schema（固定）

`<run>/scene/obb_gate_log.json`：

```json
{
  "schema_version": "phase13_obb_gate_v1",
  "domain": "real_ycb | synthetic_9",
  "objects": [
    {
      "object_id": "...",
      "candidates": [
        {
          "candidate": "accept | reject_center_shift | reject_occluded | reject_low_views | reject_size_inconsistent | not_applicable",
          "replacement": "obb_box_fit | measure_box_refit | structural/program",
          "metric": {"center_shift_m": 0.0, "n_views": 0, "view_fraction": 0.0, "center_dispersion_m": 0.0, "size_consistent": true},
          "control_state": "pre_obb | prior_calibrated",
          "tolerance": {"center_shift_max_m": 0.05, "min_views": 2, "max_dispersion_m": 0.12, "min_view_fraction": 0.5},
          "decision": "accept | reject",
          "fallback": "pre_obb | none",
          "reason": "..."
        }
      ]
    }
  ],
  "summary": {"n_candidates": 0, "n_accepted": 0, "n_rejected": 0, "log_coverage_fraction": 1.0}
}
```

## 3. 正负例单测（硬：已知有害/有益 OBB 各 ≥2）

- 正例（应采纳）：`tests/unit/scene/test_phase13_obb_gate.py`
  1. `synthetic_well_observed_cabinet`：2+ 视图、中心差 0.02 m、尺寸一致 → accept；
  2. `real_well_observed_object`：视图占比 0.8、中心差 0.03 m、尺寸一致 → accept。
- 负例（应拒绝/回退）：
  1. `real_occluded_object`：视图占比 0.3、中心差 0.4 m → reject_occluded → 保留 pre-OBB；
  2. `real_large_center_shift`（模拟 Phase 12 0.775 m 偏移）：中心差 0.775 m → reject_center_shift；
- 另有 `reject_low_views`、`reject_size_inconsistent`、`not_applicable` 用例。
