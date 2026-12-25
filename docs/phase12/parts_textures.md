# Phase 12 P3 · 部件级几何、程序化纹理与覆盖专项（F2）

- 运行根：`/mnt/E/pixel2sim/runs_p12/p3/`（四臂：`baseline`、`parts_only`、
  `textures_only`、`full`；起点 = Phase 11 P2 `full` 清洁外观运行
  `runs_p11/p2/full`）。
- 工具：`tools/phase12/parts_textures_eval.py`（build + eval）；
  模块：`src/p2s/scene/parts_enrich.py`、`src/p2s/dsl/textures.py`；
  修改：`tools/phase9/clean_render_audit.py`（三查断言）；
  单测：`tests/unit/appearance/test_phase12_parts_textures.py`（4 passed）+
  既有清洁审计回归（`test_phase9_fit_materials.py`、`test_phase10_p1_p2.py` 全过）。
- 汇总：`runs_p12/p3/parts_textures_summary.json`、各臂
  `parts_textures_arm_eval.json`；零模型调用、确定性、GT-free 运行期。

## 1. 实现（对应计划 P3 步骤）

1. **RSI 语义部件**（`parts_enrich.enrich_scene_parts`）：按对象运行期类别与自身
   局部 AABB（经 MuJoCo 正解在顶层 body 帧求紧包络），用 `dsl/helpers.py` 既有
   helper（`inset_panel`/`bevel_margin`/`centered_clearance`/`centered_offset`）
   生成视觉-only 盒 geom（group=2、contype=0/conaffinity=0）：
   `panel`（门板/面板）、`door_gap`（深色竖门缝）、`chamfer`（顶前棱边条）、
   `counter_edge`（台面前缘唇条）。所有部件经世界 AABB 校验只保留完全位于对象
   世界 AABB 内的部件（`trimmed_parts` 记录裁剪数），保证摆放预测盒/分配不变
   （实测 `predicted_object_boxes` 变化 0）。实测 9/9 场景共 **199** 个部件。
2. **程序化纹理**（`textures.apply_procedural_textures`）：仅用 MuJoCo `builtin`
   纹理（`gradient`/`checker`，无图像文件）；由拟合逐 geom 基色 + geom 名确定性
   哈希生成参数（family/rgb1/rgb2/width/height/gridsize/texrepeat），写入
   `appearance_params.json::procedural_textures`（`provenance:
   procedural_from_params` + 参数）。无观测图像输入、无观测哈希。
3. **清洁审计三查升级**（`clean_render_audit.audit_run`）：新增
   `texture_source_assertions`：
   - `no_image_file_assets`：无 `<texture file>`、无 MTL `map_Kd`、`scene/` 与
     `assets/` 下无图像文件；
   - `no_observation_hashes`：appearance 参数/清单无 64-hex 摘要、无观测采样键；
   - `procedural_param_source_recorded`：每个被材质引用的 `<texture>` 必须是
     builtin 且其参数/来源记录在 `procedural_textures`。
   三查任一失败 → `texture_clean=false`；`texture_clean` 同时保留原双检语义。
4. **覆盖专项**（P3 步骤 4，F2④ 归属）：固定分母覆盖口径沿用 Phase 10/11，
   **计入规则**：附着于对象的 RSI 部件几何（闭合盒）表面积计入该对象已交付闭合
   面积；每 GT 元素仍以 `min(已交付面积, GT 面积需求)` 封顶（部件不能把单元素覆盖
   推过 GT 需求）；结构项不变；禁止 delivered 面积加权口径。汇总与逐场景结果同时
   报告「含部件 / 不含部件」两列（`coverage_rule_disclosure_recorded=true`）。
5. **三因素复归因**：四臂 on/off 对照（baseline=P11 full 继承的 structure
   materials + lighting；parts_only；textures_only；full）。

## 2. 四臂结果（清洁评测，9 场景等权；ΔE 为每场景中位的中位）

实现注记：纹理 rgb1/rgb2 由拟合线性基色转 sRGB（MuJoCo 纹理端点按 sRGB 解码；
材质 rgba 置中性白 1,1,1，避免纹理-材质二次相乘）——修复前 ΔE 34.87；修复后如下。

| 臂 | 清洁 Scene DINOv3 | ΔDINO vs 基线 | 合成 ΔE | ΔE vs 基线 | lighting 全场景过 | 固定分母覆盖（含部件） | 部件场景 |
| :--- | ---: | ---: | ---: | ---: | :---: | ---: | ---: |
| baseline（P11 full） | 0.5848 | — | 29.55 | — | 过 | 46.52%（不含部件=46.52） | 0/9 |
| parts_only | 0.5906 | **+0.0057** | 29.55 | 0.00 | 过 | 47.58%（+1.06pp） | 9/9 |
| textures_only | 0.6048 | **+0.0200** | 30.49 | +0.94 | **未过** | 46.52% | 0/9 |
| **full（交付态）** | **0.6108** | **+0.0260** | **30.28** | **+0.74** | **未过** | **47.58%（+1.06pp）** | **9/9** |

- 清洁审计（full 及其他臂）：9/9 场景 geometry_clean=true、texture_clean=true；
  `texture_source_assertions` 三项全 true（9/9）。
- 覆盖：full 含部件 47.58%，不含部件 46.52%（= 基线），部件贡献 +1.06pp；
  距 60% 仍差 12.42pp（瓶颈仍是对象覆盖/语义分配）。
- 归因：DINOv3 增益主要来自程序化纹理（+0.0200）与 RSI 部件（+0.0057），合计
  +0.0260；程序化纹理使合成 ΔE +0.74 并破坏 lighting 边界全场景通过（4 场景
  rel>0.35，纹理改变亮度/颜色分布）；RSI 部件对 ΔE/lighting 中性。
- **纹理强度甜点扫描（CP1 建议，确定性）**：`textures.py` 增加 strength∈[0,1] 参数
  （对比度线性插值至 0=平坦拟合色），扫 {0.25, 0.5, 0.75}（另诊断性测 strength=0）：

  | strength | Scene DINOv3 | ΔE | lighting 全场景过 | 满足「ΔE≤29.55 且 DINOv3>0.5848」 |
  | ---: | ---: | ---: | :---: | :---: |
  | 0.25 | 0.6081 | 30.09 | 未过 | 否（ΔE 高 0.55） |
  | 0.5 | 0.6113 | 30.12 | 未过 | 否 |
  | 0.75 | 0.6111 | 30.18 | 未过 | 否 |
  | 1.0（full） | 0.6108 | 30.28 | 未过 | — |

  即使最小强度（及强度=0 诊断：layout02 ΔE 38.4/layout06 25.2）ΔE 仍高于 29.55 且
  lighting 不强通过：**不存在满足条件的甜点档**（纹理管线最小色度/采样代价）；按
  CP1 裁定 **full（strength=1.0）为交付态**，取舍（ΔE/lighting 回退 vs DINOv3
  +0.0260）如实入档，双列披露。

## 3. F2 两态判定（不改门槛）

| 判据 | 阈值 | 基线（P11） | Phase 12 P3 full | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① 清洁 Scene DINOv3 | 硬 ≥0.65 | 0.5848 | **0.6108**（+0.0260） | **未达** |
| ② 合成域材质 ΔE | 硬 ≤20 | 29.55 | **30.28** | **未达** |
| ③ RSI 语义部件 | 硬 ≥8/9 场景 | 0/9 | **9/9**（199 部件） | **过** |
| ④ 固定分母覆盖 | 硬 ≥60% | 46.52% | **47.58%**（含部件规则；不含部件 46.52%） | **未达** |
| ⑤ 纹理三查 + 清洁双检 | 硬 9/9 | 双检过 | **9/9 过**（三查全 true） | **过** |

**F2 整体（硬）判定：未达**（DINOv3 0.6108 <0.65、ΔE 30.28 >20、覆盖 47.58% <60%；
部件落盘与纹理纪律断言过）。机制结论：在 P11 程序化原语范式上限≈0.58 之上，部件
几何 + 程序化纹理把 DINOv3 推到 **0.6108**（+0.0260），离 0.65 仍差 0.039；纹理
强度甜点不存在（ΔE 地板 ≈30.1 >29.55 且 lighting 不全过），**纹理-光度取舍**定案；
覆盖率仍由对象覆盖/语义分配主导，部件几何仅贡献 +1.06pp。

## 4. 一致性

- §6 文件：`src/p2s/dsl/textures.py`、`src/p2s/scene/parts_enrich.py` 存在且为
  入口；`tools/phase9/clean_render_audit.py` 已升级三查；
  `tools/phase12/parts_textures_eval.py` 为评估入口。
- 纹理纪律：仅 builtin 程序化纹理（无图像文件资产、无观测哈希、参数来源记录）；强度参数与扫描记录在 `appearance_params.json::procedural_textures[].strength`。既有 Phase 9 单测 `test_clean_render_audit_allows_declared_procedural_texture` 按三查升级更新为「文件纹理资产不再合规（no_image_file_assets=false, texture_clean=false）」。
- 计划偏差：无（CP1 纹理强度扫描按 p2s_design 建议在 P3 收尾前完成并记录）；F2 未达如实；未改阈值/仪器/比较集合。
