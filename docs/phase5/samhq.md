# Phase 5 P8 · SAM-HQ 掩码精修（E9，可选）

## 兼容性
- SAM-HQ 包 `segment-anything-hq==0.3`（纯 Python wheel）可安装并导入于
  Python 3.12 / torch 2.10 容器环境（registry：`vit_tiny/vit_b/vit_l/vit_h`）。
- 权重：`/mnt/E/pixel2sim/models/sam-hq/sam_hq_vit_tiny.pth`（42.5 MB，最小可用权重）；以独立子进程
  `p2s.perception.samhq_worker` 推理。已接入 `perceive(..., sam_backend="samhq", samhq_checkpoint=...)`
  与 CLI `p2s perceive --sam-backend samhq --samhq-checkpoint ...`（默认仍为 SAM 3）。
- 单测：`tests/unit/perception/test_samhq_worker.py`（权重类型识别、框坐标换算、pipeline 后端参数）。
- 使用与 SAM 3 相同的物体框提示（articulation bbox 投影，归一化 cx/cy/w/h）；
  深度列复用 Phase 2 MoGe 证据（30/30 维持），仅替换 B4 掩码。

## B4 掩码结果（沿用 `tools/phase2_perception_eval.py` 口径，返回码 0）

- SAM-HQ 掩码 IoU ≥0.90：**28/30**（Phase 2 SAM 3 基线 22/30；软目标 ≥27/30）
- 深度误差 ≤10%：30/30（未重跑，沿用原 MoGe 证据）

| object | SAM-HQ mask IoU |
| :--- | ---: |
| hh_folding_laundry_hamper-ed38261b22--00005 | 0.9509 |
| opt_articulated_stand_magnifier-f4a66aac87--00002 | 0.9705 |
| ind_adjustable_wrench-223d2c9d47--00001 | 0.9765 |
| lighting_articulated_portable_lantern-771667c390--00001 | 0.9842 |
| fur_folding_table-0366e4df06--00007 | 0.9749 |
| bath_heated_eyelash_comb-51d03edfca--00003 | 0.9220 |
| aud_home_audiovisual_receiver-9cbc5d49ae--00001 | 0.9856 |
| ce_indoor_intercom_station-39fbef6daf--00004 | 0.9872 |
| kit_baby_bottle_warmer-bb1dc30c54--00002 | 0.9903 |
| oe_adhesive_transfer_applicator-34161dfae0--00001 | 0.9876 |
| tpm_packing_tape_gun-530de30d9e--00004 | 0.9661 |
| safety_compact_security_safe-05e3dffd1c--00001 | 0.9885 |
| garden_folding_pruning_saw-03ab72620e--00006 | 0.9678 |
| med_manual_injection_syringe-ba31d38111--00001 | 0.9622 |
| opt_adjustable_continuous_photo_light-7f6236830e--00001 | 0.9851 |
| bath_adjustable_grooming_mirror-4fa48b8a51--00004 | 0.8016 |
| bath_floss_dispenser-1f809f8aab--00006 | 0.9804 |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00005 | 0.9834 |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00001 | 0.9874 |
| fur_pivot_mounted_sand_art-8aaa2272cb--00003 | 0.8127 |
| hh_drying_support_clip-862d90469e--00001 | 0.9663 |
| fur_pedestal_stool-33352e7f20--00005 | 0.9843 |
| bath_articulated_back_scrubber-569842aeea--00005 | 0.9518 |
| hh_ceiling_fan-3182f38ad0--00003 | 0.9441 |
| ce_convertible_laptop-cec49fe665--00006 | 0.9528 |
| hh_room_humidifier-e3830e45d6--00003 | 0.9896 |
| ce_indoor_intercom_station-39fbef6daf--00014 | 0.9777 |
| fur_expanding_compartment_organizer-da127130fe--00007 | 0.9759 |
| ce_tv_set_top_box_rigid_controls-00da53b610--00003 | 0.9844 |
| aud_stationary_powered_speaker_rigid_controls-5127652201--00004 | 0.9849 |

结论：SAM-HQ 达到 28/30；软目标 ≥27/30 达成。

评估工具尾输出：`231, "text_mask_iou": null, "views": 4}
{"object": "aud_stationary_powered_speaker_rigid_controls-5127652201--00004", "mask_iou": 0.9848906655955438, "depth_median_rel_error": 0.020777206439777245, "pre_scale_log_error": 1.1120069009952815, "text_mask_iou": null, "views": 4}
wrote /mnt/E/pixel2sim/runs_p5/samhq_tiny/b4_samhq.md and /mnt/E/pixel2sim/runs_p5/samhq_tiny/benchmark/perception_eval.json`
