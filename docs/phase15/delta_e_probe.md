# Phase 15 P4 · ΔE 地板有界联合探针（F2，一锤定音）

- 类型：条件项、一次有界探针（P4，纯确定性 GPU 扫掠；**零模型调用**；探针后禁继续调参）。
- 运行根：`/mnt/E/pixel2sim/runs_p15/p4/`（每点评估
  `point_evals/<point_id>.json`；交付臂 `delivered_arm/`；汇总结论
  `joint_probe_summary.json`）。
- 代码：`src/p2s/appearance/joint_semantic_photo.py`（冻结扫掠配置 + 联合目标
  + Pareto 选择 + 上限断言）、`tools/phase15/delta_e_probe_eval.py`（构建/同臂
  评估 + 判定树）、`tools/phase15/clean_render_audit.py`（五查）；单测
  `tests/unit/appearance/test_phase15_joint_semantic_photo.py`（3 passed）。
- 预注册冻结：`configs/gate_p15.yaml::F2.prereg` /
  `sweep_max_points=12`、`per_point_gpu_minutes_max=10`、`model_calls_max=0`、
  `after_probe_no_further_tuning=true`。实测：**扫掠点 12/12 ≤12**；
  **单点 GPU 墙钟最大 5.82 min ≤10 min**；**模型调用 0**；探针后未再调参。

## 1. 探针设计（联合语义-光度目标，≤12 点）

- 起点：Phase 14 `combo` 臂（prior v2 + highfreq 纹理）+ 逐场景光度标定
  （`p2s.appearance.photometric_calib.calibrate_scene`）；每点独立重建并在同一
  臂上测 Scene DINOv3、合成域 ΔE、lighting 边界（同臂三约束，禁跨臂拼数）。
- 10 个冻结参数点（标定迭代数 2–6 / geom 增益界 / light 增益界 / 纹理强度
  0.7–1.3）+ 每场景联合目标 Pareto 选择点 + Phase 14 交付臂参考点 = 12 点。
- 联合目标（确定性）：`J = DINOv3 - 0.01·ΔE + 0.02·1[lighting 全过]`；
  Pareto 选择点按逐场景 `J` 择优拼接为单一交付臂后同臂复测。
- 复现校验：`joint_base_repro`（迭代 3/默认界/强度 1.0）复现 Phase 14 `sweep_it3`：
  DINOv3 0.6585、ΔE 24.3037、lighting 9/9（与 P14 记录 0.6585/24.3037/9 一致）。

## 2. 扫掠前沿（12 点，同臂三约束）

| 点 | DINOv3 | ΔE | lighting 过 | 满足约束数 | 墙钟 (s) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| joint_base_repro（复现 P14 sweep_it3） | 0.6585 | 24.30 | 9/9 | 2 | 135 |
| joint_it4 | 0.6523 | 24.63 | 9/9 | 2 | 163 |
| joint_it6 | 0.6482 | 24.70 | 9/9 | 1 | 224 |
| joint_geom_tight_it3（geom 界 0.55–1.8） | **0.6578** | **23.95** | 9/9 | 2 | 243 |
| joint_geom_wide_it3（geom 界 0.25–3.2） | 0.6491 | 24.45 | 9/9 | 1 | 217 |
| **joint_light_tight_it3（交付臂，light 界 0.7–2.2）** | **0.6587** | **24.30** | **9/9** | **2** | 319 |
| joint_light_wide_it3（light 界 0.4–3.2） | 0.6585 | 24.30 | 9/9 | 2 | 222 |
| joint_bounds_tight_it2 | 0.6551 | 26.72 | 9/9 | 2 | 135 |
| joint_strength07_it3（纹理强度 0.7） | 0.6508 | 24.27 | 9/9 | 2 | 349 |
| joint_strength13_it3（纹理强度 1.3） | 0.6585 | 24.30 | 9/9 | 2 | 231 |
| joint_pareto_selected（逐场景联合目标选择） | 0.6573 | 23.95 | 9/9 | 2 | 283 |
| p14_sweep_it3_ref（P14 交付臂参考） | 0.6585 | 24.30 | 9/9 | 2 | 3 |

- **无任何同臂点同时满足三约束**：全部 12 点 ΔE 最低 **23.95**（>20，仍差 3.95），
  没有 ΔE ≤20 的点；DINOv3 在 1–4 轮/多数参数下保持 ≥0.65，6 轮或极宽界跌破；
  lighting 全部 9/9 过。探针观测最低 ΔE 23.95 与 P14 地板 24.3 构成 ~23.9–24.3
  的 ΔE 地板带（第五天花板固化）。
- **判定树（预注册）**：`decision_tree_branch = floor_established` →
  **ΔE 地板 ~24.3 定案（实测最低 23.95），第五天花板固化，F2 未达如实**；
  探针后未再调参（`after_probe_further_tuning=false`）。
- 交付臂（按预注册前沿规则：满足约束数最多=2，同数取 DINOv3 最高）=
  `joint_light_tight_it3`：同臂 **DINOv3 0.6587（≥0.65 过）、ΔE 24.3037（>20 未达）、
  lighting 9/9 过**；`all_three_constraints_passed_same_arm=false`。

## 3. 清洁审计五查与 RSI（交付臂 9 场景）

- 清洁审计五查 **9/9 过**：`geometry_clean=true`、`texture_clean=true`、四查
  （含 `no_image_file_assets`、`no_observation_hashes`、
  `procedural_param_source_recorded`、`generation_input_whitelist`、
  `param_hash_provenance`）全过；指纹边界第五查
  `fingerprint_features_absent_from_scene_xml/texture_assets/material_params/
  no_fingerprint_hashes_in_render/fifth_check_passed` 全 true。
- RSI：`parts_scenes_with_rsi=9`、交付臂固定分母覆盖 **47.5809%**（= P14 F2 臂
  基线 47.580857%，非回归通过）。

## 4. F2 两态判定（不改门槛）

| 判据 | 阈值 | P14 基线 | Phase 15 探针交付臂 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① 同臂 Scene DINOv3 | 硬 ≥0.65 | 0.6585 | **0.6587**（joint_light_tight_it3） | **过** |
| ② 同臂合成 ΔE | 硬 ≤20 | 24.30 | **24.3037**（探针最低 23.95） | **未达** |
| ③ 同臂 lighting 全场景过 | 硬 9/9 | 9/9 | **9/9** | **过** |
| 判定树分支（预注册） | 硬 | — | **floor_established**（地板 24.3 定案、第五天花板固化） | **F2 未达如实** |
| ④ 清洁审计五查 + RSI/覆盖非回归 | 硬 | 四查 9/9 | **五查 9/9 过；RSI 9 场景；覆盖 47.5809% 非回归** | **过** |
| 探针上限纪律 | 硬 ≤12 点/≤10 min/0 calls | — | **12 点；max 5.82 min；0 calls；探针后未调参** | **过** |

**F2 两态判定：硬未达如实**——一次有界联合扫掠后三约束前沿仍无可达交集（ΔE 地板
~23.9–24.3 >20），第五天花板（程序化纹理+光度标定范式）固化；F2 按判定树 (b) 入档。

## 5. 一致性

- §6 文件：`src/p2s/appearance/joint_semantic_photo.py` 存在且为入口；评估工具
  `tools/phase15/delta_e_probe_eval.py`；单测 3 passed（配置/上限、联合目标与
  约束计数、聚合与 Pareto 选择确定性）。
- 任务纪律：零模型调用；同臂三约束禁跨臂拼数；探针只跑一次有界扫掠后停止调参；
  上限断言在工具内硬检查（超限即失败退出）。
- 偏差披露：探针观测最低 ΔE 23.95（geom_tight / Pareto 点）略低于预注册地板
  24.3，但同臂 DINOv3 仍 ≥0.65 且 lighting 9/9；按判定树仍属「未同时满足三约束」
  → 地板带 23.9–24.3 定案，F2 硬未达。
