# Phase 2 · 验收报告

| # | 验收项 | 结果 | 证据 |
| :--- | :--- | :--- | :--- |
| B1 | 容器与 Phase 1 回归 | **通过** | `runs/phase2/p0_container.json` |
| B2 | 张量端原语 | **通过** | `tests/unit/twin` |
| B3 | 张量端/Blender 一致性 | **通过** | `runs/phase2/parity.json` |
| B4 | 感知前端 | **未通过（用户已知悉并接受，2026-12-09）** | `runs/phase2/perception_eval.json` |
| B5 | 开发集参数找回 | **未通过（用户已知悉并接受，2026-12-09）** | `runs/phase2/dev_gt/summary.json` |
| B6 | 基准集参数找回 | **未通过（用户已知悉并接受，2026-12-09）** | `runs/phase2/test_gt/summary.json` |
| B7 | 准入规则 | **通过** | `runs/phase2/b7.json` |
| B8 | 可复现性 | **未通过** | `runs/phase2/reproducibility.json` |
| B9 | 感知证据拟合（只记录） | 记录 | `runs/phase2/test_perceived/summary.json` |

## 运行汇总

- dev_gt（B5）: 17/20 程序达标；Framed IoU 达标 20；参数找回达标 17；用时中位数 21.0305 s，最大 24.953 s
- test_gt（B6）: 5/30 程序达标；Framed IoU 达标 19；参数找回达标 5；用时中位数 27.5345 s，最大 29.19 s
- test_perceived（B9）: 4/30 程序达标；Framed IoU 达标 12；参数找回达标 4；用时中位数 27.518500000000003 s，最大 29.057 s
- calibration: 29 个物体达到 P8 阈值；frozen=None

## 未达标程序

- dev_gt/bowl_revolve: IoU_all=True, param_recovered=2, max_duration=20.995 s
- dev_gt/hinged_lid_box: IoU_all=True, param_recovered=3, max_duration=21.801 s
- dev_gt/telescopic_slide: IoU_all=True, param_recovered=2, max_duration=23.721 s
- test_gt/aud_adjustable_loudspeaker-ddf8e3b3c2--00001: IoU_all=True, param_recovered=3, max_duration=29.01 s
- test_gt/aud_adjustable_loudspeaker-ddf8e3b3c2--00005: IoU_all=True, param_recovered=2, max_duration=27.65 s
- test_gt/aud_home_audiovisual_receiver-9cbc5d49ae--00001: IoU_all=True, param_recovered=2, max_duration=27.897 s
- test_gt/bath_adjustable_grooming_mirror-4fa48b8a51--00004: IoU_all=False, param_recovered=1, max_duration=29.19 s
- test_gt/bath_articulated_back_scrubber-569842aeea--00005: IoU_all=False, param_recovered=1, max_duration=29.049 s
- test_gt/bath_floss_dispenser-1f809f8aab--00006: IoU_all=True, param_recovered=1, max_duration=27.755 s
- test_gt/bath_heated_eyelash_comb-51d03edfca--00003: IoU_all=False, param_recovered=1, max_duration=28.99 s
- test_gt/ce_convertible_laptop-cec49fe665--00006: IoU_all=True, param_recovered=1, max_duration=23.254 s
- test_gt/ce_indoor_intercom_station-39fbef6daf--00014: IoU_all=True, param_recovered=2, max_duration=27.864 s
- test_gt/ce_tv_set_top_box_rigid_controls-00da53b610--00003: IoU_all=True, param_recovered=3, max_duration=27.132 s
- test_gt/fur_folding_table-0366e4df06--00007: IoU_all=False, param_recovered=3, max_duration=27.93 s
- test_gt/fur_pedestal_stool-33352e7f20--00005: IoU_all=True, param_recovered=2, max_duration=27.717 s
- test_gt/fur_pivot_mounted_sand_art-8aaa2272cb--00003: IoU_all=False, param_recovered=2, max_duration=27.762 s
- test_gt/garden_folding_pruning_saw-03ab72620e--00006: IoU_all=True, param_recovered=2, max_duration=27.679 s
- test_gt/hh_ceiling_fan-3182f38ad0--00003: IoU_all=False, param_recovered=2, max_duration=27.664 s
- test_gt/hh_drying_support_clip-862d90469e--00001: IoU_all=False, param_recovered=1, max_duration=29.074 s
- test_gt/hh_folding_laundry_hamper-ed38261b22--00005: IoU_all=False, param_recovered=1, max_duration=28.811 s
- test_gt/ind_adjustable_wrench-223d2c9d47--00001: IoU_all=False, param_recovered=2, max_duration=26.122 s
- test_gt/kit_baby_bottle_warmer-bb1dc30c54--00002: IoU_all=True, param_recovered=3, max_duration=27.708 s
- test_gt/lighting_articulated_portable_lantern-771667c390--00001: IoU_all=True, param_recovered=2, max_duration=27.747 s
- test_gt/med_manual_injection_syringe-ba31d38111--00001: IoU_all=False, param_recovered=0, max_duration=28.538 s
- test_gt/oe_adhesive_transfer_applicator-34161dfae0--00001: IoU_all=True, param_recovered=1, max_duration=28.839 s
- test_gt/opt_adjustable_continuous_photo_light-7f6236830e--00001: IoU_all=True, param_recovered=2, max_duration=27.84 s
- test_gt/opt_articulated_stand_magnifier-f4a66aac87--00002: IoU_all=True, param_recovered=3, max_duration=25.995 s
- test_gt/tpm_packing_tape_gun-530de30d9e--00004: IoU_all=False, param_recovered=0, max_duration=29.015 s

## 偏离与说明

- 详见执行台账 `~/robot/pixel2sim_phase2_Complete.md` §6。
- SAM 3.1 的 `sam3.1_multiplex.pt`（视频 multiplex）未下载；图像掩码使用 `facebook/sam3/sam3.pt`。
- B4：SAM3 掩码 IoU ≥0.90 与 MoGe 深度（视觉外壳尺度对齐后）≤10% 的物体数见 `runs/phase2/perception_eval.json`。
- P8：见 `docs/phase2/calibration.md`。
- **行序修复（2026-12-08，提交 061d152）**：张量渲染输出此前是自下而上，而 RGB、基准 GT、numpy 轮廓和深度数组都是自上而下；开发集 GT 恰好同向，因此 B5 未受影响，但**修复前的基准集标定结果全部作废**（拟合是垂直镜像的）。修复后 hamper twin-vs-GT 0.58→0.94；基准集标定以 p8-calib-v2 为准，开发集 B5 的 gt14 结果对全局翻转不变、仍然有效。
- **拓扑守卫**：拟合只在固定拓扑内搜索（候选的顶点数与初始场景不一致时记为不可行），与论文 A.3.3 的设定一致。
- **遗留问题**：带孔盖面优先用 mapbox-earcut；回退的桥接+耳切在少数形状上仍可能留边界边（睫毛梳/注射器的 parity），30/30 parity 全绿后销项。

