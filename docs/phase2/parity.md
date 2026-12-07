# Phase 2 · 张量端与 Blender 物化一致性（B3）

命令：`p2s parity <run_dir>`（256² 轮廓）。判据：包围盒差 ≤ 5 mm，平均 IoU ≥ 0.97。

## 开发集（20 个 Phase 1 正向程序）

| 程序 | bbox diff (mm) | mean IoU | 结果 |
| :--- | ---: | ---: | :--- |
| bottle_cylinder | 0.0000 | 1.0000 | PASS |
| bowl_revolve | 0.0000 | 1.0000 | PASS |
| clasped_lid_box | 0.0000 | 1.0000 | PASS |
| double_door_cabinet | 0.0000 | 1.0000 | PASS |
| drawer_cabinet | 0.0000 | 1.0000 | PASS |
| hinged_lid_box | 0.0000 | 1.0000 | PASS |
| knob_continuous | 0.0000 | 1.0000 | PASS |
| laptop | 0.0000 | 1.0000 | PASS |
| microwave | 0.0000 | 1.0000 | PASS |
| perforated_extrude | 0.0000 | 1.0000 | PASS |
| piston | 0.0000 | 1.0000 | PASS |
| rigid_box | 0.0000 | 1.0000 | PASS |
| rounded_box_case | 0.0000 | 1.0000 | PASS |
| single_door_cabinet | 0.0000 | 1.0000 | PASS |
| sliding_door | 0.0000 | 1.0000 | PASS |
| sliding_lid_box | 0.0000 | 1.0000 | PASS |
| telescopic_slide | 0.0000 | 1.0000 | PASS |
| thin_sheet | 0.1414 | 0.9991 | PASS |
| three_drawer_cabinet | 0.0000 | 1.0000 | PASS |
| toolbox | 0.0000 | 1.0000 | PASS |

20/20 通过；最差 bbox 0.1414 mm（thin_sheet，mesh_file 重排），最低 IoU 0.9991。

## 基准集（30 个程序）

_待 P4 容器内 build/export/parity 完成后追加。_

## 开发集（P3 透视相机，20 个目录）

| 程序 | bbox diff (mm) | mean IoU | 结果 |
| :--- | ---: | ---: | :--- |
| bottle_cylinder | 0.0000 | 1.0000 | PASS |
| bowl_revolve | 0.0000 | 1.0000 | PASS |
| clasped_lid_box | 0.0000 | 1.0000 | PASS |
| double_door_cabinet | 0.0000 | 1.0000 | PASS |
| drawer_cabinet | 0.0000 | 1.0000 | PASS |
| hinged_lid_box | 0.0000 | 1.0000 | PASS |
| knob_continuous | 0.0000 | 1.0000 | PASS |
| laptop | 0.0000 | 1.0000 | PASS |
| microwave | 0.0000 | 1.0000 | PASS |
| perforated_extrude | 0.0000 | 1.0000 | PASS |
| piston | 0.0000 | 1.0000 | PASS |
| rigid_box | 0.0000 | 1.0000 | PASS |
| rounded_box_case | 0.0000 | 1.0000 | PASS |
| single_door_cabinet | 0.0000 | 1.0000 | PASS |
| sliding_door | 0.0000 | 1.0000 | PASS |
| sliding_lid_box | 0.0000 | 1.0000 | PASS |
| telescopic_slide | 0.0000 | 1.0000 | PASS |
| thin_sheet | 0.0000 | 1.0000 | PASS |
| three_drawer_cabinet | 0.0000 | 1.0000 | PASS |
| toolbox | 0.0000 | 1.0000 | PASS |

20/20 通过（bbox 0.0000 mm，IoU 1.0000）。
