# C5 P-Pen 证据与豁免清单（2026-12-14 最终）

由 `tools/phase3_c5_evidence.py` 重新导出（渲染+测量修复后）；口径：`mj_geomDistance` 静止状态、`penetration_tol_m = 0.002`；自由件（counter_box / counter_cylinder）参与的所有对一律检查；收紧判据：P-Pen < 3% 且 checked_pairs > 0 且最大穿透 ≤ 0.05 m。

## 逐场景汇总

| 场景 | 实体 | 自由件在场 | Link 对总数 | 豁免 | 检查 | 穿透 | P-Pen | 不豁免对照 | 最大穿透(检查,m) | 最大穿透(含豁免,m) | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| robocasa_layout02_style01 | 7 | 2/2 | 45 | 28 | 17 | 0 | 0.00% | 6.67% | 0.0000 | -0.1855 | 通过 |
| robocasa_layout04_style03 | 7 | 2/2 | 21 | 10 | 11 | 0 | 0.00% | 4.76% | 0.0000 | -0.1959 | 通过 |
| robocasa_layout05_style05 | 6 | 2/2 | 55 | 36 | 19 | 0 | 0.00% | 7.27% | 0.0000 | -0.1990 | 通过 |
| robocasa_layout07_style07 | 9 | 2/2 | 36 | 21 | 15 | 0 | 0.00% | 2.78% | 0.0000 | -0.1267 | 通过 |
| robocasa_layout09_style09 | 6 | 2/2 | 15 | 6 | 9 | 0 | 0.00% | 0.00% | 0.0000 | 0.0000 | 通过 |

## 渲染可见性（每件自由件 views>200px）

- **robocasa_layout02_style01**：`p3_free_box` 4, `p3_free_cylinder` 4
- **robocasa_layout04_style03**：`p3_free_box` 6, `p3_free_cylinder` 5
- **robocasa_layout05_style05**：`p3_free_box` 6, `p3_free_cylinder` 3
- **robocasa_layout07_style07**：`p3_free_box` 6, `p3_free_cylinder` 4
- **robocasa_layout09_style09**：`p3_free_box` 4, `p3_free_cylinder` 5

## 豁免理由分组

- **robocasa_layout02_style01**：`cross_object_fixture_contact_exempt` 24, `intra_object_designed_fit` 4
- **robocasa_layout04_style03**：`cross_object_fixture_contact_exempt` 10
- **robocasa_layout05_style05**：`cross_object_fixture_contact_exempt` 25, `intra_object_designed_fit` 11
- **robocasa_layout07_style07**：`cross_object_fixture_contact_exempt` 21
- **robocasa_layout09_style09**：`cross_object_fixture_contact_exempt` 6

## 豁免对象对清单

### robocasa_layout02_style01

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| built_in_oven | lower_drawers | `cross_object_fixture_contact_exempt` | 3 | 0 |
| built_in_oven | sink_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| built_in_oven | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| built_in_oven | sink_faucet | `cross_object_fixture_contact_exempt` | 2 | 0 |
| lower_drawers | lower_drawers | `intra_object_designed_fit` | 3 | 0 |
| lower_drawers | sink_base_cabinet | `cross_object_fixture_contact_exempt` | 3 | 0 |
| lower_drawers | sink_basin | `cross_object_fixture_contact_exempt` | 3 | 0 |
| lower_drawers | sink_faucet | `cross_object_fixture_contact_exempt` | 6 | 3 |
| sink_base_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| sink_base_cabinet | sink_faucet | `cross_object_fixture_contact_exempt` | 2 | 0 |
| sink_basin | sink_faucet | `cross_object_fixture_contact_exempt` | 2 | 0 |
| sink_faucet | sink_faucet | `intra_object_designed_fit` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| built_in_oven__body | lower_drawers__cabinet |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | lower_drawers__drawer0 |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | lower_drawers__drawer1 |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_faucet__fixed_faucet | -0.185500 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_faucet__spout | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_faucet__fixed_faucet | -0.164000 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_faucet__spout | -0.139000 | 是 | `cross_object_fixture_contact_exempt` |
| sink_base_cabinet__body | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_base_cabinet__body | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_base_cabinet__body | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_basin__body | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_basin__body | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | lower_drawers__drawer0 | 0.003000 | 否 | `intra_object_designed_fit` |
| lower_drawers__cabinet | lower_drawers__drawer1 | 0.003000 | 否 | `intra_object_designed_fit` |
| lower_drawers__drawer0 | lower_drawers__drawer1 | 0.020000 | 否 | `intra_object_designed_fit` |
| sink_faucet__fixed_faucet | sink_faucet__spout |  | 否 | `intra_object_designed_fit` |

</details>

### robocasa_layout04_style03

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| base_cabinets | countertop | `cross_object_fixture_contact_exempt` | 1 | 0 |
| base_cabinets | dishwasher | `cross_object_fixture_contact_exempt` | 1 | 0 |
| base_cabinets | stovetop | `cross_object_fixture_contact_exempt` | 1 | 1 |
| base_cabinets | upper_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | dishwasher | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | stovetop | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | upper_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| dishwasher | stovetop | `cross_object_fixture_contact_exempt` | 1 | 0 |
| dishwasher | upper_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| stovetop | upper_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| base_cabinets__body | countertop__countertop |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__body | dishwasher__body |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__body | stovetop__body | -0.195859 | 是 | `cross_object_fixture_contact_exempt` |
| base_cabinets__body | upper_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | dishwasher__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | stovetop__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | upper_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| dishwasher__body | stovetop__body |  | 否 | `cross_object_fixture_contact_exempt` |
| dishwasher__body | upper_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| stovetop__body | upper_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |

</details>

### robocasa_layout05_style05

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| left_base_cabinet | left_base_cabinet | `intra_object_designed_fit` | 1 | 0 |
| left_base_cabinet | lower_drawer | `cross_object_fixture_contact_exempt` | 2 | 0 |
| left_base_cabinet | right_base_cabinet | `cross_object_fixture_contact_exempt` | 10 | 2 |
| left_base_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 2 | 1 |
| lower_drawer | right_base_cabinet | `cross_object_fixture_contact_exempt` | 5 | 0 |
| lower_drawer | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| right_base_cabinet | right_base_cabinet | `intra_object_designed_fit` | 10 | 0 |
| right_base_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 5 | 1 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| left_base_cabinet__body | lower_drawer__body |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | lower_drawer__body |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | right_base_cabinet__cabinet | -0.125000 | 是 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | right_base_cabinet__counter |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | right_base_cabinet__drawer_bot |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | right_base_cabinet__drawer_mid |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | right_base_cabinet__drawer_top |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | right_base_cabinet__cabinet | -0.199000 | 是 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | right_base_cabinet__counter |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | right_base_cabinet__drawer_bot |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | right_base_cabinet__drawer_mid |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | right_base_cabinet__drawer_top |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | sink_basin__basin | -0.003000 | 是 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__cabinet |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__counter |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__drawer_bot |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__drawer_mid |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__drawer_top |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__cabinet | sink_basin__basin | -0.003000 | 是 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__counter | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_bot | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_mid | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_top | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__body | left_base_cabinet__door | 0.001000 | 否 | `intra_object_designed_fit` |
| right_base_cabinet__cabinet | right_base_cabinet__counter |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__cabinet | right_base_cabinet__drawer_bot |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__cabinet | right_base_cabinet__drawer_mid |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__cabinet | right_base_cabinet__drawer_top |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__counter | right_base_cabinet__drawer_bot |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__counter | right_base_cabinet__drawer_mid |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__counter | right_base_cabinet__drawer_top |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__drawer_bot | right_base_cabinet__drawer_mid |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__drawer_bot | right_base_cabinet__drawer_top |  | 否 | `intra_object_designed_fit` |
| right_base_cabinet__drawer_mid | right_base_cabinet__drawer_top |  | 否 | `intra_object_designed_fit` |

</details>

### robocasa_layout07_style07

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| adjacent_cabinet_door | adjacent_lower_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_cabinet_door | countertop | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_cabinet_door | left_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_cabinet_door | right_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_cabinet_door | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_cabinet_door | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_lower_cabinet | countertop | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_lower_cabinet | left_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_lower_cabinet | right_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_lower_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| adjacent_lower_cabinet | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | left_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | right_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| left_sink_door | right_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| left_sink_door | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| left_sink_door | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 1 |
| right_sink_door | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| right_sink_door | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| sink_basin | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| adjacent_cabinet_door__body | adjacent_lower_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__body | countertop__countertop |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__body | left_sink_door__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__body | right_sink_door__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__body | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__body | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | countertop__countertop |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | left_sink_door__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | right_sink_door__body | 0.016077 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | left_sink_door__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_sink_door__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | sink_basin__basin | 0.000000 | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| left_sink_door__body | right_sink_door__body |  | 否 | `cross_object_fixture_contact_exempt` |
| left_sink_door__body | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| left_sink_door__body | sink_faucet__body | -0.126737 | 是 | `cross_object_fixture_contact_exempt` |
| right_sink_door__body | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_sink_door__body | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_basin__basin | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |

</details>

### robocasa_layout09_style09

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| cooktop | drawer_unit | `cross_object_fixture_contact_exempt` | 1 | 0 |
| cooktop | navy_island_base | `cross_object_fixture_contact_exempt` | 1 | 0 |
| cooktop | red_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| drawer_unit | navy_island_base | `cross_object_fixture_contact_exempt` | 1 | 0 |
| drawer_unit | red_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| navy_island_base | red_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| cooktop__body | drawer_unit__body |  | 否 | `cross_object_fixture_contact_exempt` |
| cooktop__body | navy_island_base__base |  | 否 | `cross_object_fixture_contact_exempt` |
| cooktop__body | red_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| drawer_unit__body | navy_island_base__base |  | 否 | `cross_object_fixture_contact_exempt` |
| drawer_unit__body | red_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| navy_island_base__base | red_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |

</details>

