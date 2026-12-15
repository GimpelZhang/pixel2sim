# Phase 4 → Phase 5 交接

## 1. 交付状态

- 分支 `phase4`（自 `main` @ `6e6fd7a` 拉出）已开发并提交；合并与推送在 P10 收尾执行。
- 验收报告：`docs/phase4/acceptance_report.md`（D1–D11 逐项判定与证据）。
- 执行台账：`/home/junchuan/robot/pixel2sim_phase4_Complete.md`。
- 回归基线：`/mnt/E/pixel2sim/regression_p4/baseline/summary.json` 与 `det_comparison.json`
  （两次确定性运行 `ok=true`）；最终机制回归 `/mnt/E/pixel2sim/regression_p4/final/run1`。
- 运行数据：`/mnt/E/pixel2sim/runs_p4/`（`test_gt`、`metrics`、`appearance`、`hybrid`、
  `fault_injection`）。

## 2. 本阶段新增机制与文件

| 任务 | 机制 | 文件/入口 |
| :--- | :--- | :--- |
| P0 | 四层回归 + 确定性 profile；回执扩展；故障注入 | `tests/regression/`、`configs/optimizer.regression.yaml`、`configs/quality.baseline.yaml`、`tools/phase4/inject_fault.py`、`docs/phase4/receipts.md` |
| P1 | parsimony、逐视图方向门控、锚点编辑/字面量提升 | `optimizer/fit.py`、`dsl/anchor.py`、`tools_program.py`、`configs/quality.yaml`、`docs/phase4/fit_trust.md` |
| P2 | 三向投票雕刻（弃权/切片/untrusted）、尺度+偏移退火对齐 | `measurement/carving.py`、`measurement/facts.py`、`perception/align.py`、`tools/phase4/measure_depth_eval.py`、`docs/phase4/measure_depth.md` |
| P3 | 帧检查/回归归因/台账/audit/清单核对 | `scene_loop/`（render/inventory/audit/issues/attribution/monitor）、`tools/phase4/fault_injection_eval.py`、`docs/phase4/scene_loop.md` |
| P4 | 同款拷贝摆位（kind_row） | `scene/copy_pose.py`、`docs/phase4/copy_posing.md` |
| P5 | 评测指标与五状态 AS-gIoU/AOR | `metrics/`、`configs/metrics.yaml`（frozen）、`tools/phase4/metrics_eval.py`、`tools/phase4/articulation_eval.py`、`docs/phase4/metrics_table.md` |
| P6 | 灯光/材质拟合 | `appearance/fit.py`、`tools/phase4/appearance_eval.py`、`docs/phase4/appearance.md` |
| P7 | 分级准入、生成凭证、进程组、第二消费者 | `mcp_server/admission.py`、`mcp_server/consumers.py`、`agents/process_group.py`、`docs/phase4/robustness.md` |
| P8 | 回执聚类、8 个纯函数 helper、指南更新 | `tools/phase4/rsi_cluster.py`、`dsl/helpers.py`、`docs/phase4/rsi_report.md`、`docs/phase3/authoring_guide.md` §7 |
| P9 | 混合资产加速（背景 dataset 实体、零 Agent 调用） | `scene/hybrid.py`、`tools/phase4/fetch_hybrid_assets.py`、`tools/phase4/hybrid_eval.py`、`docs/phase4/hybrid.md` |
| P3/P9 | 场景观测深度（MoGe） | `tools/phase4/perceive_scene_depth.py`（5 场景 `scenes_p3/<scene>/depth/`） |

## 3. 已知限制与遗留

0. **P9/D10 结果**：最终合集 `hybrid_final` 背景占比 50–70%、模型调用 1053→464（−55.9%）、
   C5 门禁 5/5（逐场景 checked 21/13/17/19/15 对 >0、P-Pen 0%、最大穿透 0 m、交互过）、
   场景 DINOv3 5/5 持平或上升（layout05/07 初轮因 plan.json 无 region 下降，用带 region 的
   Phase 3 交付 plan 补跑后转正）。经验：场景计划必须带 region；自由件需保留全分辨率视图做
   颜色种子测量；背景 dataset 碰撞体应使用测量盒 box。
1. **D2 参数找回**：程序级 5/30→6/30、逐 seed 66/150→72/150（+9.1%），未达软目标；
   Framed 均值上升但 `iou_all` 计数 19→16 下降；如实记录。
2. **B8 拟合非确定性**：D1 回归重放使用 `configs/optimizer.regression.yaml`（关闭 Adam，
   CEM-only 逐位确定）；完整优化器在平坦 loss 区域同一 seed 仍有漂移（Phase 2 B8 残余）。
   若要彻底解决，Phase 5 应做确定性反向传播或 CPU 参考梯度。
3. **D7 外观拟合**：亮度误差 3/5 场景降幅 ≥50%，2/5 未达；材质一致性门控拒绝全部候选
   （单场景仅 1 个整体材质），需更细的材质分割/分类。
4. **D6 指标**：SigLIP-2/Uni3D 不可用，使用 DINOv3 多视角替代；五状态 GT 部件掩码为
   Phase 4 按 FK 重渲染生成；AOR 采用部件顶点 PCA 主轴近似；1 个 Phase 3 GT 重建拟合被拒。
5. **场景重建保真度**：继承 Phase 3 的 fixture 尺寸/位姿与未锚定导出限制；建议 Phase 5
   评估 anchored 导出、推拉测试限定可动件与 fixture 尺寸先验。
6. **类 RSI**：仅一次离线聚类 + 人工审核 + 回归上线；自动工具演化与双端等价性门禁未做。
7. **CoACD 性能**：碰撞分解已加逐 link 隔离与 60 s 预算（超时凸包回退，只报告），
   解决了病态薄件的长时间计算。
8. **混合资产**：仅映射到 NeoWorld-10K 中确有本地素材的类目（cabinet/drawer/organizer/
   storage/refrigerator/oven/microwave/dishwasher/toaster/rack/hamper）；后台实体缩放为
   统一比例并放在测量盒中心，仍用简化测量盒，不追求几何保真。
9. **未在范围内**：完整 RSI 自动门禁、真机 Sim-to-Real、SAM-HQ 可选路线。

## 4. 建议的 Phase 5 方向

- 确定性拟合反向传播（消除 B8 残余，允许 D1 恢复完整 Adam 配置）。
- anchored 场景导出与锚定后稳态评估；fixture 尺寸/位姿先验与批量测量。
- 完整 RSI：自动候选 helper 生成 + 双端等价性门禁 + 自动回归准入。
- 指标：补齐 SigLIP-2/Uni3D 权重、AOR 改用论文部件坐标系定义、补全五状态 GT 数据。
- 场景帧检查常态化：把 `scenes_p3/<scene>/depth/` 的 MoGe 观测深度纳入场景输入包。
