# Phase 6 → Phase 7 交接

## 1. 本阶段资产与结论摘要

- 代码分支：`phase6`（基于 `main` @ `f13438b`），提交见最终验收报告。
- 关键新增/修改模块：
  - `tools/phase3_render_scenes.py`：修复相机外参四元数转置与 fovy 二次转度缺陷；
    `tools/phase6/verify_render_calibration.py` 自检（roundtrip/fx/可见性/YCB adapter）。
  - `src/p2s/measurement/scene_fixtures.py`：自由物锚点公制深度标定 + 立面 run 切分
    + `copy_pose` 平铺 + `fixture_priors` 补全；`configs/fixture_priors.yaml` 扩充真实桌面类目。
  - `tools/phase4/hybrid_eval.py --replay fixed|legacy`、`tools/phase6/fixture_fidelity_eval.py`。
  - `src/p2s/agents/real_runner.py`：真实照片崩溃恢复（`scene.xml` 恢复评分）；
    `configs/real_gates.yaml` + `real_gates.py` 修复轮/墙钟/调用预算；
    `src/p2s/perception/desktop_objects.py` 颜色种子+SAM-HQ；`desktop_measure.py`。
  - `src/p2s/agents/scene_coordinator.py`：重复中心保留全部实例、unmeasured 预算耗尽
    路径与修复轮补全。
  - `src/p2s/appearance/pixel_alignment.py` + `tools/phase6/appearance_v3_eval.py`：
    观测像素↔渲染 geom 的 3D 对齐与逐 geom 材质门控。
  - `configs/rsi_auto.yaml` 模板库 9 种 + `tools/phase6/rsi_ci.py` 一条命令 CI。
  - `src/p2s/optimizer/fit.py` admission 边界 float32 容差修复；
    `tools/phase6/det_sand_art_probe.py`、`breast_pump_refit.py`。
- 主要结果（详见 `docs/phase6/acceptance_report.md`）：
  - P1/F1：fix 13/40=32.5%（硬≥30% 通过）、匹配对尺寸误差中位 0.2269（硬≤0.25 通过），
    软 60% 未达如实；legacy 新输入 0/40；故障注入 15/15 检测+归因。
  - P2：真实域崩溃恢复、预算门控、桌面分割、先验和测量报告成文。
  - P4/F4：5/5 场景材质采纳（硬通过）；亮度/色差/DINOv3 软目标未达项如实。
  - P5/F5：9 模板、2 轮 CI 决策记录，门禁候选 gate-and-hold，CP3 终审后按用户决定合入。
  - P6/F6：sand_art det 根因修正，Framed 0.3225→0.6615 且 admitted=true、两次零差。
  - P7/F7：Uni3D 依赖按计划放弃并记录（DINOv3 替代延续）；breast_pump perturb0
    admission 通过但 Framed=0 局限如实记录。
  - P3/F2/F3：YCB v2 可执行率 25/25=100%（硬≥85% 通过）、C5 0/5（硬≥3/5 未达如实），
    HomebrewedDB 5 场景可执行 22/22=100%、C5 0/5；10/10 场景 SIGABRT 后从 scene.xml
    恢复评分（详见 `docs/phase6/real_photos_v2.md`）；F8 最终回归与合并记录见验收报告。
- 证据数据根：`/mnt/E/pixel2sim/runs_p6/`、`/mnt/E/pixel2sim/regression_p6/`。

## 2. 遗留问题与已知限制

1. **F1 软目标覆盖 60% 未达**：主要剩余困难为 wall-pair 去除后部分上层柜/遮挡 fixture
   支撑面不足；硬门禁通过但下一步可提升 run 合并与支撑谷底宽度分辨率。
2. **F2/F3 真实域**：真实桌面 MoGe 深度无绝对尺度锚点（无 P1 自由物），P2 测量报告显示
   合并位置/尺寸误差有改善但单场景不一致；以 P3 端到端双口径结果为准，若未达硬门禁
   需继续研究深度尺度/桌面分割，不改阈值。
3. **F4 外观**：P4 在 P1 fixed replay 场景新标定输入上逐 geom 门控已 5/5 采纳，但亮度
   ≥50% 降幅与色差/ DINOv3 软目标未全达（详见 `docs/phase6/appearance_v3.md`）；
   原因包括对齐样本仍受几何偏移/灯光差异影响、P1 场景为框体几何。
4. **F5 RSI**：候选为纯算术几何辅助函数（证据阈值 ≥3 物体/≥3 次）；真实论文级 RSI
   需更丰富的结构语义与模板，当前为工程化 CI 闭环。
5. **F6 det**：仅修复 admission 边界舍入误判；其余程序沿用 Phase 5 记录，最终 D1 回归
   覆盖；`fd_adaptive` 仅保留选项未启用。
6. **F7 指标**：Uni3D 依赖明确放弃（open_clip 已装、deepspeed wheel 缺 runtime 依赖、
   pointnet2_ops 编译失败、open3d 未装），继续 DINOv3 同族替代；breast_pump
   admission 通过但 Framed=0，五状态 GT 指标未恢复，维持例外说明。
7. **Phase 3–5 场景输入标定缺陷追溯**：旧交付结果均基于旧标定输入生成（见验收报告
   追溯章节）；下一阶段重算计划已列在验收报告。

## 3. Phase 7 候选方向

1. **真实域规模化**：扩大 YCB-Video/HomebrewedDB 场景数；引入真实传感器深度或桌面平面
   绝对尺度锚点；完善桌面遮挡/反光分割与固定物体先验；建立真实域回归基线（双口径）。
2. **论文完整 RSI**：扩展模板库到结构语义级（叠放/内缩/居中/圆弧/成排/比例/内径/倒角/
   偏移/旋转阵列），接入多轮自动准入与 CP3 人工终审，持续保留候选证据与决策日志。
3. **Sim-to-Real 边界**：量化 MoGe 深度尺度误差、真实桌面光照/材质差距、训练/渲染域
   迁移的边界条件；将 P2 桌面分割、P4 像素对齐与真实域测量纳入端到端门禁。
4. **场景标定输入重算**：按验收报告追溯章节的计划，以修复后的相机标定输入重建 5 个
   RoboCasa 场景交付运行并重算 C5/D6/appearance/frame-check 指标，与 Phase 3–5 旧
   数字分栏对照。

## 4. 复现命令速查

```bash
# 相机标定自检
tools/run.sh python tools/phase6/verify_render_calibration.py

# P1 fixture 回放与保真评估
tools/run.sh python tools/phase4/hybrid_eval.py --replay fixed
tools/run.sh python tools/phase6/fixture_fidelity_eval.py

# P2 真实测量评估
tools/run.sh python tools/phase6/real_measure_eval.py

# P4 外观评估（P1 fixed replay 场景）
tools/run.sh python tools/phase6/appearance_v3_eval.py --out /mnt/E/pixel2sim/runs_p6/p4/appearance \
  --doc docs/phase6/appearance_v3.md --run-root /mnt/E/pixel2sim/runs_p6/p1/p1_fixed \
  --scene-root /mnt/E/pixel2sim/scenes_p3 --no-light-fit --depth-tol 0.25

# P5 RSI CI（一条命令：生成+门禁+D1 回归+决策记录）
tools/run.sh python tools/phase6/rsi_ci.py run --round 1

# 最终 D1 回归两次并比较
tools/run.sh python tests/regression/run_all.py run --out /mnt/E/pixel2sim/regression_p6/final/run1
tools/run.sh python tests/regression/run_all.py run --out /mnt/E/pixel2sim/regression_p6/final/run2
tools/run.sh python tests/regression/run_all.py compare \
  /mnt/E/pixel2sim/regression_p6/final/run1 \
  /mnt/E/pixel2sim/regression_p6/final/run2 \
  --out /mnt/E/pixel2sim/regression_p6/final/comparison.json
```
