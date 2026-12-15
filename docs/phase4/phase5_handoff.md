# Phase 4 → Phase 5 交接（草稿，P10 定稿）

## 1. 本阶段新增资产

- 回归入口：`tests/regression/run_all.py`（四层）+ `compare.py`；基线
  `/mnt/E/pixel2sim/regression_p4/baseline/`。
- 场景修复闭环：`src/p2s/scene_loop/`（render/frame check/inventory/audit/issues/attribution/monitor），
  集成在 `SceneCoordinator` 的 ≤3 轮循环内。
- 故障注入：`tools/phase4/inject_fault.py`、`tools/phase4/fault_injection_eval.py`。
- 拷贝摆位：`src/p2s/scene/copy_pose.py`。
- 评测口径：`src/p2s/metrics/`（similarity/articulation/closed/render_object），
  `tools/phase4/metrics_eval.py`、`tools/phase4/articulation_eval.py`、`configs/metrics.yaml`。
- 外观拟合：`src/p2s/appearance/fit.py`、`tools/phase4/appearance_eval.py`。
- 工程健壮性：`admission.py`、`consumers.py`、`process_group.py`、生成凭证、记录大小上限。
- 类 RSI：`docs/phase4/rsi_report.md`、`src/p2s/dsl/helpers.py`（8 个纯函数）、
  `docs/phase3/authoring_guide.md` §7。
- 混合资产：`src/p2s/scene/hybrid.py`、`tools/phase4/fetch_hybrid_assets.py`、
  `tools/phase4/hybrid_eval.py`。
- 观测深度：`tools/phase4/perceive_scene_depth.py`（5 场景 MoGe 深度，供帧检查/混合测量复用）。

## 2. 已知限制与遗留

1. **D2 参数找回**：见 `docs/phase4/fit_trust.md`；软目标是否达成以该表为准。
2. **测试集刚体稀缺、感知前端掩码 22/30**（继承 Phase 3）。
3. **五状态 GT 渲染**：`articulation_eval.py` 用 Blender 依 `articulation.json` 的 FK
   重渲染 5 个关节分数；AOR 使用部件顶点 PCA 主轴（24 个真旋转轴置换取最小）近似，
   不是论文的部件坐标系定义，表内注明。
4. **SigLIP-2 / Uni3D 不可用**：按同族 DINOv3 多视角替代并注明。
5. **场景是 fixture 为主且锚定导出未做**：建议 Phase 5 评估 anchored 导出与推拉测试限定。
6. **B8 复现性残余**：拟合浮点非确定性保留记录；回归比较使用 B8 容差。
7. **类 RSI 自动化门禁**：本阶段只做一次离线聚类 + 人工审核 + 回归上线；完整 RSI
   （自动工具演化、双端等价性门禁）未做。
8. **CoACD 性能**：`oe_adhesive_transfer_applicator` 碰撞分解约 25 分钟，建议后续加
   确定性分解预算/缓存。

（具体数字与验收结论待 P10 结果补齐。）
