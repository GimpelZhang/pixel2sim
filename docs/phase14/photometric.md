# Phase 14 P2 · 光度三约束收口（F2）

- 运行根：`/mnt/E/pixel2sim/runs_p14/p2/`（臂：`baseline`、`prior_only`、
  `highfreq_only`、`combo`、`combo_calibrated`；交付臂 `combo_calibrated`）；
  数据 `/mnt/E/pixel2sim/datasets/textures/`（`manifest_phase13.json` + 新增
  `manifest_phase14.json`，PolyHaven CC0，共 wood 48 / stone 48 / fabric 38 样本，
  +62 新增 ≤72 上限，无模型调用；每文件 URL/许可/sha256）。
- 代码：`src/p2s/appearance/texture_prior.py`（v2 exemplar-subclass 拟合与留出
  验证）、`src/p2s/appearance/photometric_calib.py`（逐场景光度标定：逐几何色参
  更新 + 照明增益）、`src/p2s/dsl/textures_v2.py`（v2 先验原型按拟合色参选择）、
  `tools/phase14/fetch_texture_dataset_v14.py`、`tools/phase14/texture_prior_eval.py`、
  `tools/phase14/texture_v2_eval.py`；单测 6 passed（已有）+ 新覆盖。
- 零模型调用、确定性、GT-free；冻结仪器与评估口径沿用 P13；纹理口径 v2 与四查
  审计（`clean_render_audit.audit_run`）。

## 1. 材质先验库拟合质量修正（F2④）

- 数据扩充（CP0 批准可选项）：新增 62 张 PolyHaven CC0 纹理样本（wood +24、
  stone +24、fabric +14；≤72 上限，无模型调用），manifest
  `manifest_phase14.json` 记录每文件来源 URL、许可、bytes、sha256 及 API 资产
  哈希。
- 拟合模型（`texture_prior.py::fit_category_v2`）：v1 单类中位拟合 → v2 **示范
  元子类原型库**（每个训练样本贡献一个公开参数原型 `fit_params + param_hash`；
  运行时与留出验证均只以白名单拟合色参 `color_params.mean_rgb` 最近选择原型，
  无 GT/观测图泄漏）；主拟合 `fit_params/param_hash` 保留兼容，原型列表与选择
  规则齐备。
- 留出验证（70/30 按 asset_id 排序；残差 = 转移参数相对误差均值中位，阈值 P0
  冻结 **0.15** 不改）：

| 类别 | 样本（训练/留出） | 原型数 | v1 主拟合残差中位 | v2 修正残差中位 | 阈值 0.15 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| wood | 48（34/14） | 34 | 0.514 | **0.209** | 未过 |
| stone | 48（34/14） | 34 | 0.352 | **0.225** | 未过 |
| fabric | 38（26/12） | 27 | 0.420 | **0.473** | 未过 |

- 结论：拟合质量修正把 wood/stone 残差大幅压降，但公开纹理类内方差仍使三类别
  留出残差中位 0.209–0.473 >0.15（fabric 高方差离群样本所致），**F2④ 未达如实**；
  不改阈值。参数 schema、param_hash、交付臂使用证明齐备（9 场景
  `texture_prior_provenance.delivery_arm_usage_proof.all_records_have_prior_id=true`）。

## 2. 逐场景光度标定（`photometric_calib.py`）

- 机制：把真实域 balanced lighting 方法迁到合成域——逐场景、逐迭代：
  1. 以估计相机渲染 16 视图 RGB+几何分割，按**每几何**像素中位观测/渲染 RGB 比
     更新程序化纹理端点 `rgb1/rgb2`（及纯材质基色），同步更新
     `appearance_params.procedural_textures.params`、白名单生成输入
     `fit_params.color_params` 与 canonical `param_hash`（纹理口径 v2 不破：
     公开图只进拟合器，渲染输入仅类别/拟合色参/种子等白名单键）；
  2. 在更新色彩后的渲染上以渲染联合掩码中位亮度比计算单场景曝光/环境光增益，
     缩放 headlight ambient/diffuse/specular 与全部方向光（bounds [0.5,3.0]）。
- 5 轮迭代、确定性、零模型调用；逐场景日志
  `scene/photometric_calib_report.json` 与 `appearance_params.photometric_calibration`。
- 效果（combo 未标定 → 标定，9 场景 rel 亮度差/ΔE）：
  layout02 0.847→0.049 / 38.42→25.39；layout03 0.028→0.016 / 11.36→8.77；
  layout04 0.153→0.081 / 35.15→30.71；layout05 0.311→0.044 / 27.53→24.37；
  layout06 0.593→0.139 / 25.12→8.94；layout07 0.187→0.052 / 39.65→33.01；
  layout08 0.805→0.173 / 33.11→21.14；layout09 0.320→0.241 / 30.05→31.94；
  layout10 0.614→0.160 / 25.63→15.35。lighting 逐场景 9/9 全过；ΔE 中位
  30.05→24.37。

## 3. 同臂三约束与四臂归因（冻结仪器，9 场景等权；ΔE 为场景中位的中位）

| 臂 | Scene DINOv3 | ΔE | lighting 场景过 | 覆盖 | 四查 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| baseline（P12 full） | 0.6108 | 30.28 | 5/9 | 47.58% | 否（旧记录缺 param_hash） |
| prior_only | 0.6590 | 32.82 | 8/9 | 47.58% | 9/9 过 |
| highfreq_only | 0.6635 | 30.27 | 5/9 | 47.58% | 9/9 过 |
| combo | 0.6583 | 30.05 | 5/9 | 47.58% | 9/9 过 |
| combo_calibrated（5 轮） | 0.6489 | 24.37 | 9/9 | 47.58% | 9/9 过 |
| **sweep_it3（交付臂）** | **0.6585** | **24.30** | **9/9** | **47.58%** | **9/9 过** |

- 同臂规则：交付臂 `sweep_it3` 单臂给出三值（DINOv3 0.6585 / ΔE 24.30 / lighting
  9/9 过）；`same_arm_rule_satisfied=true`，`all_three_constraints_passed_same_arm=false`。
- **CP1 有界标定强度扫掠（p2s_design 2026-12-27 裁定，零模型调用，一次扫掠后 STOP）**：
  强度 = 光度标定迭代数（0=combo，1/2/3/5）：

| 臂 | 迭代 | DINOv3 | ΔE | lighting 过 | 三约束同臂 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| combo | 0 | 0.6583 | 30.05 | 5/9 | 否 |
| sweep_it1 | 1 | 0.6538 | 27.34 | 9/9 | 否 |
| sweep_it2 | 2 | 0.6572 | 24.50 | 9/9 | 否 |
| **sweep_it3（交付臂）** | 3 | **0.6585** | **24.30** | **9/9** | 否（ΔE 24.30>20） |
| combo_calibrated | 5 | 0.6489 | 24.37 | 9/9 | 否 |

  **前沿结论**：无可达交集点——lighting 9/9 要求标定 ≥1 轮；DINOv3 ≥0.65 在 1–3 轮
  保持（5 轮跌破）；ΔE 地板停在 ~24.3 >20（标定不能把 ΔE 压到 20 以内）；按
  CP1 裁定 STOP 如实入档。交付臂按确定性前沿规则选取：无三约束全过臂时，取
  **满足约束数最多（2/3：DINOv3+lighting）且 DINOv3 最高**的臂（无 GT、无跨臂拼数）。
- 清洁审计四查：9/9 过（geometry/texture clean；`no_image_file_assets`、
  `no_observation_hashes`、`procedural_param_source_recorded`、
  `generation_input_whitelist`、`param_hash_provenance` 全 true）。
- RSI 部件 9/9（`parts_scenes_with_rsi=9`）；覆盖 47.58%（= P13 F2 臂基线
  47.580857%；**注**：gate_p14 的 F2 `baseline_coverage_percent` 冻结为 P1 终值
  47.825%，口径混用已披露，见 §5）。

## 4. F2 两态判定（不改门槛）

| 判据 | 阈值 | P13 基线 | Phase 14 交付臂 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① 清洁 Scene DINOv3 | 硬 ≥0.65 | 0.6605 | **0.6585**（sweep_it3） | **过** |
| ② 合成 ΔE | 硬 ≤20 | 30.03 | **24.30** | **未达** |
| ③ 合成域 lighting 全场景过 | 硬 | 5/9 | **9/9 过** | **过** |
| ④ 材质先验库（留出 ≤0.15 等） | 硬 | 0.40–0.69 | **0.209–0.473**（修正后仍 >0.15）；schema/哈希/使用证明齐备 | **未达** |
| ⑤ 四查 9/9 + RSI 9/9 + 覆盖不回退 | 硬 | 四查/RSI 过 | 四查 9/9、RSI 9/9；覆盖 47.58%（相对 P13 F2 臂 47.58% 不回退；相对冻结基线 47.825% −0.24pp → 非回退项按冻结口径未过，CP1 裁定披露不改） | **未达（口径披露）** |

**F2 整体（硬）判定：未达**（① 过、③ 过；②④ 未达；⑤ 四查/RSI 过但覆盖冻结
口径项未过披露）。机制结论：逐场景光度标定（色参更新+曝光/环境光拟合）把 lighting
5/9→**9/9**、ΔE 30.05→24.30–24.37；有界强度扫掠证明前沿无可达交集——ΔE 地板
~24.3 >20（标定无法压入 20），DINOv3 1–3 轮保持 ≥0.65（交付臂 sweep_it3 0.6585）
但 5 轮跌至 0.6489；公开纹理留出残差修正后仍 0.209–0.473 >0.15。cp1 stop-loss：
一次扫掠后 STOP、不跨臂拼数、不降阈值、如实入档。

## 5. 一致性

- §6 文件：`src/p2s/appearance/photometric_calib.py`、
  `src/p2s/appearance/texture_prior.py`（扩展）、`src/p2s/dsl/textures_v2.py`
  （原型选择）、`tools/phase14/{fetch_texture_dataset_v14,texture_prior_eval,
  texture_v2_eval}.py` 存在且为入口；单测通过。
- 纹理口径 v2：公开 CC0 图只进拟合器（+62 样本清单+哈希）；渲染输入仅白名单
  键（category / fitted color params / seed 等）；无观测图/观测哈希。
- 偏差披露：① 样本扩充实际 +62（≤72）；② 交付臂为 CP1 有界强度扫掠的
  sweep_it3（DINOv3 0.6585 / ΔE 24.30 / lighting 9/9；三约束仍不齐，ΔE>20）；
  ③ gate_p14 F2 覆盖基线字段为 P1 臂 47.825%（47.580857 为 P13 F2 臂基线），
  CP1 裁定保持冻结并披露（改低即放宽）；F2 已因 ②④（及覆盖口径项披露）硬未达。
