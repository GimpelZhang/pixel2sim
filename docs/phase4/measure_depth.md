# Phase 4 P2 · 测量与深度细化（前后对比）

物体数：30
深度形状误差 ≤10%：基线 **30/30** → 改后 **30/30**
深度误差均值：基线 0.0145 → 改后 0.0157
测量 untrusted：0/30；facts 来源/置信：全部存在

| object | 对齐前尺度 log 误差 | 基线深度误差 | 改后深度误差 | untrusted | loss |
| :--- | ---: | ---: | ---: | :---: | ---: |
| hh_folding_laundry_hamper-ed38261b22--00005 | 0.6243 | 0.0186 | 0.0186 | 否 | 0.000 |
| opt_articulated_stand_magnifier-f4a66aac87--00002 | 0.8893 | 0.0144 | 0.0144 | 否 | 0.000 |
| ind_adjustable_wrench-223d2c9d47--00001 | 2.0280 | 0.0092 | 0.0075 | 否 | 0.000 |
| lighting_articulated_portable_lantern-771667c390--00001 | 0.7676 | 0.0243 | 0.0243 | 否 | 0.000 |
| fur_folding_table-0366e4df06--00007 | 0.0747 | 0.0089 | 0.0089 | 否 | 0.000 |
| bath_heated_eyelash_comb-51d03edfca--00003 | 1.9486 | 0.0098 | 0.0134 | 否 | 0.000 |
| aud_home_audiovisual_receiver-9cbc5d49ae--00001 | 1.4968 | 0.0055 | 0.0055 | 否 | 0.000 |
| ce_indoor_intercom_station-39fbef6daf--00004 | 1.4033 | 0.0230 | 0.0230 | 否 | 0.000 |
| kit_baby_bottle_warmer-bb1dc30c54--00002 | 1.2644 | 0.0198 | 0.0198 | 否 | 0.000 |
| oe_adhesive_transfer_applicator-34161dfae0--00001 | 2.2130 | 0.0197 | 0.0197 | 否 | 0.000 |
| tpm_packing_tape_gun-530de30d9e--00004 | 2.0374 | 0.0173 | 0.0173 | 否 | 0.000 |
| safety_compact_security_safe-05e3dffd1c--00001 | 0.6184 | 0.0186 | 0.0186 | 否 | 0.000 |
| garden_folding_pruning_saw-03ab72620e--00006 | 1.9678 | 0.0078 | 0.0078 | 否 | 0.000 |
| med_manual_injection_syringe-ba31d38111--00001 | 2.9405 | 0.0048 | 0.0049 | 否 | 0.000 |
| opt_adjustable_continuous_photo_light-7f6236830e--00001 | 1.0231 | 0.0167 | 0.0167 | 否 | 0.000 |
| bath_adjustable_grooming_mirror-4fa48b8a51--00004 | 1.0928 | 0.0067 | 0.0067 | 否 | 0.000 |
| bath_floss_dispenser-1f809f8aab--00006 | 2.3674 | 0.0158 | 0.0158 | 否 | 0.000 |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00005 | 0.8341 | 0.0197 | 0.0197 | 否 | 0.000 |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00001 | 1.1610 | 0.0248 | 0.0362 | 否 | 0.000 |
| fur_pivot_mounted_sand_art-8aaa2272cb--00003 | 1.3346 | 0.0097 | 0.0097 | 否 | 0.000 |
| hh_drying_support_clip-862d90469e--00001 | 2.5417 | 0.0081 | 0.0081 | 否 | 0.000 |
| fur_pedestal_stool-33352e7f20--00005 | 0.6271 | 0.0221 | 0.0221 | 否 | 0.000 |
| bath_articulated_back_scrubber-569842aeea--00005 | 1.8839 | 0.0112 | 0.0112 | 否 | 0.000 |
| hh_ceiling_fan-3182f38ad0--00003 | 0.7054 | 0.0130 | 0.0154 | 否 | 0.000 |
| ce_convertible_laptop-cec49fe665--00006 | 1.7158 | 0.0102 | 0.0130 | 否 | 0.000 |
| hh_room_humidifier-e3830e45d6--00003 | 1.2399 | 0.0226 | 0.0226 | 否 | 0.000 |
| ce_indoor_intercom_station-39fbef6daf--00014 | 1.4169 | 0.0122 | 0.0147 | 否 | 0.000 |
| fur_expanding_compartment_organizer-da127130fe--00007 | 1.8052 | 0.0141 | 0.0141 | 否 | 0.000 |
| ce_tv_set_top_box_rigid_controls-00da53b610--00003 | 1.4458 | 0.0068 | 0.0068 | 否 | 0.000 |
| aud_stationary_powered_speaker_rigid_controls-5127652201--00004 | 1.1120 | 0.0208 | 0.0349 | 否 | 0.000 |

## 口径

- 基线：Phase 2/3 的逐视角尺度对齐（`align_scales`，固定 10% 截断）。
- 改后：逐视角尺度+偏移；截断 τ 0.3→0.02 m 退火；断层像素与掩码边界不参与。
- 雕刻：论文 A.2.1 三向投票（赞成/反对/弃权）、≥2 反对且多数移除、
  最佳切片存活 ≥35%、丢失 >40% 标记 untrusted；置信块写入 facts。
- 深度误差：GT 掩码内相对误差的逐视角中位数，再取物体中位数（与 B4 同口径）。

说明：改后平均深度误差（0.0157）略高于基线（0.0145），但 30/30 的 ≤10% 门槛维持；
对齐采用保守接受规则（仅在跨视角残差下降 ≥25%、偏移 ≤2.5 cm 时采用新参数，否则保留
视觉外壳初值），避免个别视图过拟合导致深度退化。untrusted 0/30；facts 全部带来源与
置信块（`kind=high`）。
