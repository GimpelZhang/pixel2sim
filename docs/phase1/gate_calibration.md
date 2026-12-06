# T9 门禁阈值校准（80 个参考资产）

- 参考资产：80，通过 4，失败 76

## 当前阈值

| gate | value |
| :--- | ---: |
| closure_gap_max_m | 0.005 |
| penetration_tol_m | 0.002 |
| settle_drift_m | 0.002 |
| settle_joint_drift_prismatic_m | 0.002 |
| settle_joint_drift_revolute_rad | 0.02 |
| steady_max_speed_m_s | 5.0 |
| steady_steps | 1000.0 |
| steady_timestep_s | 0.002 |

## 失败类别分布

| category | assets |
| :--- | ---: |
| closure_check_failed | 1 |
| closure_gap | 6 |
| collision | 76 |
| rest_overlap | 73 |
| steady_state_failed | 25 |
| travel_leaves_parent | 3 |

静止穿透最大值：0.124914 m；闭合间隙最大值：0.020000 m。

## 失败明细（前 40 条）

| asset | categories |
| :--- | :--- |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00001 | collision, rest_overlap, steady_state_failed |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00002 | collision, rest_overlap, steady_state_failed |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00005 | collision, rest_overlap, steady_state_failed |
| aud_cd_player-eafbb3d319--00004 | collision, rest_overlap |
| aud_digital_piano-7e7ac65845--00001 | collision, rest_overlap, steady_state_failed |
| aud_digital_piano-7e7ac65845--00003 | closure_gap, collision, rest_overlap |
| aud_electronic_keyboard-18c307b1cc--00001 | collision, rest_overlap |
| aud_electronic_keyboard-18c307b1cc--00002 | collision, rest_overlap |
| aud_electronic_keyboard-18c307b1cc--00004 | collision, rest_overlap |
| aud_electronic_organ-2d2fc711c2--00001 | collision, rest_overlap |
| aud_home_audiovisual_receiver-9cbc5d49ae--00001 | collision, rest_overlap |
| aud_keyboard_synthesizer-e413b07f26--00001 | collision, rest_overlap |
| aud_melodica-1b392b0ca5--00001 | collision, rest_overlap |
| aud_saxophone-ed96e5aaf8--00001 | collision, rest_overlap, steady_state_failed |
| aud_stationary_powered_speaker_rigid_controls-5127652201--00004 | collision, rest_overlap |
| bath_adjustable_grooming_mirror-4fa48b8a51--00004 | collision, rest_overlap |
| bath_articulated_back_scrubber-569842aeea--00005 | collision, rest_overlap |
| bath_floss_dispenser-1f809f8aab--00006 | collision, rest_overlap |
| bath_hand_dryer-f954a64b44--00002 | collision, rest_overlap |
| bath_heated_eyelash_comb-51d03edfca--00003 | collision |
| bath_mechanical_safety_razor-9abaf93863--00004 | collision, rest_overlap |
| bath_movable_shower_caddy-4127b550a8--00002 | collision, rest_overlap, steady_state_failed |
| carry_sliding_key_organizer-3ad46e7f3f--00001 | collision, rest_overlap |
| ce_computer_keyboard-38fb21e004--00005 | collision, rest_overlap |
| ce_computer_keyboard-38fb21e004--00014 | collision, rest_overlap |
| ce_convertible_laptop-cec49fe665--00006 | collision, rest_overlap |
| ce_indoor_intercom_station-39fbef6daf--00004 | collision, rest_overlap |
| ce_indoor_intercom_station-39fbef6daf--00014 | collision, steady_state_failed |
| ce_switched_power_strip-e147270f78--00002 | collision, rest_overlap |
| ce_tv_set_top_box_rigid_controls-00da53b610--00003 | collision |
| fur_bifold_storage_cabinet-bc38310f49--00002 | closure_gap, collision, rest_overlap |
| fur_desktop_sit_stand_converter-63e872f952--00003 | collision, rest_overlap |
| fur_expanding_compartment_organizer-da127130fe--00007 | collision, rest_overlap |
| fur_folding_table-0366e4df06--00007 | collision, rest_overlap, steady_state_failed |
| fur_pivot_mounted_sand_art-8aaa2272cb--00003 | collision, rest_overlap |
| fur_rotating_bookcase-28356ae658--00005 | collision, rest_overlap |
| fur_swivel_drawer_organizer-82a2c987bc--00001 | closure_gap, collision, rest_overlap, travel_leaves_parent |
| fur_swivel_drawer_organizer-82a2c987bc--00014 | collision, rest_overlap |
| garden_folding_pruning_saw-03ab72620e--00006 | collision, rest_overlap |
| garden_leaf_blower-c544a6cd54--00001 | collision, rest_overlap |

## 结论

最大静止穿透为 0.124914 m，远大于 `penetration_tol_m` 的 0.002 m；把容差提高到能放过它（>0.125 m）会同时放过负向样本 n1（10 mm 故意重叠），因此这 76 个失败判定为数据集碰撞体的装配级重叠/近似，而非阈值过严。参考资产只记录通过率，不调整门禁。
闭合/稳态类失败逐条见 `runs/phase1_reference/*/report.json`；非阈值原因的失败不做修改。

