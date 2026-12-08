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

| 程序 | bbox diff (mm) | mean IoU | 结果 |
| :--- | ---: | ---: | :--- |
| hh_folding_laundry_hamper-ed38261b22--00005 | 0.00035 | 1.00000 | PASS |
| opt_articulated_stand_magnifier-f4a66aac87--00002 | 0.00050 | 1.00000 | PASS |
| ind_adjustable_wrench-223d2c9d47--00001 | 0.00040 | 0.99999 | PASS |
| lighting_articulated_portable_lantern-771667c390--00001 | 0.00035 | 0.99999 | PASS |
| fur_folding_table-0366e4df06--00007 | 0.00050 | 1.00000 | PASS |
| bath_heated_eyelash_comb-51d03edfca--00003 | 0.00031 | 1.00000 | PASS |
| aud_home_audiovisual_receiver-9cbc5d49ae--00001 | 0.00013 | 1.00000 | PASS |
| ce_indoor_intercom_station-39fbef6daf--00004 | 0.00050 | 1.00000 | PASS |
| kit_baby_bottle_warmer-bb1dc30c54--00002 | 0.00011 | 1.00000 | PASS |
| oe_adhesive_transfer_applicator-34161dfae0--00001 | 0.00035 | 1.00000 | PASS |
| tpm_packing_tape_gun-530de30d9e--00004 | 0.00040 | 0.99999 | PASS |
| safety_compact_security_safe-05e3dffd1c--00001 | 0.00008 | 1.00000 | PASS |
| garden_folding_pruning_saw-03ab72620e--00006 | 0.00050 | 1.00000 | PASS |
| med_manual_injection_syringe-ba31d38111--00001 | 0.00005 | 0.99999 | PASS |
| opt_adjustable_continuous_photo_light-7f6236830e--00001 | 0.00006 | 1.00000 | PASS |
| bath_adjustable_grooming_mirror-4fa48b8a51--00004 | 0.00044 | 0.99999 | PASS |
| bath_floss_dispenser-1f809f8aab--00006 | 0.00050 | 1.00000 | PASS |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00005 | 0.00012 | 1.00000 | PASS |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00001 | 0.03262 | 1.00000 | PASS |
| fur_pivot_mounted_sand_art-8aaa2272cb--00003 | 0.00010 | 1.00000 | PASS |
| hh_drying_support_clip-862d90469e--00001 | 0.00047 | 1.00000 | PASS |
| fur_pedestal_stool-33352e7f20--00005 | 0.00050 | 1.00000 | PASS |
| bath_articulated_back_scrubber-569842aeea--00005 | 0.00046 | 1.00000 | PASS |
| hh_ceiling_fan-3182f38ad0--00003 | 0.00044 | 0.99998 | PASS |
| ce_convertible_laptop-cec49fe665--00006 | 0.00000 | 1.00000 | PASS |
| hh_room_humidifier-e3830e45d6--00003 | 0.00040 | 0.99999 | PASS |
| ce_indoor_intercom_station-39fbef6daf--00014 | 0.00050 | 1.00000 | PASS |
| fur_expanding_compartment_organizer-da127130fe--00007 | 0.00050 | 1.00000 | PASS |
| ce_tv_set_top_box_rigid_controls-00da53b610--00003 | 0.00015 | 1.00000 | PASS |
| aud_stationary_powered_speaker_rigid_controls-5127652201--00004 | 0.00015 | 1.00000 | PASS |

30/30 通过；最差 bbox 0.0326 mm，最低 IoU 0.99998。

## 检查范围

本检查只比较同一光栅化流程中的张量端网格与物化 OBJ；不覆盖坐标系/轴转换、Blender 重新导入朝向。后者见 `scoring_checks.md` 的上限测试。

## 渲染方向的约定与回归检查（2026-12-08）

- 两条渲染路径（基准集 glTF、开发集 npz）最终都要求：**GT 掩码与 GT 深度的有效区域
  逐像素一致**。`tools/phase2_check_orientation.py` 对 30 个基准物体和 20 个开发程序
  的每个视角比较两者质心，容差 8 px；当前 **260/260 视角通过，0 个不一致**。
- 中间实现：`render_entry._save_mask` 写出的 PNG 方向与 RGB 相反；基准路径在
  `render_benchmark` 末尾调用 `_restore_mask_orientation` 翻回，开发路径不翻掩码、
  只翻深度。两条路径的净结果一致（基准集 GT 掩码与 RGB 叠加图肉眼对齐；B4 的
  SAM3（RGB 输入）对 GT 掩码中位 IoU 0.953 也证明这一点）。
- 注意：不能用「RGB 背景色 vs 掩码内颜色」判断基准掩码方向——中性材质渲染出的颜色
  与背景灰几乎相同（floss dispenser 实测掩码内中位色 153,156,156 vs 背景 149,149,149），
  所以回归检查以深度有效区为准。
- 单元测试：`tests/unit/p2/test_orientation.py`（`_restore_mask_orientation` 的翻转）。
