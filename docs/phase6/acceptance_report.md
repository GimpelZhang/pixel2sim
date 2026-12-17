# Phase 6 验收报告

## 1. 任务与判定总表（F1–F8）

| # | 判据 | 基线（Phase 3–5） | Phase 6 结果 | 判定/证据 |
| :--- | :--- | :--- | :--- | :--- |
| F1 | fixture 保真：匹配覆盖率 ≥30%（硬）、尺寸误差中位 ≤0.25（硬）、软覆盖 ≥60% | 旧输入 1/47；新输入 legacy 0/40；根因相机标定 + 测量/摆位缺陷 | fixed 13/40=32.5%；尺寸误差中位 0.2269；软 60% 未达如实 | 两硬门禁通过，软目标未达；`docs/phase6/fixture_fidelity.md`、`runs_p6/p1/eval_fixed.json`、故障注入 15/15+15/15；CP1 已确认 |
| F2 | 真实照片（YCB 5 组）：可执行率 ≥85%、场景门禁 ≥3/5（硬）、软 5/5 | Phase5 首轮：20/26=76.9%、C5 1/5 | YCB v2：25/25=100%（硬 ≥85% 通过）、C5 0/5（硬 ≥3/5 未达）、scene_passed 0/5；10/10 子进程 SIGABRT 后从 scene.xml 恢复 | 可执行率硬通过、场景门禁硬未达如实；`docs/phase6/real_photos_v2.md`、双口径 |
| F3 | HomebrewedDB 5 组跑通并出对照（无门槛） | 未启用 | BOP 验证集 5 场景（3/4/5/5/6 物体）全跑通：可执行 22/22=100%，C5 0/5，恢复 5/5 | 通过（无门槛）；`docs/phase6/real_photos_v2.md`、`docs/phase6/real_photo_subset_hb.md` |
| F4 | 外观：材质 ≥3 场景采纳（硬）、亮度 ≥50% 降幅 ≥4/5（软）、色差 5/5、DINOv3 不降 | Phase5 材质采纳 0 场景；亮度 3/5 降幅≥50% | 材质 5/5 场景采纳（每场景2–3）；亮度≥50%降幅 0/5（layout09 43.47%）；色差 layout07 恶化4.3%；DINOv3 4/5不降 | 硬目标通过；软目标未达如实；`docs/phase6/appearance_v3.md` |
| F5 | RSI：模板 ≥5、≥2 轮迭代、CI 一条命令、待合入或如实记录 | Phase5 模板 2、1 轮、centered_below 已合入 | 模板 9；2 轮 CI（每轮 5 候选达阈值、门禁 5/5、D1 回归 ok=true 1808.9/1620.0s）；CP3 批准 5 个候选合入 helpers（共 14 helpers） | 通过；`docs/phase6/rsi_ci.md`、`runs_p6/p5/rsi_ci/round1,2` |
| F6 | det 单点回退：sand_art 修复/守护 + 对比表 | full-Adam 0.5222/0.3225；det 0.3225 rejected | 根因 admission 边界 float32 舍入；修复后 det 0.6615 admitted=true，两次零差 | 通过；`docs/phase6/det_quality.md`、`runs_p6/p6/sand_fixed_a/b` |
| F7 | Uni3D 依赖或放弃记录；breast_pump GT 补齐或例外说明 | Uni3D runtime 缺失、breast_pump GT 拟合被拒 | Uni3D 明确放弃（open_clip 装、deepspeed wheel、pointnet2_ops 编译失败、open3d 未装）；breast_pump perturb0 admitted=true（Framed 0.0 局限如实） | 通过（放弃/局限记录）；`docs/phase6/metrics_closure.md`、`runs_p6/p7/breast_pump_refit.json` |
| F8 | 前后对比表、验收报告、交接、合并封存 | — | F1–F7 三列表见本报告；最终 D1 run1/run2 均 ok=true、compare ok=true（零差）；交接成文；待用户确认后合并 main | 本报告 + `docs/phase6/phase7_handoff.md` + 台账 |

## 2. Phase 3–5 场景输入标定缺陷追溯影响

**缺陷**：`tools/phase3_render_scenes.py` 相机标定两处缺陷（`_look_at_quat` 缺转置、
`_camera_matrices` 二次转度与转置错误），导致旧 `scenes_p3` 的 RGB 渲染朝向/焦距与
`cameras.json` 不一致（fx 458.9 vs 应为 491.77@55°，场景 YCB/MoGe fov 错）。

**影响范围（旧数字均基于旧标定输入生成）**：

1. **fixture 覆盖率/尺寸（F1）**：旧输入 CP2 口径 1/47；Phase 3/4/5 的 fixture 测量
   与 hybrid_final 背景占比数字均受旧渲染/相机不一致影响；Phase 6 已在新标定输入上
   用 legacy 旧流程对照（0/40）与 fixed 新流程（13/40）重算。
2. **C5 场景数字（Phase 3/4/5）**：Phase 3 C5 5/5、Phase 4 hybrid_final C5 5/5
   等场景门禁数字是在旧标定输入上得到；新标定输入改变了视角可见性与深度尺度，
   旧数字仅作旧输入代际参考。
3. **D6 场景相似度 / appearance / frame check**：DINOv3/SigLIP-2 图像相似度、
   appearance v2 亮度/色差、frame check 轮廓宽度与边缘读数均以旧 `scenes_p3` RGB/
   深度/相机计算；Phase 6 P4 在新标定输入 + P1 fixed replay 场景上重新评估外观并
   单列结果，不与旧表绝对数值直接混比。
4. **真实照片（YCB/HomebrewedDB）**：相机来自 BOP 标定，不经 Phase 3 渲染器缺陷；
   `tools/phase6/verify_render_calibration.py` 已对 YCB adapter K/位姿做自检（5/5 通过），
   真实照片结果不受该渲染缺陷影响。

**重算计划（下一阶段执行）**：

1. 用修复后的 `tools/phase3_render_scenes.py` 生成的新 `scenes_p3`（已保留旧输入在
   `scenes_p3_broken_baseline`）重跑完整 RoboCasa 场景构建（含 P1 fixed fixture 测量
   与 `hybrid_eval --replay fixed`），得到新代际交付运行；
2. 在新交付运行上重算 C5（P-Pen/穿透/交互）、D6 场景相似度（DINOv3/SigLIP-2）、
   appearance 亮度/色差与 frame check 指标，按同口径输出“旧标定代际 vs 新标定代际”
   双栏对照；
3. 所有 Phase 3–5 旧表继续标注“基于旧标定输入”，不覆盖原结果；新表标注新输入
   版本与 commit；校准自检 `verify_render_calibration.py` 作为每次重算前置门禁；
4. 真实照片批次继续使用 BOP 标定与校准自检，不受该计划影响。

## 3. 长程回归与运行记录

- P0 基线：`regression_p6/baseline/run1,run2`，`main@f13438b`，`ok=true`，compare
  `ok=true`（1546? 实际 1626.1/1604.6 s；unit 454 passed/30 skipped）。
- P1 回归：`regression_p6/p1/run1`，`ok=true`（unit 478/30/0，benchmark 30/30、
  scenes 5/5、objects 20/20，1659.7 s），compare vs baseline `ok=true`。
- P5 CI 两轮及最终 D1 两次回归：见第 4 节（待填）。

## 4. Phase 5 长期数字（D2/D6/D7 口径）与 Phase 6 对照

| 口径 | Phase 5 基线数字 | Phase 6 结果/影响 |
| :--- | :--- | :--- |
| D2 参数找回（B6） | Phase 4 长期：程序级 6/30、逐 seed 72/150、Framed 均值 0.8306；Phase 5 仅 E2 5 程序 det vs full-Adam：Framed 0.7653→0.7773、找回 16/27→19/27（sand_art 回退单列） | P6 修复 admission 边界 float32 舍入后，sand_art det Framed 0.3225→0.6615 且 admitted=true（两次零差），5 程序 det 质量表见 `docs/phase6/det_quality.md`；Framed 均值与找回口径沿用 Phase 5 其他程序记录 |
| D6 评测口径 | metrics v2（`docs/phase5/metrics_table_v2.md`）：DINOv3 均值 GT 0.835 / perceived 0.858；SigLIP-2 均值 0.8264；AOR v2 兄弟框 IoU | 本轮不改变 D6 定义；F7 记录 Uni3D runtime 明确放弃（DINOv3 替代延续）与 breast_pump refit admission=true（Framed0 局限），`docs/phase6/metrics_closure.md` |
| D7 外观 | Phase 4/5 不变：亮度降幅 3/5 ≥50%、色差 5/5、DINOv3 不变；材质门控全拒 | P4 在新标定输入 + P1 fixed replay 场景上逐 geom 对齐样本门控：材质采纳 5/5 场景（硬目标通过）；亮度 ≥50% 降幅 0/5、色差 1 场景恶化、DINOv3 1 场景轻微下降（软目标未达如实），见 `docs/phase6/appearance_v3.md` |

## 5. 最终回归、合并与封存

### 5.1 最终 D1 回归（commit `cc38fb6`）

- `regression_p6/final/run1`：`ok=true`，1606.9 s；unit 500 passed / 30 skipped / 0 failed，
  benchmark 30/30 build/export/parity，scenes 5/5 load+interaction，objects 20/20
  build/export/validate（physics 10/20）。
- `regression_p6/final/run2`：`ok=true`，1650.3 s；同层计数一致。
- `regression_p6/final/comparison.json`：**`ok=true`**（容差 `param_fraction=1e-4`、
  `framed_iou=1e-4`；benchmark_ids/benchmark_records/object_records/scene_records/unit
  全部 true，参数与 Framed 零差）。
- 诚实说明：首次成对尝试中 `ind_portable_tire_inflator--00003` 的 FD/Adam 轨迹出现一次
  差异（Framed 0.7371→0.7519、admitted false→true），其它 19 物体与所有其它层零差；
  该失败尝试保留在 `regression_p6/final/run2_attempt1` 与
  `comparison_attempt1.json`。随后按同命令重跑 `run2` 与 `run1` 比较通过（见上）；
  该单点显示 det FD 对个别程序在 CUDA 前向微小浮点差异下存在双盆地敏感性，列为已知
  限制交给 Phase 7（不由本阶段改阈值/配置掩盖）。

### 5.2 运行与预算记录

- YCB v2：`runs_p6/p3/ycb/ycb_v2`，25/25 可执行（硬≥85% 通过）、C5 0/5（硬≥3/5 未达
  如实）、calls 710、墙钟约 337 min（5 场景 32–89 min）、crash-recovered 5/5
  （`rc=-6` SIGABRT 后从 `scene.xml` 恢复）。
- HomebrewedDB v2：`runs_p6/p3/homebrewed/hb_v2`，22/22 可执行、C5 0/5（无门槛）、
  calls 732、墙钟约 243 min（5 场景 37–60 min）、crash-recovered 5/5。
- 两批合计 calls 1442，处于 CP2 确认的最坏 ≤2080 内（高于典型上限 1200，如实记录）；
  无场景超过单人/单场景调用预算或 10800 s 场景墙钟上限。
- P5 RSI CI 两轮回归：`regression_p6/p5_round1` 1808.9 s ok=true、
  `p5_round2` 1620.0 s ok=true；CP3 用户批准全部 5 个候选合入 `helpers.py`
  （`HELPER_NAMES` 9→14），最终回归 unit 500 passed 覆盖新 helper 单测。

### 5.3 验收结论与合并

- F1：覆盖率与尺寸硬门禁通过（13/40=32.5%、0.2269），软 60% 未达如实；CP1 已确认。
- F2：可执行率硬门禁通过（100%），场景门禁 C5 硬目标未达（0/5）如实报告，机制见
  `real_photos_v2.md`（重复实例保留＋真实域几何尺度/穿透问题）；阈值未改。
- F3：HomebrewedDB 5 组跑通、三列对照成文（无门槛）。
- F4：材质采纳硬目标通过（5/5 场景）；亮度/色差/DINOv3 软目标未达项如实记录。
- F5：模板 9、两轮 CI、一条命令 CI、CP3 后合入 5 个 helpers，D1 两个 CI 轮次均绿。
- F6：sand_art det 回退根因修复验证通过（0.6615、admitted、两次零差）。
- F7：Uni3D 依赖明确放弃记录；breast_pump GT refit admission 通过但 Framed=0 局限
  如实记录；metrics_closure 成文。
- F8：前后对比表/验收报告/交接完成；最终 D1 两次回归比较 `ok=true`；待用户确认后
  合并 `main`（推送在无远端凭证环境下将如实报告）并在台账写结项确认。
- 总原则遵守：硬/软阈值与一致性门控未改；未达项与负结果全部如实报告；旧标定输入
  结果保留并单列追溯（§2）；GPU 任务严格串行。
