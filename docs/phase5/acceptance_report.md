# Phase 5 验收报告（E1–E11）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `/home/junchuan/robot/pixel2sim_phase5_plan.md` |
| 台账 | `/home/junchuan/robot/pixel2sim_phase5_Complete.md` |
| 分支 | `phase5`（自 `main` @ `8880c8e` 拉出） |
| 检查点 | CP0 计划已定；CP1 已批准（前向差分参考梯度，1e-4）；CP2 已确认（IoU 匹配口径 + metrics v2）；CP3 终审待用户确认 |
| 日期 | 2026-12-16 |

## 1. 验收判定总表

| # | 判据 | 判定 | 证据 |
| :--- | :--- | :--- | :--- |
| E1 | 回归基线 v2；完整优化器配置；两次比较通过（P0 10⁻³，P1 后 10⁻⁴） | **通过（P0 漂移基线如实记录；P1 后 det 1e-4 两次重验）** | P0 `regression_p5/baseline/full1..2`（full-Adam 8/20 拟合超 1e-3，ok=false）；det `configs/optimizer.det.yaml` 默认 + compare 1e-4；`docs/phase5/{regression,determinism}.md` |
| E2 | 同 seed 重复拟合参数差 ≤ 区间宽度 10⁻⁴；漂移最大 5 程序 ×2 全过；B8 关闭 | **通过** | 30 程序同 seed ×2 漂移测量（27/30 漂移）选出 top5；`runs_p5/det_verify/verify.json` 5/5 ok=true，参数差/Framed 差均 0.0；诊断探针证明前向一致、反向原子累加非确定；B8 关闭 |
| E3 | anchored 导出与稳态；交互口径统一（开合仅铰接件、推拉仅自由件、fixture 不施力） | **通过** | 5 场景 anchored 导出（移除 6–8 freejoint、冻结 0–9 装饰关节）；anchored 稳态 5/5 通过（无 NaN/warning/drift/joint drift）；交互 5/5：每场景推拉 2 自由件、fixture 未施力；`docs/phase5/anchored.md` |
| E4 | fixture 尺寸误差中位数降 ≥30%（软）；静态审计接入闭环；场景级基线 | **静态审计机制通过；软目标未达（如实记录）** | 匹配口径覆盖率 1/47（匹配对 1<5 仅附注中位数 0.2024；诊断列 0.6892/47）；静态审计 phase3 delivered 6 silhouette + 7 edge issues；故障注入 15/15 检测、15/15 归因（+小件 3/3）；`docs/phase5/fixture_fidelity.md` |
| E5 | SigLIP-2/Uni3D；AOR 论文口径；五状态 GT 部件掩码；metrics_table v2 | **通过（Uni3D 同族替代注明）** | SigLIP-2 本地权重接入（40 值均值 0.8264）；AOR v2 兄弟框 IoU（GT 均值 0.0001 / perceived 0.0004；无兄弟对 0.0）；Uni3D 运行时依赖缺失按 DINOv3 替代；五状态掩码 20/20 存在，19 合法 +1 例外；`docs/phase5/metrics_table_v2.md`、`configs/metrics.yaml` v2 frozen |
| E6 | 材质分割后拟合；亮度 ≥50% 降幅 ≥4/5（软）；色差 5/5；DINOv3 不降 | **机制通过；软目标未达（如实记录）** | CIELAB 分割 + 逐区域/逐 geom 尺度拟合已实现并跑 5 场景；一致性门控仍拒绝全部候选（像素错位），亮度降幅 3/5 ≥50%、色差 5/5、DINOv3 不变；`docs/phase5/appearance_v2.md` |
| E7 | MoGe 深度纳入输入包；帧检查接口化与 5 场景残差表 | **通过** | `p2s scene verify-input` 5/5 通过（16 视角 depth + depth_meta）；`p2s scene check-frame` 接口化；5 场景逐视角/逐物体残差报告；`docs/phase5/frame_monitor.md` |
| E8 | 完整 RSI 一轮迭代：自动候选 + 双端门禁 + 自动回归准入；D1 无退化 | **通过** | 生成扫描 96 程序 → 候选 `centered_below`（4 程序/5 处）；双端门禁（合成+真实输入，native vs tensor+梯度核对）接受，故意不等价候选拒绝；gate-and-hold + 准入逻辑 + 测试；`docs/phase5/rsi_auto.md` |
| E9 | SAM-HQ 接入；B4 掩码改善（软 ≥27/30） | **通过（软目标达成）** | SAM-HQ 0.3 兼容 Py3.12/torch2.10；独立子进程 worker + pipeline/CLI 后端；B4 掩码 **28/30**（基线 22/30），深度 30/30；`docs/phase5/samhq.md` |
| E10 | 真实照片 5 组场景端到端（YCB-Video）；与 RoboCasa 对照 | **完成（记录口径；按 C4/C5 门槛判定则未达：可执行 76.9% < 85%、场景 1/5，受执行限制影响）** | 5 组 YCB-Video 场景（12 帧/场景、MoGe 深度、真值外置）真实协调器+物体作者端到端；可执行率 20/26=0.769、C5 1/5（仅 000050 P-Pen 0%/checked3/交互过）；与 RoboCasa（C5 5/5、C4 20/20、调用 1053→464）并列对照；000049/55 评分子进程异常从 scene.xml 恢复、000057/51 首轮集成后终止后续修复轮（如实记录）；`docs/phase5/{real_photo_subset,real_photos}.md` |
| E11 | 全量前后对比、验收报告、下一步交接、合并封存 | **报告/交接完成；合并待用户确认** | 本文件、`docs/phase5/phase6_handoff.md`、台账；最终 D1 compare `ok=true`（1e-4） |

## 2. 每项机制的前后对比（三列）

| 机制 | 基线 | 改后 | 测试/证据 |
| :--- | :--- | :--- | :--- |
| P1 确定性（B8） | 27/30 程序同 seed 漂移 0.11–0.83；5 程序 max 0.6233–0.8255 | det 配置 top5 ×2 参数/Framed 差 0.0；admission 一致；质量对照 full→det Framed 0.7653→0.7773、找回 16/27→19/27（1 程序 sand_art 回退单列） | `docs/phase5/determinism.md`、`runs_p5/det_verify/verify.json` |
| P2 anchored/交互 | 全部实体自由关节；推拉覆盖 fixture | anchored 5/5 稳态通过；交互推拉仅 2 自由件、fixture 未施力；P-Pen 0% | `docs/phase5/anchored.md` |
| P3 fixture 保真 | 覆盖率 1/47；匹配对 1<5 附注中位数 0.2024；诊断列 0.6892 | 软目标未达；静态审计新增 2 类 issue（6 silhouette + 7 edge 检出）；故障注入 15/15 | `docs/phase5/fixture_fidelity.md` |
| P4 指标 | DINOv3 替代 SigLIP-2/Uni3D；AOR PCA 旋转弧度 | SigLIP-2 实测；AOR 兄弟框 IoU（0–1）；五状态 19+1；metrics v2 frozen | `docs/phase5/metrics_table_v2.md` |
| P5 帧检查 | 深度未入输入包；无统一接口 | 深度入包校验 5/5；`p2s scene check-frame`；5 场景残差表 | `docs/phase5/frame_monitor.md` |
| P6 外观 | Phase 4：亮度降幅 3/5 ≥50%，色差 5/5，材质门控拒绝全部 | 材质分割 3–9 区域/场景，门控仍拒绝全部；数字维持 3/5、5/5、DINOv3 不变（软目标未达） | `docs/phase5/appearance_v2.md` |
| P7 RSI | 离线聚类+人工审核 | 自动候选生成 + 双端等价门禁（接受 1 / 拒 0；含故意不等价拒绝用例）+ 自动回归准入（run1 ok=true）+ CP3 用户终审批准写入 helpers.py、run2 ok=true + compare ok=true | `docs/phase5/rsi_auto.md`、`runs_p5/rsi_auto/`、`docs/phase5/regression.md` |
| P8 SAM-HQ | B4 掩码 22/30 | SAM-HQ vit_tiny 掩码 28/30（软目标 ≥27 达成）；深度 30/30 | `docs/phase5/samhq.md` |
| P9 真实照片 | 无公开数据真实照片场景 | YCB-Video 5 组：可执行率 20/26=0.769、C5 1/5（000050 通过；P-Pen 0–100%、最大穿透最深 5.48 cm）；回执 776、000050 总调用 113；与 RoboCasa 域差距分析 | `docs/phase5/real_photos.md` |

## 3. 最终回归与确定性重验

最终 D1 回归以 `configs/optimizer.det.yaml`（完整优化器 + 前向差分参考梯度，容差 1e-4）运行两次：
`/mnt/E/pixel2sim/regression_p5/final/run1` 与 `run2`（commit e73c1a0）。两次均 `ok=true`：
unit 454 passed / 30 skipped、benchmark 30/30、scenes 5/5、objects 20/20（physics 10/20）；
`final/comparison.json` **ok=true**（容差 1e-4，参数差与 Framed 差 0.0）。详见 `docs/phase5/regression.md`。

Phase 4 各机制在新基线上的长期数字：
- **D2（参数找回，B6 口径）**：Phase 4 长期数字程序级 6/30、逐 seed 72/150、Framed 均值 0.8306 保持不变；
  Phase 5 仅对 E2 的 5 个漂移最大程序做 det vs full-Adam 对照：Framed 0.7653→0.7773、找回常量 16/27→19/27
  （达 90% 程序 1/5→3/5；`sand_art` 回退单列，见 `docs/phase5/determinism.md`）。
- **D6（评测口径）**：升级为 metrics v2（`docs/phase5/metrics_table_v2.md`，`configs/metrics.yaml` v2 frozen）；
  DINOv3 均值 GT 0.835 / perceived 0.858 维持，新增 SigLIP-2（均值 0.8264）与 AOR v2（兄弟框 IoU 0–1）。
- **D7（外观）**：Phase 5 复测数字与 Phase 4 一致（亮度降幅 3/5 ≥50%、色差 5/5、DINOv3 不变；材质门控仍全拒），
  见 `docs/phase5/appearance_v2.md`。

## 4. P9 真实照片结果

数据集与终选 5 组见 `docs/phase5/real_photo_subset.md`（YCB-Video 000050/000055/000049/000057/000051，每场景 12 keyframe，MoGe 深度，真值外置）。
运行 `real_20261216`（真实 gpt-6-luna 协调器 + mimo-v2.6-pro 物体作者，tabletop plan prompt）：

| scene | 规划 | 场景实体 | 可执行率 | 回执/调用 | P-Pen% | checked | 最大穿透 m | 交互 | C5 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| 000050 | 5 | 3 | 0.600 | 113 | 0.0 | 3 | 0.000 | 是 | 是 |
| 000055 | 6 | 5 | 0.833 | 回执 225 | 20.0 | 15 | 0.0548 | 是 | 否 |
| 000049 | 5 | 2 | 0.400 | 回执 146 | 100.0 | 1 | 0.0454 | 是 | 否 |
| 000057 | 5 | 5 | 1.000 | 回执 182 | 28.6 | 21 | 0.0504 | 是 | 否 |
| 000051 | 5 | 5 | 1.000 | 回执 110 | 17.9 | 28 | 0.0504 | 是 | 否 |

合计：可执行率 20/26=0.769、C5 1/5、回执总数 776（000050 总调用 113）；对照 RoboCasa C5 5/5、C4 20/20、调用 1053→464。
执行限制：000049/000055 子进程写出 scene.xml 后异常退出，评分从 scene.xml 恢复；000057/000051 首轮集成导出后为控制墙钟终止后续修复轮；
000050 正常完成（rounds=1）。机制解释与域差距见 `docs/phase5/real_photos.md`。

## 5. 未解决项与软目标

- E4 软目标未达：fixture 位置/尺寸保真缺陷（空间匹配覆盖率 1/47）；静态审计只报不代改；`_group` 实例拆分与 `geom_aabb` 缺陷已修并单测。
- E6 软目标未达：材质一致性门控仍拒绝全部候选（渲染/观测像素错位），保留 Phase 4 门控行为。
- E5 的 Uni3D 运行时依赖缺失（open_clip/pointnet2_ops/deepspeed/open3d），用 DINOv3 同族替代并注明；SigLIP-2 已真实接入。
- P9 真实照片域差距与方法限制按 §4 记录。
- 继承限制：场景 fixture 位置/尺寸保真、真实照片规模化、完整 RSI 多轮演化留给 Phase 6（见交接）。
