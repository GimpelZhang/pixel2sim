# Phase 3 检索库质量评估（P2）

- 索引：`/mnt/E/pixel2sim/retrieval`（1324 个资产，编码器 `vit_base_patch16_dinov3`）
- 查询：10 条类目名 + 10 条图像（seed 0）
- 判定：同类目命中 **16/20**（门槛 15/20）→ **通过**
- 「同类目」按 `category` 字段精确匹配；视觉相近的抽查列留给设计会话复核。

## 文本查询

| 查询 | 期望类目 | 命中 | Top-3 |
| :--- | :--- | :--- | :--- |
| Mechanically adjustable loudspeaker | `aud_adjustable_loudspeaker` | ✓ | aud_adjustable_loudspeaker-ddf8e3b3c2--00001 (1.000), aud_adjustable_loudspeaker-ddf8e3b3c2--00002 (1.000), aud_adjustable_loudspeaker-ddf8e3b3c2--00005 (1.000) |
| Toiletry paste tube with mechanical closure | `bath_toiletry_paste_tube` | ✓ | bath_toiletry_paste_tube-ec1e53fe6c--00001 (1.000), bath_toiletry_paste_tube-ec1e53fe6c--00002 (1.000), bath_toiletry_paste_tube-ec1e53fe6c--00006 (1.000) |
| Hard-floor washer | `hh_hard_floor_washer` | ✓ | hh_hard_floor_washer-453b2c97af--00001 (1.000), hh_hard_floor_washer-453b2c97af--00002 (1.000), hh_hard_floor_washer-453b2c97af--00003 (1.000) |
| Adjustable computer-body cradle | `ce_computer_tower_cradle` | ✓ | ce_computer_tower_cradle-b56fa35a61--00002 (1.000), ce_computer_tower_cradle-b56fa35a61--00003 (1.000), ce_computer_tower_cradle-b56fa35a61--00013 (1.000) |
| Screw-top cosmetic jar | `bath_screw_top_cosmetic_jar` | ✓ | bath_screw_top_cosmetic_jar-959e59c119--00001 (1.000), bath_screw_top_cosmetic_jar-959e59c119--00002 (1.000), bath_screw_top_cosmetic_jar-959e59c119--00004 (1.000) |
| Food processor | `kit_food_processor` | ✓ | kit_food_processor-f3703c2a7e--00004 (1.000), kit_food_processor-f3703c2a7e--00006 (1.000), kit_food_processor-f3703c2a7e--00011 (1.000) |
| Articulated portable lantern | `lighting_articulated_portable_lantern` | ✓ | lighting_articulated_portable_lantern-771667c390--00001 (1.000), lighting_articulated_portable_lantern-771667c390--00002 (1.000), lighting_articulated_portable_lantern-771667c390--00003 (1.000) |
| Screw-cap packaged beverage bottle | `kit_screw_cap_packaged_beverage_bottle` | ✓ | kit_screw_cap_packaged_beverage_bottle-bd02f55468--00002 (1.000), kit_screw_cap_packaged_beverage_bottle-bd02f55468--00003 (1.000), kit_screw_cap_packaged_beverage_bottle-bd02f55468--00004 (1.000) |
| Mechanically adjustable or opening safety razor | `bath_mechanical_safety_razor` | ✓ | bath_mechanical_safety_razor-9abaf93863--00003 (1.000), bath_mechanical_safety_razor-9abaf93863--00004 (1.000), bath_mechanical_safety_razor-9abaf93863--00005 (1.000) |
| Mechanically lidded ashtray | `hh_mechanically_lidded_ashtray` | ✓ | hh_mechanically_lidded_ashtray-0c562200ad--00001 (1.000), hh_mechanically_lidded_ashtray-0c562200ad--00003 (1.000), hh_mechanically_lidded_ashtray-0c562200ad--00006 (1.000) |

## 图像查询

| 查询物体 | 期望类目 | 命中 | Top-3（供人工抽查视觉相近） |
| :--- | :--- | :--- | :--- |
| aud_communication_headset-01eb18513a--00001 | `aud_communication_headset` | ✓ | aud_communication_headset-01eb18513a--00006 (0.978), aud_articulated_headphones-8566925043--00022 (0.959), bath_folding_eye_massager-3df860f5a9--00003 (0.913) |
| kit_hinged_lid_cookpot-db32b25b76--00002 | `kit_hinged_lid_cookpot` | ✗ | kit_potato_ricer-92adb1584f--00001 (0.948), kit_potato_ricer-92adb1584f--00006 (0.946), kit_potato_ricer-92adb1584f--00005 (0.938) |
| kit_filled_sandwich_maker-a7226f9982--00012 | `kit_filled_sandwich_maker` | ✓ | kit_filled_sandwich_maker-a7226f9982--00013 (0.962), kit_filled_sandwich_maker-a7226f9982--00010 (0.960), hh_robot_vacuum_cleaner-b21557228e--00004 (0.940) |
| oe_rotary_paper_trimmer-24adb84d9d--00001 | `oe_rotary_paper_trimmer` | ✗ | oe_guillotine_paper_cutter-8e8151dfa0--00001 (0.967), oe_sliding_blade_paper_trimmer-f338a78cff--00001 (0.962), bath_toiletry_tube_squeezer-d74285d38d--00004 (0.947) |
| aud_instrument_amplifier_head-77058aa372--00001 | `aud_instrument_amplifier_head` | ✗ | aud_home_audiovisual_receiver-9cbc5d49ae--00004 (0.968), aud_home_audiovisual_receiver-9cbc5d49ae--00003 (0.962), aud_home_audiovisual_receiver-9cbc5d49ae--00001 (0.961) |
| aud_record_turntable-437490fe35--00009 | `aud_record_turntable` | ✓ | aud_record_turntable-437490fe35--00012 (0.975), aud_record_turntable-437490fe35--00013 (0.968), aud_dj_controller-bf123f2023--00001 (0.939) |
| hh_lidded_laundry_hamper-66db08526f--00002 | `hh_lidded_laundry_hamper` | ✓ | hh_lidded_laundry_hamper-66db08526f--00004 (0.952), bath_folded_towel_dispenser-eacb25b864--00002 (0.939), hh_portable_air_conditioner-96e0243041--00003 (0.929) |
| oe_staple_remover-ee3a1d3d7e--00003 | `oe_staple_remover` | ✗ | bath_eyelash_curler-5731a28b17--00007 (0.947), oe_staple_remover-ee3a1d3d7e--00005 (0.943), oe_document_hole_punch-ac32aa1d1b--00002 (0.940) |
| kit_electric_skillet_hot_pot_cooker-f3ebfea935--00003 | `kit_electric_skillet_hot_pot_cooker` | ✓ | kit_electric_skillet_hot_pot_cooker-f3ebfea935--00001 (0.980), kit_filled_sandwich_maker-a7226f9982--00010 (0.920), hh_domestic_ultrasonic_cleaner-3745afec87--00002 (0.913) |
| fur_expanding_compartment_organizer-da127130fe--00002 | `fur_expanding_compartment_organizer` | ✓ | fur_expanding_compartment_organizer-da127130fe--00004 (0.963), fur_expanding_compartment_organizer-da127130fe--00007 (0.943), fur_expanding_compartment_organizer-da127130fe--00005 (0.923) |

## 少样本注入

- 邻居数：3
- DSL 示例：`/mnt/E/pixel2sim/benchmark_p2/aud_adjustable_loudspeaker-ddf8e3b3c2--00001/program.py`
- 错误：无

> 图像查询的 Top-3 需人工抽查「是否目视相近」；类目匹配只是自动代理指标。
