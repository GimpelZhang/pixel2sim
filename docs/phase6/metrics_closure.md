# Phase 6 P7 · 指标与 GT 收尾（F7）

## 1. Uni3D 运行时依赖（终态：明确放弃并记录）

目标：将 open_clip / pointnet2_ops / deepspeed / open3d 安装到
`/mnt/E/pixel2sim/third_party/pydeps`；装不齐则按计划明确放弃并记录，E5 口径的
同族替代（DINOv3 多视角相似度 `dinov3_multiview_mean`）继续有效。

尝试记录（容器 Python 3.12.3 / torch 2.10.0+cu128，`P2S_RUN_NETWORK=host`）：

| 依赖 | 尝试结果 | 说明 |
| :--- | :--- | :--- |
| `open_clip_torch` | **已安装** 4.3.0 | `pip install --no-deps --target ...` 成功；`import open_clip` OK |
| `deepspeed` | **wheel 已安装 0.20.3** | `--no-deps` 安装成功，但运行时缺 `hjson` 等依赖；且没有 Uni3D 推理编码器实现，单装无意义 |
| `pointnet2_ops` | **失败（明确放弃）** | PyPI 无该包；源码 `git+.../Pointnet2_PyTorch#subdirectory=pointnet2_ops_lib` 在构建隔离下缺 torch，`--no-build-isolation` 下 CUDA 扩展编译失败（`Error compiling objects for extension`） |
| `open3d` | **未安装（明确放弃）** | 与其余包同一命令因 `pointnet2_ops` 解析失败而中止；0.20.0 wheel 体积大、当前受限网络下不现实；且非 Uni3D 核心推理必需 |

结论：`p2s.metrics.similarity.uni3d_available()` 实际检查结果为
`{"available": false, "reasons": ["pointnet2_ops unavailable: ModuleNotFoundError"],
"substitute": "dinov3_multiview_mean"}`；Uni3D 运行时依赖**按计划明确放弃**，
指标表继续使用 DINOv3 多视角同族替代并标注（E5 口径延续），不伪造 Uni3D 数值。
安装日志/证据：`runs/watchdog/p6-p7-unid3-install/log.txt` 及本终端 pip 尝试输出摘要。

## 2. med_electric_breast_pump--00004 GT 补齐

Phase 3 GT 拟合曾因 `mean_iou_gain` / `pose_out_of_bounds` 被拒，五状态 GT 记例外。
P6/P7 用 `tools/phase6/breast_pump_refit.py` 在**不修改 admission 阈值**的前提下重试：
GT 证据改用 `runs_p3/p8_gt_fixed/_gt/<id>`（npy GT masks/depth），配置
`configs/optimizer.yaml`，max_seconds=60，seed=0。

| attempt | admitted | kept_initial | Framed | candidate mean IoU | 拒绝原因 |
| :--- | :---: | :---: | ---: | ---: | :--- |
| defaults | false | true | 0.0000 | 0.0000 | `mean_iou_gain` |
| perturb0（seed=0 20% 常量扰动 + 10° 位姿扰动） | **true** | false | 0.0000 | 0.02392 | —（mean_before 0 → mean_after 0.02392；per-view IoU 0/0/0.0536/0.0421；edge growth 1.03） |

- 终态：**formal admission 已通过**（`admitted=true`），证据
  `/mnt/E/pixel2sim/runs_p6/p7/breast_pump_refit.json` 及 `breast_pump_perturb0.json`；
- 诚实说明：虽然通过 admission 规则（平均 IoU 增益 0.0239 ≥ 0.002），但其
  Framed IoU 仍为 0（程序轮廓与该物体 GT 掩码几乎不重合），因此“GT 补齐”仅是
  准入状态补齐，几何质量并未恢复；metrics 表仍保留该物体原例外说明并注明本轮
  refit admission 结果，不将 0.0 Framed 包装成有效 GT 质量，也不篡改既有五状态
  指标（Phase 5 `metrics_table_v2` 数值保持不变）。

## 3. 完成判据对照

- F7：Uni3D 依赖装不齐已明确放弃并记录（替代口径继续）；breast_pump 重跑拟合
  取得 admission 并如实记录 Framed=0 局限；`docs/phase6/metrics_closure.md` 成文。
