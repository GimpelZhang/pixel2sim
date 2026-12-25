# Phase 13 P0 · 纹理四查审计规格（硬，P0 冻结）

冻结日期：2026-12-25。实现：`tools/phase9/clean_render_audit.py`（Phase 13 升级，
保留既有三查并新增第四查与字段）。单测：`tests/unit/metrics/test_phase13_gate.py` +
既有 `test_clean_render_audit*` 回归。

## 1. 纹理口径 v2（用户批准）

- 允许来源：① 程序化参数生成；② 公开纹理数据集拟合出的统计/程序化模型参数
  （公开图**只进拟合器**，像素**不进渲染**）。
- 禁：目标观测图进入纹理管线（任何形式：图像文件资产、观测哈希、观测采样键）。
- 生成输入白名单（硬）：类别（category）/ 拟合色参（fitted color params）/ 种子
  （seed）三者及派生参数，不再有其他输入。

## 2. 四查（每场景逐项，9/9 必须通过）

| 查项 | 字段 | 通过条件 |
| :--- | :--- | :--- |
| ① 几何清洁 `geometry_clean` | 既有检查 | 无外部模型/网格泄漏入运行期；交付几何仅来自程序化重建；审计既有字段全过 |
| ② 纹理清洁 `texture_clean` | 既有双检语义 | 无 `<texture file>` / MTL `map_Kd`；`scene/` 与 `assets/` 无图像文件；无观测哈希；每个被材质引用纹理的参数/来源可追溯 |
| ③ 生成输入白名单 `generation_input_whitelist` | `texture_source_assertions.generation_input_whitelist` | `appearance_params.json::procedural_textures[]` 的输入键 ⊆ `{category, fit_params/color_params, seed, family, strength, rgb1, rgb2, ...derived params}`；且无任意观测路径/采样键；`target_observation_used=false` |
| ④ 参数哈希溯源 `param_hash_provenance` | `texture_source_assertions.param_hash_provenance` | 每条纹理参数含 `param_hash`（参数内容 canonical sha256）与 `prior_id`（拟合库条目哈希或 `procedural_builtin`）；`appearance_params.json::texture_prior_provenance` 记录交付臂使用了哪些先验条目（`delivery_arm_usage_proof`） |

`texture_source_assertions` 汇总字段：

```json
{
  "no_image_file_assets": true,
  "no_observation_hashes": true,
  "procedural_param_source_recorded": true,
  "generation_input_whitelist": true,
  "param_hash_provenance": true,
  "four_check_passed": true
}
```

## 3. 材质先验库 schema（硬）

`/mnt/E/pixel2sim/datasets/textures/`（来源清单 + 文件哈希）与
`runs_p13/p2/texture_prior_library.json`：

```json
{
  "schema_version": "phase13_texture_prior_v1",
  "categories": {
    "wood": {
      "n_samples": 24,
      "sample_manifest": [{"file": "...", "sha256": "...", "source": "ambientCG:<id>", "license": "CC0"}],
      "fit_params": {"mean_rgb": [..], "std_rgb": [..], "contrast": .., "spectral_slope": .., "grid": .., "seed": ..},
      "param_hash": "<canonical sha256 of fit_params>",
      "holdout": {"n_holdout": 6, "residual_median": 0.0, "threshold_max": 0.15, "passed": true}
    },
    "stone": {...},
    "fabric": {...}
  },
  "delivery_arm_usage": {"arm": "...", "prior_ids_used": ["..."], "recorded_in": "appearance_params.json"}
}
```

要求：≥3 类别（wood/stone/fabric）；每类 ≥20 公开样本（清单+哈希）；留出验证（拟合-
样本残差中位 ≤0.15，P0 冻结）；参数 schema + 哈希；交付臂使用证明（参数进入渲染的
记录）。

## 4. 单测规格（P0 冻结）

- `test_texture_audit_four_checks_pass_on_clean_procedural`
- `test_texture_audit_flags_non_whitelisted_generation_input`
- `test_texture_audit_flags_missing_param_hash_provenance`
- `test_texture_audit_still_flags_image_file_asset`
- `test_texture_prior_schema_and_holdout_threshold`
