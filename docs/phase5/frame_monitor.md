# Phase 5 P5/E7 · 帧检查常态化

输入包校验：`scenes_p3/<scene>/` 包含 `rgb/`、`cameras.json`、`plan.json`、`free_objects.json`、`scene_meta.json` 与观测深度 `depth/*.npy` + `depth_meta.json`（MoGe-3），`p2s scene verify-input` 5/5 通过。

帧检查接口：`p2s scene check-frame <scene_dir>`，输出逐视角中位绝对深度残差（双方 4 m 内有效像素）与逐物体残差。

| scene | 输入包 ok | 视角数 | 中位残差 m | 最差视角（m） | 最差物体（m） | 报告 |
| :--- | :---: | ---: | ---: | :--- | :--- | :--- |
| robocasa_layout02_style01 | True | 16 | 1.1324 | orbit01 (2.4511) | cab_main (2.6424) | `/mnt/E/pixel2sim/runs_p5/frame_monitor/robocasa_layout02_style01.json` |
| robocasa_layout04_style03 | True | 16 | 0.4972 | orbit05 (1.8152) | stack_1 (1.9141) | `/mnt/E/pixel2sim/runs_p5/frame_monitor/robocasa_layout04_style03.json` |
| robocasa_layout05_style05 | True | 16 | 0.4438 | orbit10 (1.8144) | countertop (3.0381) | `/mnt/E/pixel2sim/runs_p5/frame_monitor/robocasa_layout05_style05.json` |
| robocasa_layout07_style07 | True | 16 | 0.6930 | top00 (1.2385) | sink_faucet (4.3852) | `/mnt/E/pixel2sim/runs_p5/frame_monitor/robocasa_layout07_style07.json` |
| robocasa_layout09_style09 | True | 16 | 0.7104 | orbit02 (1.6969) | p3_free_cylinder (2.0022) | `/mnt/E/pixel2sim/runs_p5/frame_monitor/robocasa_layout09_style09.json` |

说明：残差单位为米（相机 z 深度）；较 Phase 4 monitor 的阈值 2 cm 且 8% 作为视图恶化判据，本表作为后续场景任务的固定基线。
