# T9 门禁阈值校准（80 个参考资产）

- 参考资产：80，通过 4，失败 76

## 当前阈值

| gate | value |
| :--- | ---: |
| closure_gap_max_m | 0.005 |
| floor_friction | 0.6 |
| penetration_tol_m | 0.002 |
| settle_drift_m | 0.002 |
| settle_joint_drift_prismatic_m | 0.002 |
| settle_joint_drift_revolute_rad | 0.02 |
| steady_max_speed_m_s | 5.0 |
| steady_steps | 1000.0 |
| steady_timestep_s | 0.002 |

## 静止穿透的关系与深度分布

- rest_overlap 共 477 条：直接父子 **430** 条，同链祖先/后代 **37** 条，合计同链 **467** 条，无关 **10** 条。
- 每资产最大静止穿透（全部对 / 同链对）分布：

| 深度 | 资产数（全部对） | 资产数（同链对） |
| :--- | ---: | ---: |
| ≤2 mm | 7 | 7 |
| ≤5 mm | 10 | 10 |
| ≤10 mm | 21 | 21 |
| ≤20 mm | 20 | 20 |
| ≤50 mm | 20 | 20 |
| >50 mm | 2 | 2 |

## 最严重资产（前 12）

| 资产 | 最大穿透(全部) | 最大穿透(父子) | 失败类别 |
| :--- | ---: | ---: | :--- |
| hh_combination_washer_dryer-400acab73b--00008 | 0.1249 | 0.1249 | collision, rest_overlap |
| spr_lat_pulldown_machine-2d04999290--00009 | 0.0665 | 0.0665 | collision, rest_overlap |
| oe_reversible_writing_board-4e29172596--00001 | 0.0484 | 0.0484 | closure_gap, collision, rest_overlap, steady_state_failed |
| kit_drawer_refrigerator-a13836fee6--00001 | 0.0408 | 0.0408 | collision, rest_overlap |
| lv_hitch_bicycle_carrier-7392438d59--00001 | 0.0398 | 0.0398 | collision, rest_overlap |
| hh_spin_mop_system-be15082a94--00003 | 0.0346 | 0.0346 | collision, rest_overlap |
| garden_leaf_blower-c544a6cd54--00001 | 0.0340 | 0.0340 | collision, rest_overlap |
| retail_complete_cash_register-8b123949e6--00002 | 0.0337 | 0.0337 | collision, rest_overlap |
| kit_drawer_refrigerator-a13836fee6--00003 | 0.0334 | 0.0334 | collision, rest_overlap |
| fur_desktop_sit_stand_converter-63e872f952--00003 | 0.0327 | 0.0327 | collision, rest_overlap |
| kit_dial_kitchen_scale-fb9ca9c8f1--00005 | 0.0267 | 0.0267 | collision, rest_overlap, steady_state_failed |
| retail_complete_cash_register-8b123949e6--00004 | 0.0248 | 0.0248 | closure_check_failed, collision, rest_overlap |

## 失败类别分布（按资产）

| category | assets |
| :--- | ---: |
| closure_check_failed | 1 |
| closure_gap | 6 |
| collision | 76 |
| rest_overlap | 73 |
| steady_state_failed | 13 |
| travel_leaves_parent | 3 |

稳态失败按检查项统计（次数）：`{'drift': 3, 'joint_drift': 74, 'speed': 2, 'warning': 1}`。

## 实验 1：导入资产重新生成碰撞体（T6）

- 资产数：20（主批次 + 小网格批次，按 object_id 去重）；重生成后全门禁通过 **3/20**；同链最大穿透 ≤2 mm 的资产：**4/20**。
- 其中 9/20 个资产至少有一个 Link 因 CoACD 失败/超时回退为整壳凸包（共 12 个 Link）；整壳凸包会填满内腔并放大穿透，因此这些资产的结果不能作为「CoACD 重生成本身是否可行」的证据。
- 小网格批次（`collider_exp_light`）用于在有限时间内补足样本，选择最小的视觉网格；主批次按字母序。

| 资产 | 通过 | 最大穿透(全部) | 最大穿透(同链) | 回退 Link |
| :--- | :--- | ---: | ---: | ---: |
| aud_cd_player-eafbb3d319--00004 | 否 | 0.0130 | 0.0130 | 1 |
| aud_electronic_keyboard-18c307b1cc--00002 | 否 | 0.0220 | 0.0220 | 0 |
| aud_melodica-1b392b0ca5--00001 | 否 | 0.0072 | 0.0072 | 1 |
| bath_floss_dispenser-1f809f8aab--00006 | 否 | 0.0029 | 0.0029 | 1 |
| bath_movable_shower_caddy-4127b550a8--00002 | 否 | 0.0974 | 0.0974 | 1 |
| ce_convertible_laptop-cec49fe665--00006 | 是 | 0.0000 | 0.0000 | 0 |
| ce_switched_power_strip-e147270f78--00002 | 否 | 0.0059 | 0.0059 | 0 |
| fur_bifold_storage_cabinet-bc38310f49--00002 | 否 | 0.0000 | 0.0000 | 0 |
| fur_expanding_compartment_organizer-da127130fe--00007 | 否 | 0.0280 | 0.0280 | 3 |
| fur_rotating_bookcase-28356ae658--00005 | 否 | 0.0255 | 0.0255 | 1 |
| hh_ceiling_fan-3182f38ad0--00003 | 是 | 0.0000 | 0.0000 | 0 |
| kit_baby_bottle_warmer-bb1dc30c54--00002 | 否 | 0.0586 | 0.0586 | 2 |
| kit_drawer_refrigerator-a13836fee6--00001 | 否 | 0.2130 | 0.2130 | 0 |
| kit_drawer_refrigerator-a13836fee6--00003 | 否 | 0.0432 | 0.0432 | 0 |
| kit_hand_mixer-759a259075--00003 | 否 | 0.0275 | 0.0275 | 0 |
| ml_indoor_thermohygrometer-ea60477935--00002 | 否 | 0.0078 | 0.0078 | 1 |
| oe_adhesive_transfer_applicator-34161dfae0--00001 | 否 | 0.0127 | 0.0127 | 0 |
| oe_telescopic_presentation_pointer-ef858c9287--00001 | 是 | 0.0000 | 0.0000 | 0 |
| safety_compact_security_safe-05e3dffd1c--00001 | 否 | 0.0199 | 0.0199 | 0 |
| spr_fixed_length_deploying_trekking_pole-ce955dd8f6--00001 | 否 | 0.0415 | 0.0415 | 1 |

## 实验 2：写入数据集 mjc_friction_solimp 后的稳态结果

- 原稳态失败资产：25；写入 solimp 后稳态通过 **8/25**（全门禁通过仍为 0/25，因为其他门禁也失败）。
- 剩余稳态失败的检查项分布：`{'drift': 9, 'joint_drift': 13, 'speed': 4, 'warning': 1}`。

| 资产 | 剩余检查项 |
| :--- | :--- |
| aud_digital_piano-7e7ac65845--00001 | joint_drift |
| aud_saxophone-ed96e5aaf8--00001 | drift, joint_drift |
| bath_movable_shower_caddy-4127b550a8--00002 | joint_drift |
| fur_folding_table-0366e4df06--00007 | drift, speed |
| hh_ceiling_fan-3182f38ad0--00003 | drift, joint_drift, speed |
| hh_room_humidifier-e3830e45d6--00003 | drift, joint_drift |
| kit_cup_dispenser-5389172fca--00001 | drift, speed |
| kit_dial_kitchen_scale-fb9ca9c8f1--00001 | drift, joint_drift |
| kit_dial_kitchen_scale-fb9ca9c8f1--00005 | joint_drift |
| kit_dial_kitchen_scale-fb9ca9c8f1--00008 | joint_drift |
| med_adjustable_crutch-1601abbf52--00001 | drift, speed |
| ml_indoor_thermohygrometer-ea60477935--00002 | joint_drift, warning |
| oe_reversible_writing_board-4e29172596--00001 | drift, joint_drift |
| opt_adjustable_continuous_photo_light-7f6236830e--00001 | joint_drift |
| safety_compact_security_safe-05e3dffd1c--00001 | joint_drift |
| spr_fixed_length_deploying_trekking_pole-ce955dd8f6--00001 | drift |
| tpm_packing_tape_gun-530de30d9e--00004 | joint_drift |

## 结论与 CP2 决策（用户已确认，2026-12-07）

1. 参考集的静止穿透绝大多数是**同链 Link 对**（数据集碰撞体为粗凸包并填满内腔，且数据集自身禁用同物体自碰撞）。实验 1 显示重新生成碰撞体**没有改善**（见上表；多次运行会因 CoACD 超时/回退在约 1–3/20 全通过、3–4/20 同链 ≤2 mm 之间波动，部分资产更差），因此**导入资产保留数据集碰撞体**，不默认重新生成；`--regenerate-colliders` 保留为显式选项。
2. 参考资产稳态：根 Link 名称以 `fixed` 开头的视为 anchored，稳态检查跳过整体漂移/速度项（仍检查 NaN/警告/关节漂移）；其余资产若仅整体漂移/速度失败，记为只报告 finding `steady_state_motion`；关节漂移/警告仍按失败处理。`mjc_friction_solimp` 已写入，25 个原稳态失败中 8 个修复。
3. DSL 测试程序（source.kind 非 neoworld）仍使用严格自由基座稳态检查。
4. 用户确认：完成上述补做与决策后，Phase 1 可以结项。

