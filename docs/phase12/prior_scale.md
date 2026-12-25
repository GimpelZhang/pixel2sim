# Phase 12 P1 · 先验/尺度主桶攻坚（F1 ①–③）

- 运行根：`/mnt/E/pixel2sim/runs_p12/p1/`（主臂 `both`）、`p1_prior_only/`、
  `p1_scale_only/`（因果消融臂）；起点 = Phase 11 终值 `runs_p11/p1`（唯一基线）。
- 工具：`tools/phase12/run_prior_scale.py`、`tools/phase12/prior_scale_eval.py`；
  模块：`src/p2s/measurement/prior_calibration.py`、
  `src/p2s/measurement/scale_refit.py`；零模型调用、确定性、GT-free 运行期
  （GT 仅评估侧读取，未参与任何运行期决策或先验区间校准）。
- 汇总：`runs_p12/p1/prior_scale_summary.json`、`prior_calibration.json`、
  `prior_scale_refine_summary.json`、`placement_summary.json`、
  `placement_residual_post.json`；单测
  `tests/unit/measurement/test_phase12_prior_scale.py`（5 passed）。

## 1. 实现（对应计划 P1 步骤）

1. **先验校准（先验纯度合规）** — `prior_calibration.calibrate_priors`：
   只从「公开规格（`configs/fixture_priors.yaml` 现有 source）/ 无 GT 匹配的跨对象
   测量统计 / 无监督测量分位数」修订区间；9 场景全部非自由件原始（未裁剪）多视图
   证据盒的同类目 q90 统计（每类目 n≥3）用于**仅放宽上界**（上限 4.0 m），公开规格
   下界保留；`gt_used=false`，每条修订记录来源与数值。实测修订类目：
   cabinet（extent 1.20→2.63、height 1.20→1.88，n=15）、counter（height 0.20→2.40，
   n=8）、kitchen island（height 1.20→1.83，n=6）、microwave（extent 0.65→1.20、
   height 0.50→1.10，n=7）、range（extent 1.25→1.62，n=4）、sink（height 0.50→0.86，
   n=7）。
2. **置信加权裁剪** — `constrain_box_confident`：高置信（记录视图数 ≥2 且未标
   untrusted）才按（校准后）先验裁剪；低置信不裁剪（`skipped_low_confidence=true`）。
3. **多视图尺度一致性** — `scale_refit.refit_object_scale`：逐视角 mask+depth 反投影
   （复用 `precision.filtered_view_cloud`）→ 主导视图簇 → 加权中位中心/尺寸共识、
   视图间尺寸相对偏离 `size_consistent`、union/median 中心一致度。无 GT、无观测反馈
   调参。
4. **采纳规则（GT-free，按臂）**：
   - `prior_only`：当前 facts 盒曾被先验裁剪的对象 → 重新按校准先验 + 置信加权裁剪
     原始证据盒（低置信即不裁）；
   - `scale_only`：多视图一致（簇视图 ≥2、中心离散度 ≤0.12 m、union/median 一致度
     ≤0.15 m）→ 采用共识中心/尺寸；
   - `both`（终值）：`scale_only` 触发者用共识盒（经校准先验置信加权约束）＋
     `prior_only` 触发中的低置信对象用未裁剪证据盒。按测得中心差平移 facts/pose
     （保留 fit 朝向与装配方向），重新 integrate。

## 2. 三段残差与 F1 指标（修正仪器 semantic_v2 + Umeyama；9 场景等权）

| 指标 | 基线（P11 终值） | P1 `both` 终值 | 变化 | 判据 | 判定 |
| :--- | ---: | ---: | ---: | :--- | :---: |
| Obj@25% | 0.3333（57 匹配） | **0.3333**（56 匹配） | 0 | 硬 ≥0.42 | **未达** |
| Pair@10cm | 0.0475 | **0.0475** | 0 | （F3） | — |
| OCD | 86.34 cm | **79.83 cm** | −6.51 cm | 硬 ≤55 | **未达** |
| 测量残差份额（plan 公式） | 0.8396 | **0.8235** | −0.0161 | 硬 ≤0.65 | **未达** |
| 测量残差份额（legacy 均值范数） | 0.7868 | 0.7702 | −0.0166 | 披露列 | — |
| 平均测量误差 | 0.9122 m | 0.8262 m | −0.0860 m | 披露列 | — |
| 匹配对象 | 57 / 90 | 56 / 90 | −1 | — | 披露 |

**匹配集合迁移矩阵（P11 P1 → P12 P1）**：丢失 1 个匹配对象
（`robocasa_layout06_style01 / stack_2`，语义分配翻转导致）；无新增。按计划要求
披露：P12 后续同集比较以 P0 冻结 57/58 集为基准；P1 结果的全集列已回退 1 个匹配。
逐场景 Obj/OCD 变化：layout02 0.2→0.3（OCD 82.0→79.1）、layout05 62.4→58.0、
layout06 0.5→0.4（匹配 6→5，OCD 45.9→41.9）、layout09 162.0→115.3、layout07 80.7
持平；其余场景变化 ≤1 cm。

## 3. 因果消融（独立运行，同仪器、9 场景）

| 臂 | Obj@25% | Pair@10cm | OCD (cm) | 份额（plan） | 匹配 | 结论 |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| 基线（P11 P1） | 0.3333 | 0.0475 | 86.34 | 0.8396 | 57 | — |
| `prior_only`（先验校准+置信加权裁剪） | 0.3333 | 0.0475 | **79.76** | 0.8256 | 56 | 主贡献 |
| `scale_only`（多视图尺度/中心共识） | 0.3333 | 0.0475 | 88.03 | 0.8338 | 57 | 份额小正、OCD 略负（−1.7 cm 回退） |
| **`both`（终值）** | **0.3333** | **0.0475** | **79.83** | **0.8235** | **56** | 份额最好；OCD 与 prior_only 相当 |

结论：本阶段先验/尺度路径的改善来自**先验校准 + 低置信不裁剪**（OCD −6.6 cm、
份额 −0.014），多视图尺度共识单独对 Obj/Pair 无增益；`both` 未越过任何 F1 硬门槛
（份额 0.8235 ≫0.65、Obj 0.3333 <0.42、OCD 79.83 >55）。如实记负结果：先验裁剪
位移与实体尺度错配的**误差质量**并未被这些 GT-free 修正显著削减；主桶仍是 GT 合并
实体与语义分配/覆盖问题（与 Phase 11 P1 机制结论一致）。

## 4. 完成判据与一致性

- F1①–③ 两态判定：**均未达**（硬；见 §2），未改阈值/仪器/比较集合。
- 残差前后对照：`prior_scale_summary.json::residual_before_after` + 本文件 §2–§3。
- 因果消融：`causal_ablation`（prior_only / scale_only / both 三臂独立运行）。
- 先验纯度：`prior_purity_sources=[public_spec, cross_object_stats_without_gt_match,
  unsupervised_measurement_quantiles]`，`gt_used=false`（§1.1 + `prior_calibration.json`）。
- F1④ OBB 由 P2 承担（`docs/phase12/obb.md`），F1 终值采用 P1+P2 管道（P2 输出）。
- 一致性清单（对照 `docs/plan_conformance_checklist.md`）：
  - §6 文件：`prior_calibration.py`、`scale_refit.py`、`tools/phase12/prior_scale_eval.py`
    均存在且为入口；`tools/phase12/run_prior_scale.py` 为运行入口。
  - 算法词一致：先验校准=无监督跨对象分位（非 GT 调参）；尺度一致性=多视图共识；
    未声称修复 GT 合并实体。
  - 计划偏差：无（任务步骤①–③全部实现并实测）；F1 未达如实。
