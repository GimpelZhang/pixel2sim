# Phase 13 P2 · 材质先验与高频程序化（F2）

- 运行根：`/mnt/E/pixel2sim/runs_p13/p2/`（四臂：`baseline`、`prior_only`、
  `highfreq_only`、`combo`；交付臂 `combo`）；数据
  `/mnt/E/pixel2sim/datasets/textures/`（PolyHaven CC0 样本 + `manifest_phase13.json`）。
- 代码：`src/p2s/appearance/texture_prior.py`（公开样本拟合 + 留出验证 + 参数哈希）、
  `src/p2s/dsl/textures_v2.py`（高频 procedure checker + 生成输入白名单 + 参数哈希
  溯源）、`tools/phase13/fetch_texture_dataset.py`、
  `tools/phase13/texture_prior_eval.py`、`tools/phase13/texture_v2_eval.py`；
  单测 `tests/unit/appearance/test_phase13_texture_prior.py`（6 passed）。
- 零模型调用、确定性、GT-free；冻结仪器与评估口径沿用 Phase 12 P3。

## 1. 公开纹理数据集（CP0① 批准）

- 来源：**PolyHaven**（CC0，`https://polyhaven.com/license`），API
  `https://api.polyhaven.com/assets?t=textures`（api_assets_sha256 记录于
  manifest）。确定性选样（按 asset_id 排序）+ 1k diffuse 下载；每类目标 24 张：
  **wood 24、stone 24、fabric 24**（≥20）；manifest sha256
  `99631ec6dd9b06de83f96c53dd772c09b70dedfc8a3de4ae631d42dbb1203f9e`
  （每文件 sha256、source URL、asset page、license）。
- 纹理口径 v2（硬）：公开图**只进拟合器**；进入渲染的是拟合低维统计/程序化参数；
  无公开图像像素、无目标观测图；`target_observation_used=false`。

## 2. 材质先验库（`texture_prior.py`）

- 特征：`mean_rgb`、`contrast`（luma std）、`spectral_slope`、`hf_ratio`、
  `anisotropy`；每类 17 train / 7 holdout（70/30，按 asset_id 排序确定性划分）。
- 拟合参数（每类，含 `seed` 与 canonical `param_hash`）：

  | 类别 | n | contrast | hf_ratio | mean_rgb | param_hash |
  | :--- | ---: | ---: | ---: | :--- | :--- |
  | wood | 24 | 0.031 | 0.451 | [0.55, 0.46, 0.38] | `6d9945b0be6c…` |
  | stone | 24 | 0.084 | 0.341 | [0.48, 0.47, 0.45] | `d92023c3e812…` |
  | fabric | 24 | 0.015 | 0.815 | [0.49, 0.40, 0.39] | `b5fa3121f8ba…` |

  library sha256 `1f66d77cea0b95221c7fa18ca4575cab6c1b0c7d0470c2532723ea578410ab28`。
- **留出验证（如实未达）**：拟合-样本残差中位（transferred params 相对误差均值）：
  wood **0.692**、stone **0.399**、fabric **0.655**，均 > P0 冻结阈值 **0.15**
  → `holdout.passed=false`（F2④ 留出验证未达）。原因：公开纹理类内色彩/对比度/
  频率方差远超 15%，单类低维模型无法预测单个留出样本；未改阈值。
- 交付臂使用证明：`combo` 9 场景 `appearance_params.json::texture_prior_provenance`
  记录 `library_id`、`prior_ids_used`、每纹理 `prior_id`/`param_hash`；
  `delivery_arm_usage_proof.all_records_have_prior_id=true`（usage proof 已记录）。

## 3. 高频程序化纹理（`textures_v2.py`）

- 基于 P12 builtin 管线升级为高频 `checker`（gridsize 由 prior `hf_ratio` 选择
  4/6/8/16；contrast 来自 prior，色端点来自拟合 per-geom 基色，sRGB 端点）；
  生成输入白名单 `{category, fit_params(color_params/contrast/grid), seed}`；
  每条记录含 `param_hash`（= canonical sha256(params)）与 `prior_id`
  （`<category>:<hash16>` 或 `procedural_builtin`）；无图像文件资产、无观测哈希。
- 四臂：
  - `baseline` = P12 full（parts + P12 纹理）；
  - `prior_only` = prior 类别色 + 低频 checker；
  - `highfreq_only` = 拟合色 + 高频 checker（无 prior）；
  - `combo` = 拟合色 + prior contrast/grid + 高频 checker（交付臂）。

## 4. 四臂结果（同臂三约束；9 场景等权；ΔE 为每场景中位的中位）

| 臂 | Scene DINOv3 | ΔDINO vs baseline | 合成 ΔE | ΔE vs baseline | lighting 全场景过 | 覆盖 | 清洁四查 |
| :--- | ---: | ---: | ---: | ---: | :---: | ---: | :---: |
| baseline（P12 full） | 0.6108 | — | 30.28 | — | 未过 | 47.58% | 三查过（旧记录缺 param_hash，四查 n/a） |
| prior_only | 0.6552 | +0.0444 | 32.76 | +2.48 | 未过 | 47.58% | 9/9 过 |
| highfreq_only | **0.6635** | **+0.0527** | 30.27 | −0.01 | 未过 | 47.58% | 9/9 过 |
| **combo（交付臂）** | **0.6605** | **+0.0497** | **30.03** | **−0.25** | **未过** | 47.58% | **9/9 过** |

- 同臂规则：`combo` 单臂给出 ①②③ 三值（0.6605 / 30.03 / lighting 未过）；
  `same_arm_rule_satisfied=true`；`all_three_constraints_passed_same_arm=false`。
- 清洁审计四查（交付臂 9/9）：geometry_clean/texture_clean 全 true；
  `no_image_file_assets`、`no_observation_hashes`、`procedural_param_source_recorded`、
  `generation_input_whitelist`、`param_hash_provenance` 全 true；
  `four_check_passed=true`，pass_scenes=9/9。
- RSI 部件 9/9 与覆盖不回退：parts_scenes_with_rsi=9；覆盖 47.58% = baseline。
- 归因：DINOv3 增益主要来自高频程序化纹理（highfreq_only +0.0527；combo +0.0497）；
  prior 单独（+0.0444）且 ΔE 回退 +2.48（prior 直接改色端点偏离观测拟合色）；combo
  在保留拟合色前提下 ΔE 略降 −0.25；**lighting 全场景通过仍被破坏**（4/9 场景未过：layout02/06/08/10；baseline 亦未过），与 P12「纹理-光度
  取舍」结论一致：builtin checker 高对比引入亮度直方图偏移，单臂未修复。

## 5. F2 两态判定（不改门槛）

| 判据 | 阈值 | P12 基线 | Phase 13 P2 combo | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① 清洁 Scene DINOv3 | 硬 ≥0.65 | 0.6108 | **0.6605** | **过** |
| ② 合成 ΔE | 硬 ≤20 | 30.28 | **30.03** | **未达** |
| ③ 合成域 lighting 全场景过 | 硬 | 未过 | **未过**（逐场景 5/9 过） | **未达** |
| ④ 材质先验库（≥3 类/≥20 样本/hash/留出≤0.15/使用证明） | 硬 | — | 3 类 24/24/24、hash 与使用证明齐备；**留出残差 0.40–0.69 >0.15 未达** | **未达** |
| ⑤ 纹理四查 9/9 + RSI 9/9 + 覆盖不回退 | 硬 | 三查/三查 | **9/9 四查过**；RSI 9/9；覆盖 47.58% 不回退 | **过** |

**F2 整体（硬）判定：未达**（①⑤ 过；②③④ 未达：ΔE 30.03 >20、lighting 未全过、
先验留出验证未达阈值）。机制结论：高频 prior 驱动程序化纹理把 DINOv3 推过 0.65
（+0.0497），但 ΔE 地板仍 ≈30（纹理-光度取舍未解），lighting 修复需要更高阶光度
标定；公开纹理类内方差使 0.15 留出阈值不可达（如实记录，不改阈值）。

## 6. 一致性

- §6 文件：`src/p2s/appearance/texture_prior.py`、`src/p2s/dsl/textures_v2.py`、
  `tools/phase13/texture_prior_eval.py`、`tools/phase13/texture_v2_eval.py` 存在且为
  入口；单测 6 passed。
- 计划偏差：无（P2 步骤 ①–④ 全部实现并实测）；F2 未达如实；未改阈值/仪器/比较集合；
  纹理口径 v2 与四查合规（公开图仅拟合器、无图像文件资产）。
