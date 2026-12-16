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
| E1 | 回归基线 v2；完整优化器配置；两次比较通过（P0 10⁻³，P1 后 10⁻⁴） | **P0 基线漂移如实记录；P1 后 det 配置 10⁻⁴ 两次重验见 §3** | P0 `regression_p5/baseline/full1..2`（full-Adam 8/20 拟合超 1e-3，ok=false）；det `configs/optimizer.det.yaml` 默认 + compare 1e-4；`docs/phase5/{regression,determinism}.md` |
| E2 | 同 seed 重复拟合参数差 ≤ 区间宽度 10⁻⁴；漂移最大 5 程序 ×2 全过；B8 关闭 | **通过** | 30 程序同 seed ×2 漂移测量（27/30 漂移）选出 top5；`runs_p5/det_verify/verify.json` 5/5 ok=true，参数差/Framed 差均 0.0；诊断探针证明前向一致、反向原子累加非确定；B8 关闭 |
| E3 | anchored 导出与稳态；交互口径统一（开合仅铰接件、推拉仅自由件、fixture 不施力） | **通过** | 5 场景 anchored 导出（移除 6–8 freejoint、冻结 0–9 装饰关节）；anchored 稳态 5/5 通过（无 NaN/warning/drift/joint drift）；交互 5/5：每场景推拉 2 自由件、fixture 未施力；`docs/phase5/anchored.md` |
| E4 | fixture 尺寸误差中位数降 ≥30%（软）；静态审计接入闭环；场景级基线 | **静态审计机制通过；软目标未达（如实记录）** | 匹配口径覆盖率 1/47（匹配对 1<5 仅附注中位数 0.2024；诊断列 0.6892/47）；静态审计 phase3 delivered 6 silhouette + 7 edge issues；故障注入 15/15 检测、15/15 归因（+小件 3/3）；`docs/phase5/fixture_fidelity.md` |
| E5 | SigLIP-2/Uni3D；AOR 论文口径；五状态 GT 部件掩码；metrics_table v2 | **通过（Uni3D 同族替代注明）** | SigLIP-2 本地权重接入（40 值均值 0.8264）；AOR v2 兄弟框 IoU（GT 均值 0.0001 / perceived 0.0004；无兄弟对 0.0）；Uni3D 运行时依赖缺失按 DINOv3 替代；五状态掩码 20/20 存在，19 合法 +1 例外；`docs/phase5/metrics_table_v2.md`、`configs/metrics.yaml` v2 frozen |
| E6 | 材质分割后拟合；亮度 ≥50% 降幅 ≥4/5（软）；色差 5/5；DINOv3 不降 | **机制通过；软目标未达（如实记录）** | CIELAB 分割 + 逐区域/逐 geom 尺度拟合已实现并跑 5 场景；一致性门控仍拒绝全部候选（像素错位），亮度降幅 3/5 ≥50%、色差 5/5、DINOv3 不变；`docs/phase5/appearance_v2.md` |
| E7 | MoGe 深度纳入输入包；帧检查接口化与 5 场景残差表 | **通过** | `p2s scene verify-input` 5/5 通过（16 视角 depth + depth_meta）；`p2s scene check-frame` 接口化；5 场景逐视角/逐物体残差报告；`docs/phase5/frame_monitor.md` |
| E8 | 完整 RSI 一轮迭代：自动候选 + 双端门禁 + 自动回归准入；D1 无退化 | **门禁通过、待 CP3 终审/最终回归准入** | 生成扫描 96 程序 → 候选 `centered_below`（4 程序/5 处）；双端门禁（合成+真实输入，native vs tensor+梯度核对）接受，故意不等价候选拒绝；gate-and-hold + 准入逻辑 + 测试；`docs/phase5/rsi_auto.md` |
| E9 | SAM-HQ 接入；B4 掩码改善（软 ≥27/30） | **通过（软目标达成）** | SAM-HQ 0.3 兼容 Py3.12/torch2.10；独立子进程 worker + pipeline/CLI 后端；B4 掩码 **28/30**（基线 22/30），深度 30/30；`docs/phase5/samhq.md` |
| E10 | 真实照片 5 组场景端到端（YCB-Video）；与 RoboCasa 对照 | **运行中/结果见 §4** | 5 组 YCB-Video 场景适配（12 帧/场景、MoGe 深度、真值外置）；用户确认预算（典型 300–600、最坏 ≤1040）后运行；`docs/phase5/{real_photo_subset,real_photos}.md` |
| E11 | 全量前后对比、验收报告、下一步交接、合并封存 | **报告/交接完成；合并待最终回归与用户确认** | 本文件、`docs/phase5/phase6_handoff.md`、台账 |

## 2. 每项机制的前后对比（三列）

| 机制 | 基线 | 改后 | 测试/证据 |
| :--- | :--- | :--- | :--- |
| P1 确定性（B8） | 27/30 程序同 seed 漂移 0.11–0.83；5 程序 max 0.6233–0.8255 | det 配置 top5 ×2 参数/Framed 差 0.0；admission 一致；质量对照 full→det Framed 0.7653→0.7773、找回 16/27→19/27（1 程序 sand_art 回退单列） | `docs/phase5/determinism.md`、`runs_p5/det_verify/verify.json` |
| P2 anchored/交互 | 全部实体自由关节；推拉覆盖 fixture | anchored 5/5 稳态通过；交互推拉仅 2 自由件、fixture 未施力；P-Pen 0% | `docs/phase5/anchored.md` |
| P3 fixture 保真 | 覆盖率 1/47；匹配对 1<5 附注中位数 0.2024；诊断列 0.6892 | 软目标未达；静态审计新增 2 类 issue（6 silhouette + 7 edge 检出）；故障注入 15/15 | `docs/phase5/fixture_fidelity.md` |
| P4 指标 | DINOv3 替代 SigLIP-2/Uni3D；AOR PCA 旋转弧度 | SigLIP-2 实测；AOR 兄弟框 IoU（0–1）；五状态 19+1；metrics v2 frozen | `docs/phase5/metrics_table_v2.md` |
| P5 帧检查 | 深度未入输入包；无统一接口 | 深度入包校验 5/5；`p2s scene check-frame`；5 场景残差表 | `docs/phase5/frame_monitor.md` |
| P6 外观 | Phase 4：亮度降幅 3/5 ≥50%，色差 5/5，材质门控拒绝全部 | 材质分割 3–9 区域/场景，门控仍拒绝全部；数字维持 3/5、5/5、DINOv3 不变（软目标未达） | `docs/phase5/appearance_v2.md` |
| P7 RSI | 离线聚类+人工审核 | 自动候选生成 + 双端等价门禁（接受 1 / 拒 0；含故意不等价拒绝用例）+ 自动回归准入（gate-and-hold） | `docs/phase5/rsi_auto.md`、`runs_p5/rsi_auto/` |
| P8 SAM-HQ | B4 掩码 22/30 | SAM-HQ vit_tiny 掩码 28/30（软目标 ≥27 达成）；深度 30/30 | `docs/phase5/samhq.md` |
| P9 真实照片 | 无公开数据真实照片场景 | 见 §4 | `docs/phase5/real_photos.md` |

## 3. 最终回归与确定性重验

（最终 det 回归 run1/run2 与 compare 结果待补记；预期 ok=true、容差 1e-4。）

## 4. P9 真实照片结果

（待 P9 运行完成后补记。）

## 5. 未解决项与软目标

- E4 软目标未达：fixture 位置/尺寸保真缺陷（空间匹配覆盖率 1/47）；静态审计只报不代改；`_group` 实例拆分与 `geom_aabb` 缺陷已修并单测。
- E6 软目标未达：材质一致性门控仍拒绝全部候选（渲染/观测像素错位），保留 Phase 4 门控行为。
- E5 的 Uni3D 运行时依赖缺失（open_clip/pointnet2_ops/deepspeed/open3d），用 DINOv3 同族替代并注明；SigLIP-2 已真实接入。
- P9 真实照片域差距与方法限制按 §4 记录。
- 继承限制：场景 fixture 位置/尺寸保真、真实照片规模化、完整 RSI 多轮演化留给 Phase 6（见交接）。
