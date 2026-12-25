# Phase 13 P3 · 真实域组合拳 v9（F3 第七战）

- 运行根：`/mnt/E/pixel2sim/runs_p13/p3_work/ycb_v9/`（工作流）、
  `runs_p13/p3/`（评估产物）；外观 `runs_p13/p3/appearance_v9/`；边界
  `runs_p13/p3/sim2real_boundary_v9.json`；汇总
  `runs_p13/p3/real_v9_summary.json`、`obb_gate_summary.json`、
  `collision_solve_summary.json`、`plan_spacing_summary.json`、
  `stability_report.json`、`cold_start_plan_summary.json`、`score_report.json`、
  `pre_obb_score.json`、`gate_score.json`。
- 代码：`src/p2s/scene/obb_gate.py`、`src/p2s/scene/collision_solve.py`、
  `src/p2s/agents/plan_spacing.py`、`src/p2s/appearance/real_photometric.py`；
  运行器 `tools/phase13/real_v9_run.py`、评估
  `tools/phase13/real_v9_eval.py`、`tools/phase13/cold_start_plan_eval.py`；
  单测 `tests/unit/scene/test_phase13_obb_gate.py`（7 passed，正例 2 / 负例 2+）、
  `tests/unit/scene/test_phase13_p3.py`（4 passed）。
- 起点：Phase 12 v8 工作跑 `runs_p12/p5_work/ycb_v8`（post-OBB 终态）。零对象重规划
  模型调用（复用 v8 冻结计划缓存）；仅冷启动规划探测 10 receipts（预算备用内）。
  GT-free 运行期；冻结仪器与评估口径沿用 P12；HB = carried reference。

## 1. 执行（P3 步骤 ①–⑦）

1. **pre-OBB 恢复（`restore`）**：撤销 v8 measure 阶段写入的
   `phase12_prior_obb_migration` 位移（facts/fit pose 回退 delta）；重扫描
   （`pre_obb_score.json`）复现 P12 measure 前 C5 **1/5**（000051 通过）。
2. **OBB 信任门控（`obb_gate.py`，硬）**：按 P0 冻结矩阵
   `docs/phase13/obb_gate_matrix.md`（域 `real_ycb`：view_fraction ≥0.5、
   n_views ≥2、center_shift ≤0.05 m、size_relative ≤0.5；否则
   reject_occluded/reject_low_views/reject_center_shift/reject_size_inconsistent
   → 保留 pre-OBB）。从 pre-OBB 状态重新采纳：5 场景 27 候选，
   **采纳 15、拒绝 12**（reject_center_shift 9、reject_size_inconsistent 3；
   已知有害 OBB 例：000051 cleaner_bottle shift 0.775 m 被拒、blue_cleanser_tub
   0.631 m 被拒）；每场景 `scene/obb_gate_log.json`，日志覆盖
   **log_coverage_fraction = 1.0**；门控后重扫 C5 仍 1/5（000051），
   证明负迁移被拦截（相对冻结 0/5 已回收 +1）。
3. **规划间距/堆叠禁忌（`plan_spacing.py`）**：对 v8 冻结计划做确定性治理
   （id 规范化 + 象限平衡 + 同类同区/提示词重叠堆叠合并）；5 场景合并 0、
   残留重复/堆叠新增 **0**（幂等，逐场景 `plan_spacing_report.json`）。
4. **碰撞约束全局优化（`collision_solve.py`）**：对全部自由件做有界 yaw 坐标
   下降（±15° 内 5° 步长）与最小平移向量分离（每轴位移受 trust interval
   `min(max(0.25|v|,0.025),0.5·half)` 约束）；逐场景记录 before/after 碰撞对与
   位移/转角。重扫（`score_report.json`）：C5 由门控后 1/5 → **3/5**
   （000050、000049、000051 通过；000055 ppen 13.3%、000057 6.7% 未过）。
5. **材质/光度标定（`real_photometric.py`）**：`fit_materials_v2.fit_run_v2`
   （fit_iterations=8）+ `apply_materials.fit_scene(..., lighting_gain_mode=
   "balanced", lighting_iterations=6)`；材质先验迁移参数 `prior_weight=0.0`
   （默认不混合，避免类别先验色偏离观测拟合色；接口保留）。边界四维复测
   `sim2real_boundary_v9.json`：scale 0.0194、domain 0.3764、
   **lighting 5/5 all-pass（聚合 0.0682）**、**材质 ΔE 36.95（>28 未达）**。
6. **冷启动规划复跑（证据力，`stability_report.json` / 冻结计划缓存）**：
   - 管线列（缓存 replay）：Jaccard **1.0**、缓存命中率 **1.0**、calls **0**；
   - 冷启动列（缓存关闭，2 次温度 0 规划）：Jaccard **0.469**（逐场景
     0.667/0.333/0.429/0.250/0.667），calls **10 receipts**；
   - 裸 LLM 列强制披露：**0.352（0.25–0.50，P12 实测）**（禁止以管线列替代）；
   - 结论：管线 1.0 仅证缓存确定性；冷启动实测 0.469 显示 LLM 规划方差真实存在。
7. **P1 实体改进迁入**：P1 交付臂（`entity_layer`）几何/放置与 P12 基线相同
   （无迁移差异）；其 containment-refine 臂被护栏回退，故不迁入真实域；如实披露。

## 2. 双基线净增益归因（硬要求）

| 状态 | C5 | 说明 |
| :--- | ---: | :--- |
| P12 冻结基线（v8 OBB 后） | **0/5** | `real_photos_v8_summary.json` |
| P12 pre-OBB 基线（measure 前） | **1/5** | 000051 通过；披露 |
| 本阶段恢复 pre-OBB（restore） | **1/5** | 与 P12 pre-OBB 一致（复现） |
| OBB 门控后（gate） | **1/5** | 负迁移候选被拒；**消除 OBB 负迁移 +1**（0→1） |
| v9 组合拳交付态（+碰撞求解） | **3/5** | 000050/000049/000051；**组合拳净增益 +2**（1→3） |

归因拆分：**消除 OBB 负迁移 = post_gate − frozen_obb = +1**；
**组合拳净增益 = v9 − post_gate = +2**；总计 0→3（阈值 ≥3/5 逐字不动）。
逐场景终值（P-Pen / maxpen / 交互）：

| 场景 | ppen% | maxpen (m) | 交互 | C5 |
| :--- | ---: | ---: | :---: | :---: |
| 000050 | 0.0 | 0.000 | 过 | **是** |
| 000055 | 13.3 | −0.020 | 过 | 否 |
| 000049 | 0.0 | 0.000 | 过 | **是** |
| 000057 | 6.7 | −0.012 | 过 | 否 |
| 000051 | 0.0 | 0.000 | 过 | **是** |

## 3. 边界四维与规划三列

- 可执行率 100%（27/27 物体）；边界：scale 0.0194 过、domain 0.3764 过、
  lighting 聚合 0.0682（逐场景 0.008–0.172）**5/5 all-pass 过**；
  材质 ΔE **36.95**（逐场景 20.51/34.14/36.95/38.40/40.11）>28 **未达**。
- HB 对照：**carried reference**（沿用 P10 HB v1：22/22 可执行、C5 2/5、calls 326；
  仅历史披露，非同期控制；同期重跑须另批 +326）。
- 预算：对象规划 0 calls（复用冻结 v8 计划缓存）；冷启动探测 10 receipts；
  合计 **10 receipts**（典型 332 / 最坏 ≤1,700）；修复轮 0、重跑 0（未触熔断）。

## 4. F3 两态判定（不改门槛）

| 判据 | 阈值 | P12 基线 | Phase 13 v9 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① YCB C5（含双基线净增益归因） | 硬 ≥3/5 | 0/5（pre-OBB 1/5） | **3/5**（elim +1，net +2；归因表齐备） | **过** |
| ② lighting 全场景过 | 硬 | 过 | **5/5 all-pass（0.0682）** | **过** |
| ③ 材质 ΔE | 硬 ≤28 | 35.77 | **36.95** | **未达** |
| ④ 规划三列（管线/冷启动/裸） | 硬：管线 Jaccard≥0.9、重复 0、冷启动+缓存命中率+裸披露 | 管线 1.0 / 裸 0.352 | 管线 **1.0**（命中 1.0、calls 0）；冷启动 **0.469**（calls 10）；裸 **0.352（0.25–0.50）**；重复 0 | **过** |
| ⑤ OBB 信任门控（矩阵+正负例单测+日志 100%） | 硬 | — | 矩阵上线；单测 **7 passed**（正例 2/负例 2+）；候选 27、采纳 15/拒绝 12、覆盖 **1.0** | **过** |

**F3 整体（硬）判定：未达**（① ② ④ ⑤ 过；③ 材质 ΔE 36.95 >28 未达）。
机制结论：**第七战 C5 首次达到 3/5**——OBB 信任门控拦截负迁移（+1）与碰撞约束
全局优化（+2）是有效杠杆；残余未达项为真实域材质 ΔE（颜色/曝光标定仍未把
CIELAB 中位差压到 28 以内；plan 物体集与 yaw/位移变化影响观测-渲染配色）。

## 5. 一致性

- §6 文件：`src/p2s/scene/obb_gate.py`、`src/p2s/scene/collision_solve.py`、
  `src/p2s/agents/plan_spacing.py`、`src/p2s/appearance/real_photometric.py`、
  `tools/phase13/real_v9_run.py`、`tools/phase13/real_v9_eval.py`、
  `tools/phase13/cold_start_plan_eval.py` 存在且为入口；单测 11 passed。
- 计划偏差（如实）：① 复用 v8 冻结计划缓存而非重新规划（0 calls），冷启动规划
  另行实测（10 calls），预算远低于典型 332；② 碰撞求解限 trust interval 平移
  （±2.5cm 级）与 ±15° 有界 yaw；③ 材质先验迁移 prior_weight=0（未启用混合）；
  ④ P1 实体层无净迁移（护栏回退）；⑤ 残余未达项：材质 ΔE 未达（硬）。
- 未改阈值/仪器/比较集合；未改 C5 谓词与阈值；冻结判定不追溯改判。
