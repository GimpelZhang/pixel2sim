# Phase 7 P1 · 标定代际重算双栏对照（F1）

口径：新代际 = `scenes_p3`（修复后标定输入）上重建的真实交付运行（`runs_p7/p1/delivery`，零 Agent 模型调用；程序中物体几何/掩码/深度/对齐样本齐备）。旧代际 = Phase 3–5 在旧标定输入上的封存证据（只读引用，旧表不改写）。

- 输入：`/mnt/E/pixel2sim/scenes_p3`（新） vs `/mnt/E/pixel2sim/runs_p3`（旧）
- 校准自检：`/mnt/E/pixel2sim/runs_p7/p1/recalib/render_calibration.json` ok=True
- 统一 C5 谓词：`ppen_percent < 3.0 and checked_pairs > 0 and abs(max_penetration_m) <= 0.05 and interaction.ok`

## 1. C5（统一谓词）

| scene | 旧 P-Pen% | 旧最大穿透 m | 旧 C5 | 新 P-Pen% | 新 checked | 新最大穿透 m | 新交互 | 新 C5 | 新证据 |
| :--- | ---: | ---: | :---: | ---: | ---: | ---: | :---: | :---: | :--- |
| robocasa_layout02_style01 | 0.0000 | 0.0000 | 是 | 0.0000 | 17 | 0.0000 | 是 | 是 | `/mnt/E/pixel2sim/runs_p7/p1/delivery/robocasa_layout02_style01/scene/scene_report.json` |
| robocasa_layout04_style03 | 0.0000 | 0.0000 | 是 | 0.0000 | 17 | 0.0000 | 是 | 是 | `/mnt/E/pixel2sim/runs_p7/p1/delivery/robocasa_layout04_style03/scene/scene_report.json` |
| robocasa_layout05_style05 | 0.0000 | 0.0000 | 是 | 0.0000 | 17 | 0.0000 | 是 | 是 | `/mnt/E/pixel2sim/runs_p7/p1/delivery/robocasa_layout05_style05/scene/scene_report.json` |
| robocasa_layout07_style07 | 0.0000 | 0.0000 | 是 | 0.0000 | 17 | 0.0000 | 是 | 是 | `/mnt/E/pixel2sim/runs_p7/p1/delivery/robocasa_layout07_style07/scene/scene_report.json` |
| robocasa_layout09_style09 | 0.0000 | 0.0000 | 是 | 0.0000 | 17 | 0.0000 | 是 | 是 | `/mnt/E/pixel2sim/runs_p7/p1/delivery/robocasa_layout09_style09/scene/scene_report.json` |

## 2. D6（场景级 DINOv3 / SigLIP-2）

| scene | 旧 DINOv3 | 旧 SigLIP-2 | 新 DINOv3 | 新 SigLIP-2 | 新证据 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| robocasa_layout02_style01 | 0.4303 | —（旧代际未算场景级） | 0.5834 | 0.7782 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/d6.json` |
| robocasa_layout04_style03 | 0.5316 | —（旧代际未算场景级） | 0.5314 | 0.7140 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/d6.json` |
| robocasa_layout05_style05 | 0.4952 | —（旧代际未算场景级） | 0.5689 | 0.7518 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/d6.json` |
| robocasa_layout07_style07 | 0.4853 | —（旧代际未算场景级） | 0.5581 | 0.7515 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/d6.json` |
| robocasa_layout09_style09 | 0.5138 | —（旧代际未算场景级） | 0.4935 | 0.7288 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/d6.json` |

对象级 D6（20 测试物体）不消费 `scenes_p3`（证据来自 `testset_p3`），按输入消费面清单不属重算范围；如需同口径复核由 `tools/phase5/metrics_v2_eval.py`参数化入口复跑。

## 3. appearance（亮度/色差/DINOv3）

| scene | 旧亮度前 | 旧亮度后 | 新亮度前 | 新亮度后 | 旧色差前 | 旧色差后 | 新色差前 | 新色差后 | 旧 DINOv3 前→后 | 新 DINOv3 前→后 | 新材质采纳 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- | ---: |
| robocasa_layout02_style01 | 0.6198 | 0.0693 | 0.2779 | 0.2779 | 0.4006 | 0.1345 | 0.2840 | 0.2840 | 0.4303→0.4344 | 0.5834→0.5998 | 3 |
| robocasa_layout04_style03 | 0.7582 | 0.2819 | 0.3694 | 0.3694 | 1.1932 | 0.3840 | 0.2270 | 0.2270 | 0.5316→0.5108 | 0.5314→0.5314 | 0 |
| robocasa_layout05_style05 | 0.7701 | 0.6138 | 0.6504 | 0.6504 | 0.4866 | 0.3797 | 0.4059 | 0.4059 | 0.4952→0.5009 | 0.5689→0.5652 | 2 |
| robocasa_layout07_style07 | 0.6186 | 0.6060 | 0.5137 | 0.5137 | 0.6929 | 0.5439 | 0.5787 | 0.5787 | 0.4853→0.4614 | 0.5581→0.5595 | 2 |
| robocasa_layout09_style09 | 0.8371 | 0.1892 | 0.9196 | 0.8166 | 1.1356 | 0.2364 | 0.2070 | 0.1928 | 0.5138→0.4909 | 0.4935→0.4880 | 2 |

## 4. frame check（轮廓宽度 12% / 边缘行 2 cm / 射线交会 3 cm / 面偏移 3 cm）

| scene | 旧 silhouette issues | 旧 edge issues | 新 silhouette issues | 新 edge issues | 新证据 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| robocasa_layout02_style01 | 2 | 3 | 10 | 8 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/frame_check.json` |
| robocasa_layout04_style03 | 0 | 1 | 9 | 6 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/frame_check.json` |
| robocasa_layout05_style05 | 1 | 1 | 6 | 6 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/frame_check.json` |
| robocasa_layout07_style07 | 3 | 2 | 9 | 8 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/frame_check.json` |
| robocasa_layout09_style09 | 0 | 0 | 9 | 10 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/frame_check.json` |

## 5. 说明

- 旧代际列只读引用封存证据（`runs_p3/…/scene_report.json`、`runs_p4/appearance/appearance.json`、`runs_p4/metrics/metrics.json`、`runs_p5/static_audit/audit_eval_phase3.json`），未改写旧文档数字。
- 新代际四类指标只认真实交付运行产物；box-proxy replay 的数字不进入本表。
- 旧代际 DINOv3 场景列取自 Phase 4 metrics 表；Phase 6 P4 的 appearance 在新标定输入 + P1 fixed replay 上的软指标结果见 `docs/phase6/appearance_v3.md`，为框体几何上的单列重评，不替代本表真实交付运行数字。
