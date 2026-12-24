# Phase 9 P7 · 判分、v1 口径核对与清洁审计（F7）

- 官方判分复评：`configs/judge_official.yaml` → `tools/phase9/run_official_judge.py` →
  `runs_p9/p7/official_judge_summary.json`（watchdog `p9-p7-judge`，120.2s）。
- DINOv3 权重：`docs/phase9/dinov3_weights.json`（`tools/phase9/pin_dinov3.py`）。
- v1 社区口径核对：`runs_p9/p7/v1_community_check.json`。
- 清洁审计：`tools/phase9/clean_render_audit.py` →
  `runs_p9/p7/clean_render_audit_{p2,p4}.json`（及 `runs_p9/p4/clean_render_audit.json`）。

## 1. 官方判分器复评（F7①；终审 2026-12-24 改判未达）

- CP0 2026-12-23 批准官方判分器访问许可；按 Phase 8 决定判分器选型仍为
  **gpt-6-luna**（E.3.3 提示词原文沿用 `configs/judge.yaml`；640px/32 图/16 固定
  view 对；repeats=3 取场景均值再 9 场景等权）。
- **终审裁定（p2s_design 2026-12-24）**：实际复评用的 gpt-6-luna 与重建 Scene
  Coordinator 同源，是自评判分器，**不构成「GPT-6 Astra 或等价物官方判分器复评」**；
  Astra/等价物未实际获得。按 F7① 两态原文，**F7① 判未达（硬）如实**；②③④ 均过，
  **F7 整体未达（硬）**。例外通道：若用户明示接受 gpt-6-luna 为官方等价判分器，
  可由用户改判 F7①=过（`configs/gate_p9.yaml:F7.official_judge.user_accepts_gpt6luna_as_official_equivalent=true`）；
  当前未获该明示，按未达执行。
- **Astra 可得性调查记录**：本会话可用模型端点/凭证（ANTHROPIC_BASE_URL 代理）仅
  提供 gpt-6-luna 等已配置模型，无 GPT-6 Astra 或其等价物模型标识/凭证；CP0/Phase 8
  决定明确将判分器选型定为 gpt-6-luna，因此**未尝试从公开/官方渠道获取 Astra**
  （无可用获取途径与授权来源；公开 GPT-6 Astra 评测实现亦未见发布）；如实记录为
  「未获得等价官方判分器」，不是「尝试失败」。双列（自评基线/复评）与自评偏置
  披露保留（合规部分）。
- 对象：P4 清洁 appearance-only 渲染（无 backdrop、无观测烘焙纹理；审计见 §4）。
- 结果（9/9 场景完成复评，无解析错误）：

| 指标 | 官方复评（gpt-6-luna，clean） | Phase 8 清洁基线（gpt-6-luna） | 论文参考 Codex+BlenderMCP | F4④ 软目标 |
| :--- | ---: | ---: | ---: | :--- |
| Complete | **1.000** | 1.000 | 4.22 | 软 ≥2.0 未达 |
| Layout | **1.074** | 1.000 | 4.07 | 未达 |
| Function | **1.037** | 1.000 | 4.70 | 未达 |

- **F7① 硬判据（官方判分器复评）**：**未达（硬）**——仅完成同源自评判分器
  gpt-6-luna 复评 9/9；GPT-6 Astra 或等价物未实际获得。**自评偏置披露**：判分器与
  场景协调器同为 gpt-6-luna（自评偏置，MLLM 仅软参考，不设硬门禁）；双列与偏置
  披露齐备（保留）。F4④ 软目标未达如实。

## 2. DINOv3 权重版本钉死（F7②）

- `vit_base_patch16_dinov3.lvd1689m`；HF 快照 `c6a5fb7d12bbd3cf3b0079253141c3332aaed7da`；
  `model.safetensors` SHA-256 `1f9ed8a2378d65e24bb710ba522ac9fa7be4e036d7aefb4384ce022833926332`
  （342,579,728 bytes）；代码默认名一致；Phase 8 基线与此同一缓存单快照
  （`consistency_verified=true`）。**一致，无需重测基线**；F7② 过。

## 3. v1 P-Pen 社区口径核对（F7③）

- 溯源方法：本地 PDF 文本检索（arXiv:2610.27690 v1/v2）+ 论文公开代码仓
  `https://github.com/NeoWorldProject/NeoWorldStudio`（GitHub API tree HEAD：
  LICENSE/README.md/README_zh-CN.md，共 3 文件，无评估代码）+ 正文关键词检索。
- 结论：v1 仅在 scene metrics 一句定义「reconstructed articulated objects whose
  constituent parts intersect」，**未给阈值/epsilon、状态集或分母细则**，公开仓库无
  评估实现；v2 Appendix E.6 只给对象级 PartNet-Mobility 实体相交定义
  （manifold3d 双精度，d=2V/(AD)>0.005），v2 Table 4 无 P-Pen 列。社区无官方数值
  口径可依赖；我们的 v1 变体（delivered objects with links 分母、rest 状态、
  `V>1e-12 m³` 显式 epsilon）继续披露，仅用于 full−w/o_both delta 方向/幅度对照。
- 记录 `runs_p9/p7/v1_community_check.json:recorded=true`；F7③ 过。

## 4. 清洁审计（F7④，几何+纹理双检）

`clean_render_audit.py` 检查：scene.xml 无 `backdrop` 字样/资产、无纹理文件或 MTL
`map_Kd`（除显式 procedural 声明）、无观测烘焙 manifest（atlas/observed pixels）。

| 审计根 | 场景数 | geometry_clean | texture_clean | 结论 |
| :--- | ---: | :---: | :---: | :---: |
| `runs_p9/p4`（清洁外观终评渲染） | 9 | true | true | **通过** |
| `runs_p9/p2`（联合修复终评渲染） | 9 | true | true | **通过** |

- P1/P3 基座几何运行无纹理/背景层（`appearance_params.json` 由 P4 生成）；
  `p8_backdrop` 未出现；F7④ **过**。
- 清理：所有硬判据渲染均来自清洁 P4/P2/P1/P3 运行，无观测回贴（几何面片与纹理资产
  双检通过）。

## 5. F7 汇总

| 判据 | 结果 | 判定 |
| :--- | :--- | :--- |
| ① 官方判分器（Astra/等价物）复评 | 未获得等价官方判分器；仅同源 gpt-6-luna 自评 9/9（C/L/F 1.000/1.074/1.037，双列+偏置披露合规保留） | **未达（硬）** |
| ② DINOv3 权重版本钉死与基线一致性 | 一致（同一 sha256/快照） | **过（硬）** |
| ③ v1 P-Pen 社区口径核对记录 | 已记录（无官方数值口径） | **过** |
| ④ 清洁审计（几何+纹理双检） | p2/p4 均通过 | **过（硬）** |

**F7 整体（硬）判定：未达**（①官方等价判分器未达；②③④ 过；MLLM 软目标未达如实披露；
双列与自评偏置披露合规保留；用户终审维持 F7① 未达，见 §1）。
