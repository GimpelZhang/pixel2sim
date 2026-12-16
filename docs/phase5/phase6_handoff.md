# Phase 5 → Phase 6 交接

## 1. 交付状态

- 分支 `phase5`（自 `main` @ `8880c8e` 拉出）已开发并提交；最终合并/推送按 P10 流程执行。
- 执行台账：`/home/junchuan/robot/pixel2sim_phase5_Complete.md`。
- 验收报告：`docs/phase5/acceptance_report.md`（E1–E11 逐项判定与证据）。
- 回归产物：`/mnt/E/pixel2sim/regression_p5/`（P0 基线 `baseline/`，最终 `final/run1`、`run2`）。
- 运行数据：`/mnt/E/pixel2sim/runs_p5/`（det_probe、det_verify、anchored、static_audit、metrics、appearance、frame_monitor、rsi_auto、samhq_tiny、real_photos、fault_injection）。

## 2. 本阶段新增机制与文件

| 任务 | 机制 | 文件/入口 |
| :--- | :--- | :--- |
| P0/P1 | 确定性拟合（前向差分参考梯度、det 配置 1e-4 容差） | `configs/optimizer.det.yaml`、`src/p2s/optimizer/fit.py`、`tests/regression/{run_all,compare}.py`、`tools/phase5/{diagnose_determinism,determinism_verify}.py`、`docs/phase5/determinism.md` |
| P2 | anchored 导出、统一交互口径、fixture 先验/批量测量 | `src/p2s/scene/{assembly,scan}.py`、`src/p2s/measurement/{fixture_priors,batch_measure}.py`、`configs/fixture_priors.yaml`、`tools/phase3_interaction_test.py`、`tools/phase5/anchored_eval.py`、`docs/phase5/anchored.md` |
| P3 | 静态审计（轮廓宽度、边缘读数）接入 audit/台账 | `src/p2s/scene_loop/static_audit.py`、`src/p2s/scene_loop/{audit,monitor}.py`、`tools/phase5/{extract_scene_gt_boxes,static_audit_eval,fixture_fidelity_eval}.py`、`docs/phase5/fixture_fidelity.md` |
| P4 | SigLIP-2 接入、AOR 论文 E.3.2 口径、五状态 GT 核对、metrics v2 冻结 | `src/p2s/metrics/{similarity,articulation}.py`、`configs/metrics.yaml`、`tools/phase5/{aor_eval,metrics_v2_eval}.py`、`docs/phase5/metrics_table_v2.md` |
| P5 | 场景输入包含深度并校验、`p2s scene check-frame/verify-input` | `src/p2s/scene/input_package.py`、`src/p2s/cli.py`、`tools/phase5/frame_monitor_eval.py`、`docs/phase5/frame_monitor.md` |
| P6 | 材质分割（CIELAB 聚类）与逐区域/逐 geom 尺度拟合 | `src/p2s/appearance/segmentation.py`、`tools/phase5/appearance_v2_eval.py`、`docs/phase5/appearance_v2.md` |
| P7 | 完整 RSI：候选生成 + 双端等价性门禁 + 自动回归准入（gate-and-hold） | `configs/rsi_auto.yaml`、`tools/phase5/rsi_auto.py`、`docs/phase5/rsi_auto.md` |
| P8 | SAM-HQ 子进程 worker、pipeline/CLI 后端选项、B4 复评 | `src/p2s/perception/{samhq_worker,workers,pipeline}.py`、`src/p2s/cli.py`、`tools/phase5/samhq_eval.py`、`docs/phase5/samhq.md` |
| P9 | YCB-Video 适配、tabletop prompt、端到端真实照片验证 | `tools/phase5/{ycbv_prepare,run_real_photos}.py`、`docs/phase5/{real_photo_subset,real_photos}.md` |
| P10 | 复评、验收报告、交接 | `docs/phase5/{acceptance_report,phase6_handoff}.md` |

## 3. 已知限制与遗留

（待 P9 与最终回归完成后补充/确认。）

## 4. 建议的 Phase 6 方向

- RSI 自动门禁深化：候选生成覆盖更多结构模板、自动回归准入接入持续集成、multi-round 自动迭代。
- 真实照片规模化：扩大 YCB-Video/HomebrewedDB 场景数，完善真实场景的桌面物体分割与尺度先验。
- 场景 fixture 位置/尺寸保真：修复 fixture 测量区域与摆位缺陷（当前覆盖率 1/47），再按 CP2 匹配口径复测。
- 外观拟合：改进观测/渲染像素对应（掩码对齐）以让材质一致性门控实际采纳材质。
