# C5 P-Pen 证据与豁免清单

由 `p2s.scene.scan.scene_scan` 在 2026-12-14 重新导出后生成；口径：`mj_geomDistance` 在静止状态下对所有 Link 对求最小距离，`penetration_tol_m = 0.002`。自由件（`counter_box` / `counter_cylinder`）参与的所有对一律检查，不作豁免。

## 逐场景汇总

| 场景 | Link 对总数 | 豁免对数 | 实际检查对数 | 穿透对数 | P-Pen | 检查口径 P-Pen | 不豁免 P-Pen | 最大穿透(m) | 最大穿透(含豁免,m) | 报告 passed |
|---|---|---|---|---|---|---|---|---|---|---|
| robocasa_layout02_style01 | 91 | 55 | 36 | 5 | 5.49% | 13.89% | 23.08% | -0.1030 | -0.3550 | False |
| robocasa_layout04_style03 | 21 | 15 | 6 | 1 | 4.76% | 16.67% | 9.52% | -2.0042 | -2.0042 | False |
| robocasa_layout05_style05 | 66 | 55 | 11 | 1 | 1.52% | 9.09% | 18.18% | -1.4031 | -1.4031 | True |
| robocasa_layout07_style07 | 45 | 36 | 9 | 2 | 4.44% | 22.22% | 20.00% | -0.0200 | -0.2380 | False |
| robocasa_layout09_style09 | 10 | 6 | 4 | 2 | 20.00% | 50.00% | 40.00% | -2.5141 | -2.5141 | False |

## 豁免理由分组

- **robocasa_layout02_style01**：`cross_object_fixture_contact_exempt` 47, `intra_object_designed_fit` 8
- **robocasa_layout04_style03**：`cross_object_fixture_contact_exempt` 12, `intra_object_designed_fit` 3
- **robocasa_layout05_style05**：`cross_object_fixture_contact_exempt` 44, `intra_object_designed_fit` 11
- **robocasa_layout07_style07**：`cross_object_fixture_contact_exempt` 32, `intra_object_designed_fit` 4
- **robocasa_layout09_style09**：`cross_object_fixture_contact_exempt` 6

## 豁免对象对清单

### robocasa_layout02_style01

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| built_in_oven | built_in_oven | `intra_object_designed_fit` | 1 | 0 |
| built_in_oven | lower_drawers | `cross_object_fixture_contact_exempt` | 6 | 3 |
| built_in_oven | side_base_cabinet | `cross_object_fixture_contact_exempt` | 6 | 3 |
| built_in_oven | sink_basin | `cross_object_fixture_contact_exempt` | 2 | 0 |
| built_in_oven | sink_faucet | `cross_object_fixture_contact_exempt` | 4 | 2 |
| lower_drawers | lower_drawers | `intra_object_designed_fit` | 3 | 0 |
| lower_drawers | side_base_cabinet | `cross_object_fixture_contact_exempt` | 9 | 3 |
| lower_drawers | sink_basin | `cross_object_fixture_contact_exempt` | 3 | 0 |
| lower_drawers | sink_faucet | `cross_object_fixture_contact_exempt` | 6 | 3 |
| side_base_cabinet | side_base_cabinet | `intra_object_designed_fit` | 3 | 0 |
| side_base_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 3 | 0 |
| side_base_cabinet | sink_faucet | `cross_object_fixture_contact_exempt` | 6 | 2 |
| sink_basin | sink_faucet | `cross_object_fixture_contact_exempt` | 2 | 0 |
| sink_faucet | sink_faucet | `intra_object_designed_fit` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| built_in_oven__body | lower_drawers__cabinet | -0.208000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | lower_drawers__drawer0 | -0.355000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | lower_drawers__drawer1 | -0.190000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | lower_drawers__cabinet |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | lower_drawers__drawer0 |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | lower_drawers__drawer1 |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | side_base_cabinet__cabinet | -0.243000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | side_base_cabinet__door_left | -0.089000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | side_base_cabinet__door_right | -0.174000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | side_base_cabinet__cabinet |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | side_base_cabinet__door_left |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | side_base_cabinet__door_right | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_faucet__fixed_faucet | -0.180000 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | sink_faucet__spout | -0.197295 | 是 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__door | sink_faucet__spout | 0.002000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | side_base_cabinet__cabinet | -0.053500 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | side_base_cabinet__door_left | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | side_base_cabinet__door_right | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | side_base_cabinet__cabinet | -0.032000 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | side_base_cabinet__door_left | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | side_base_cabinet__door_right | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | side_base_cabinet__cabinet | -0.032000 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | side_base_cabinet__door_left | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | side_base_cabinet__door_right | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_faucet__fixed_faucet | -0.185500 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__cabinet | sink_faucet__spout | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_faucet__fixed_faucet | -0.164000 | 是 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer0 | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawers__drawer1 | sink_faucet__spout | -0.139000 | 是 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__cabinet | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__door_left | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__door_right | sink_basin__body |  | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__cabinet | sink_faucet__fixed_faucet | -0.150500 | 是 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__cabinet | sink_faucet__spout | 0.007000 | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__door_left | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__door_left | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__door_right | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| side_base_cabinet__door_right | sink_faucet__spout | -0.043295 | 是 | `cross_object_fixture_contact_exempt` |
| sink_basin__body | sink_faucet__fixed_faucet |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_basin__body | sink_faucet__spout |  | 否 | `cross_object_fixture_contact_exempt` |
| built_in_oven__body | built_in_oven__door | 0.002000 | 否 | `intra_object_designed_fit` |
| lower_drawers__cabinet | lower_drawers__drawer0 | 0.003000 | 否 | `intra_object_designed_fit` |
| lower_drawers__cabinet | lower_drawers__drawer1 | 0.003000 | 否 | `intra_object_designed_fit` |
| lower_drawers__drawer0 | lower_drawers__drawer1 | 0.020000 | 否 | `intra_object_designed_fit` |
| side_base_cabinet__cabinet | side_base_cabinet__door_left | 0.001000 | 否 | `intra_object_designed_fit` |
| side_base_cabinet__cabinet | side_base_cabinet__door_right | 0.001000 | 否 | `intra_object_designed_fit` |
| side_base_cabinet__door_left | side_base_cabinet__door_right | 0.020000 | 否 | `intra_object_designed_fit` |
| sink_faucet__fixed_faucet | sink_faucet__spout |  | 否 | `intra_object_designed_fit` |

</details>

### robocasa_layout04_style03

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| base_cabinets | base_cabinets | `intra_object_designed_fit` | 3 | 0 |
| base_cabinets | countertop | `cross_object_fixture_contact_exempt` | 3 | 0 |
| base_cabinets | dishwasher | `cross_object_fixture_contact_exempt` | 3 | 0 |
| base_cabinets | stovetop | `cross_object_fixture_contact_exempt` | 3 | 1 |
| countertop | dishwasher | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | stovetop | `cross_object_fixture_contact_exempt` | 1 | 0 |
| dishwasher | stovetop | `cross_object_fixture_contact_exempt` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| base_cabinets__body | countertop__countertop | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__door_L | countertop__countertop | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__door_R | countertop__countertop | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__body | dishwasher__body |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__door_L | dishwasher__body |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__door_R | dishwasher__body |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__body | stovetop__stovetop | -0.018000 | 是 | `cross_object_fixture_contact_exempt` |
| base_cabinets__door_L | stovetop__stovetop |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__door_R | stovetop__stovetop |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | dishwasher__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | stovetop__stovetop | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| dishwasher__body | stovetop__stovetop |  | 否 | `cross_object_fixture_contact_exempt` |
| base_cabinets__body | base_cabinets__door_L | -0.000000 | 否 | `intra_object_designed_fit` |
| base_cabinets__body | base_cabinets__door_R | -0.000000 | 否 | `intra_object_designed_fit` |
| base_cabinets__door_L | base_cabinets__door_R | 0.004000 | 否 | `intra_object_designed_fit` |

</details>

### robocasa_layout05_style05

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| countertop | left_base_cabinet | `cross_object_fixture_contact_exempt` | 2 | 1 |
| countertop | lower_drawer | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | right_base_cabinet | `cross_object_fixture_contact_exempt` | 5 | 1 |
| countertop | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 1 |
| countertop | upper_drawer | `cross_object_fixture_contact_exempt` | 1 | 1 |
| left_base_cabinet | left_base_cabinet | `intra_object_designed_fit` | 1 | 0 |
| left_base_cabinet | lower_drawer | `cross_object_fixture_contact_exempt` | 2 | 0 |
| left_base_cabinet | right_base_cabinet | `cross_object_fixture_contact_exempt` | 10 | 2 |
| left_base_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 2 | 1 |
| left_base_cabinet | upper_drawer | `cross_object_fixture_contact_exempt` | 2 | 1 |
| lower_drawer | right_base_cabinet | `cross_object_fixture_contact_exempt` | 5 | 0 |
| lower_drawer | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| lower_drawer | upper_drawer | `cross_object_fixture_contact_exempt` | 1 | 0 |
| right_base_cabinet | right_base_cabinet | `intra_object_designed_fit` | 10 | 0 |
| right_base_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 5 | 1 |
| right_base_cabinet | upper_drawer | `cross_object_fixture_contact_exempt` | 5 | 1 |
| sink_basin | upper_drawer | `cross_object_fixture_contact_exempt` | 1 | 1 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| countertop__countertop | left_base_cabinet__body | -0.208591 | 是 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | left_base_cabinet__door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | lower_drawer__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_base_cabinet__cabinet | -0.226810 | 是 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_base_cabinet__counter |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_base_cabinet__drawer_bot |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_base_cabinet__drawer_mid |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_base_cabinet__drawer_top |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | sink_basin__basin | -0.120343 | 是 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | upper_drawer__drawer | -0.142085 | 是 | `cross_object_fixture_contact_exempt` |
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
| left_base_cabinet__body | upper_drawer__drawer | -0.018000 | 是 | `cross_object_fixture_contact_exempt` |
| left_base_cabinet__door | upper_drawer__drawer | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__cabinet |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__counter |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__drawer_bot |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__drawer_mid |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | right_base_cabinet__drawer_top |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| lower_drawer__body | upper_drawer__drawer |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__cabinet | sink_basin__basin | -0.003000 | 是 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__counter | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_bot | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_mid | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_top | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__cabinet | upper_drawer__drawer | -0.208000 | 是 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__counter | upper_drawer__drawer |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_bot | upper_drawer__drawer |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_mid | upper_drawer__drawer |  | 否 | `cross_object_fixture_contact_exempt` |
| right_base_cabinet__drawer_top | upper_drawer__drawer |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_basin__basin | upper_drawer__drawer | -0.003000 | 是 | `cross_object_fixture_contact_exempt` |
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
| adjacent_cabinet_door | adjacent_cabinet_door | `intra_object_designed_fit` | 1 | 1 |
| adjacent_cabinet_door | adjacent_lower_cabinet | `cross_object_fixture_contact_exempt` | 6 | 1 |
| adjacent_cabinet_door | countertop | `cross_object_fixture_contact_exempt` | 2 | 0 |
| adjacent_cabinet_door | right_sink_door | `cross_object_fixture_contact_exempt` | 2 | 0 |
| adjacent_cabinet_door | sink_basin | `cross_object_fixture_contact_exempt` | 2 | 1 |
| adjacent_cabinet_door | sink_faucet | `cross_object_fixture_contact_exempt` | 2 | 0 |
| adjacent_lower_cabinet | adjacent_lower_cabinet | `intra_object_designed_fit` | 3 | 0 |
| adjacent_lower_cabinet | countertop | `cross_object_fixture_contact_exempt` | 3 | 1 |
| adjacent_lower_cabinet | right_sink_door | `cross_object_fixture_contact_exempt` | 3 | 1 |
| adjacent_lower_cabinet | sink_basin | `cross_object_fixture_contact_exempt` | 3 | 1 |
| adjacent_lower_cabinet | sink_faucet | `cross_object_fixture_contact_exempt` | 3 | 0 |
| countertop | right_sink_door | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 0 |
| countertop | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| right_sink_door | sink_basin | `cross_object_fixture_contact_exempt` | 1 | 1 |
| right_sink_door | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| sink_basin | sink_faucet | `cross_object_fixture_contact_exempt` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| adjacent_cabinet_door__door | adjacent_lower_cabinet__body | -0.112500 | 是 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | adjacent_lower_cabinet__left_door |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | adjacent_lower_cabinet__right_door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | adjacent_lower_cabinet__body | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | adjacent_lower_cabinet__left_door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | adjacent_lower_cabinet__right_door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | countertop__countertop |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | countertop__countertop | 0.000000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | right_sink_door__door |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | right_sink_door__door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | sink_basin__basin |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | sink_basin__basin | -0.030000 | 是 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__frame | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | countertop__countertop | -0.238000 | 是 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__left_door | countertop__countertop | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__right_door | countertop__countertop | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | right_sink_door__door | -0.018000 | 是 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__left_door | right_sink_door__door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__right_door | right_sink_door__door | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | sink_basin__basin | -0.202000 | 是 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__left_door | sink_basin__basin | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__right_door | sink_basin__basin | 0.020000 | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__body | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__left_door | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_lower_cabinet__right_door | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | right_sink_door__door | -0.000000 | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | sink_basin__basin | 0.000000 | 否 | `cross_object_fixture_contact_exempt` |
| countertop__countertop | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| right_sink_door__door | sink_basin__basin | -0.020000 | 是 | `cross_object_fixture_contact_exempt` |
| right_sink_door__door | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| sink_basin__basin | sink_faucet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| adjacent_cabinet_door__door | adjacent_cabinet_door__frame | -0.025000 | 是 | `intra_object_designed_fit` |
| adjacent_lower_cabinet__body | adjacent_lower_cabinet__left_door | 0.000000 | 否 | `intra_object_designed_fit` |
| adjacent_lower_cabinet__body | adjacent_lower_cabinet__right_door | 0.000000 | 否 | `intra_object_designed_fit` |
| adjacent_lower_cabinet__left_door | adjacent_lower_cabinet__right_door | 0.004000 | 否 | `intra_object_designed_fit` |

</details>

### robocasa_layout09_style09

| 对象 A | 对象 B | 豁免原因 | Link 对数 | 其中穿透对数 |
|---|---|---|---|---|
| cooktop | drawer_unit | `cross_object_fixture_contact_exempt` | 1 | 0 |
| cooktop | navy_island_base | `cross_object_fixture_contact_exempt` | 1 | 1 |
| cooktop | red_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |
| drawer_unit | navy_island_base | `cross_object_fixture_contact_exempt` | 1 | 0 |
| drawer_unit | red_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 1 |
| navy_island_base | red_base_cabinet | `cross_object_fixture_contact_exempt` | 1 | 0 |

<details><summary>逐 Link 对明细</summary>

| body A | body B | distance(m) | 穿透 | 原因 |
|---|---|---|---|---|
| cooktop__cooktop | drawer_unit__body |  | 否 | `cross_object_fixture_contact_exempt` |
| cooktop__cooktop | navy_island_base__base | -0.087000 | 是 | `cross_object_fixture_contact_exempt` |
| cooktop__cooktop | red_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |
| drawer_unit__body | navy_island_base__base |  | 否 | `cross_object_fixture_contact_exempt` |
| drawer_unit__body | red_base_cabinet__body | -2.163925 | 是 | `cross_object_fixture_contact_exempt` |
| navy_island_base__base | red_base_cabinet__body |  | 否 | `cross_object_fixture_contact_exempt` |

</details>

