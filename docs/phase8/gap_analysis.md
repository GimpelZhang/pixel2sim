# Phase 8 P4：论文对照表与差距分析（F5）

- 完成日期：2026-12-23；数据根 `runs_p8/p3/`（四臂）与 `runs_p8/p4/paper_compare.json`；
  终表 `docs/phase8/paper_table.md`；协议对齐矩阵 `docs/phase8/protocol.md` §2。
- 论文数字来源：arXiv:2610.27690 **v2** Table 4（同设定协议）；编号来源见
  `docs/phase8/provenance.md`（0.7644/45.41%/0.67% 为 v1 Table 5 旧协议，仅 delta 对照）。

## 1. 三列对照（行对应与可比性标注）

| 论文 v2 Table 4 行 | 标注 | 我方对应 | Obj@25% 论文/我方 | Pair@10cm 论文/我方 | OCD cm 论文/我方 | DINOv3 论文/我方 | Closed% 论文/我方 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| neoworld3_full | 可比行（协议对齐，残余偏离见 §4） | full | 0.685 / 0.144 | 0.284 / 0.0038 | 15.6 / 84.78 | 0.863 / 0.565 | 100.0 / 100.0 |
| neoworld3_wo_fitting | 可比行（构念对齐：跳 optimizer.fit） | w_o_fitting | 0.640 / 0.122 | 0.233 / 0.0038 | 19.4 / 89.94 | 0.832 / 0.576 | 100.0 / 100.0 |
| neoworld3_wo_repair | 可比行（E.7：仅关导出期水密修复） | w_o_repair | 0.685 / 0.133 | 0.284 / 0.0038 | 15.6 / 88.86 | 0.863 / 0.567 | 77.9 / 100.0 |
| codex_blendermcp | 类比行/构念差异（外部 Codex+BlenderMCP ≠ 我方分层协调器 w/o both） | w_o_both | 0.197 / 0.122 | 0.005 / 0.0038 | 56.9 / 89.94 | 0.761 / 0.576 | 99.9 / 100.0 |
| neoworld3_single_agent / codex_neomcp / codex / direct_gpt / viga | **未复现**（无单 agent 与外部基线臂） | — | — | — | — | — | — |
| E.6 对象级穿透（PartNet-Mobility-77） | **未复现**（仅实现测量口径） | — | — | — | — | — | — |
| Table 5 真机 Real-Sim-Real | **范围外** | — | — | — | — | — | — |

- 论文值与我方值均保留原样，未做任何阈值/口径修改；下方差距为真实域数字。
- **v1 口径 P-Pen delta 行**：v1 Table 5 NeoWorld-3 w/ BlenderMCP→full 45.41→0.67
  （−44.74 pp，旧协议/旧定义，绝对值不可比）；我方四臂 v1 口径（对象级部件自交
  V>1e-12 m³）w/o both→full = 47.78→48.89（**+1.11 pp**，方向相反/幅度远小）。
- **MLLM 三分**（gpt-6-luna 自评判分，软目标）：见 `paper_table.md` 与 §5。

## 2. 差距分解五项（每条给证据）

### 2.1 测量（Measurement）— 首要因子

- 证据：`objects/*/facts.json` 中 **57–80%** 对象为 `depth_region_cluster`
  （`confidence.kind=low`，SAM3 多视图关联失败后由主机深度区域 fallback 兜底）。
  例如 layout03 7/10、layout05 8/10、layout09 8/10。高置信多视图关联仅 1–4 个/场景。
- 影响：fallback 盒中心与尺寸粗略、不同对象共享同一中心 x/y（见
  `p5_refine_ledger.json` flagged 记录），直接导致 Obj@25% 0.0–0.3 与 Pair@10cm ≈0；
  同时是穿透（P-Pen 6.8–52.7%）与 OCD 84.8 cm 的主因。
- 与论文差异：论文 A.2.1 用 SAM 3 掩码+2 cm 网格雕刻，多视图关联失败对象标
  `untrusted` 并在 object tree 多轮修复中重测；本栈单遍 82 calls、无独立 critic，
  失败后只能深度区域兜底。

> **勘正注记（只读，2026-12-24）**：上述 fallback 根因经 Phase 9 P1 回执核查更正为
> 并发进程 CUDA 缓存致 SAM3 worker OOM（非多视图关联算法失败）；Phase 8 数字/判定
> 不回改，详见 `docs/corrections/2026-12-24-gap-analysis-oom-attribution.md`。

### 2.2 摆位（Placement）

- 证据：full 臂 OCD 均值 84.78 cm（各场景 20.9–157.5 cm），Obj@25% 0.144、
  Pair@10cm 0.0038；w/o fitting 89.94 cm（拟合仅带来 ~5 cm 改善）。
- 原因：测量中心误差（fallback 对象共享中心）、估计相机→GT 帧 Umeyama 映射后残余
  尺度/旋转（相机误差中位 0.35–1.51°、平移 0.018–0.058 m，见 §4）、以及缺
  copy-pose/邻接约束优化（本栈 fit 的 `pose_base_xy` 仅将初值置于目标中心）。
- 论文 full 15.6 cm 说明其 object tree 多轮修复/拟合显著压低了摆位误差。

### 2.3 几何（Geometry / Closed）

- 证据：Closed 主口径（交付网格面积加权）四臂 **100%**（无退化/非水密交付网格），
  但**覆盖惩罚次口径**仅 32.8–77.2%（均值 52.5%）：表明交付网格虽闭合但
  **大量 GT 物体/表面积未被覆盖**（未匹配 GT 以 GT 盒面积计入缺失，见
  `evaluation/metrics_full.json:closed.coverage_penalty`）。layout02 覆盖 73.6% 最高，
  layout07 32.8% 最低。
- 解释：主口径 100% 不等于几何重建好；论文 Closed 主口径分母同为已交付网格，
  但论文交付覆盖接近完整（full 100%，w/o repair 77.9% 反映其导出水密修复确实
  修复了大量网格）。我方 w/o repair 也 100%，说明我方导出期修复几乎未触发，
  四臂在该指标无区分度。
- 与论文差异：导出格式 MJCF+OBJ（论文 Blender+GLB/USD）；我方视觉网格默认由
  trimesh 生成水密体，几何细节（柜门/把手/水槽盆）缺失。

### 2.4 外观（Appearance）

- 证据：P3 full Scene DINOv3 均值 0.565（0.519–0.614），显著低于论文 0.863；
  **清洁口径 appearance-only**（材质/灯光，无背景层）final 0.585（0.523–0.654，
  增益 +0.020）——**未达 F7 门槛**（≥0.65 且 +0.10）。含观测回贴背景层的
  0.938/0.945 为近循环构造性视觉上限，不可作为视觉保真/论文可比证据（终审裁定）。
- 原因：P3 仅几何网格无材质/纹理/灯光，渲染暗灰无背景；P6 外观导出补材质/灯光
  （清洁但仅 +0.020），合成域边界清洁口径 lighting（0.722/0.122 未达）与 material
  （ΔE 41.62 未达）亦显示配色/灯光尚不能匹配观测；仅 domain 通过（0.311/0.157）。
  论文材质由重建管线导出，我方外观后处理与观测域仍有真实差距。

### 2.5 穿透（Penetration）

- 证据：P3 full 论文口径 P-Pen（对计数）中位 25.0%、均值 27.17%，各场景
  5.6–52.7%；legacy `ppen_percent` 与 manifold3d 对象级均显示穿透集中于 fallback
  对象与大致量柜体。P5 诚实修复（仅信任区间内平移，不自绝对象）后见
  `docs/phase8/penetration_placement_convergence.md`。
- 与论文差异：E.6 对象级 PartNet-Mobility-77 未复现；场景级 P-Pen 为我方按 E.6
  定义适配，论文场景表无对应列（见 provenance）。论文 v1 45.41→0.67 归因于整套
  BlenderMCP 工具（旧协议），不可直接对比。

## 3. 消融解读（受控但区分度有限）

- `w/o fitting` 与 `w/o both` 相同（拟合无有效差异）：Obj@25% 0.144→0.122、
  OCD 84.78→89.94 cm；说明在单遍低预算管线中拟合的贡献有限且被测量误差淹没。
- `w/o repair` 与 full 几乎相同（Closed 100% vs 100%；P-Pen 中位同为 25%）：
  导出期水密修复触发极少，论文 E.7 的 w/o repair Closed 77.9% 现象未复现。
- 结论：四臂机械推导满足 F4 硬判据，但本栈当前质量下消融信号弱，属诚实结果。

## 4. 残余偏离与相机估计质量影响（单列）

| 残余偏离 | 量级/证据 | 对各指标可能贡献 |
| :--- | :--- | :--- |
| 编排深度（~82 vs 1,085 calls；1 轮 vs 6 轮 object tree；无独立 critic） | CP2 实际 78–87 calls/场景 | 测量失败对象无法多轮重测/修复；是 Obj/Pair/OCD/P-Pen 差距的主因 |
| 模型不同（gpt-6-luna / mimo-v2.6-pro / gpt-6-luna 判分自评） | 用户指定配置 | 规划粒度、代码质量、判分偏置；MLLM 仅软目标并披露自评 |
| VGGT-Ω 估计相机误差 | 9 场景：旋转中位 0.35–1.51°（P90 0.68–2.39°）、平移中位 0.018–0.058 m（P90 0.033–0.103 m）、重投影中位 1.8–11.0 px（P90 5.0–16.9 px）；详见 `docs/phase8/camera_quality.md` | layout10 重投影 11.0 px、平移 0.058 m 最大，与其低 Obj/高 OCD 一致；估计误差经特征/深度传播到测量盒（~cm–dm 级） |
| MoGe-3 预测深度 + A.5 尺度对齐 | 全局尺度 2.4–4.2、对齐尺度 0.84–1.27 | 深尺度误差影响 fallback 盒尺寸/位置；无 GT 深度可用（协议） |
| SAM3 多视图关联失败 | 57–80% 对象降级 depth-region fallback | 直接压低测量精度 |
| 拟合/导出/分辨率差异 | 512×512 输入 16 视图 vs 论文未细述；MJCF+OBJ vs Blender | 外观（P3 DINO 0.565）与 Closed 覆盖 |

## 5. MLLM 三分（软目标，判分器 gpt-6-luna）

- 实现与单测：`src/p2s/metrics/mllm_score.py`、`configs/judge.yaml`（E.3.3 提示词原文、
  640 px、16 对/32 图、1–7 分、view ID 标注）；`tests/unit/metrics/test_phase8_paper_metrics.py`。
- P3 四臂 9 场景实际判分（`runs_p8/p3/mllm_summary_p3.json`；9 场景×4 臂=36 次判定，每次 32 图/16 对，0 错）：full C=1.00/L=1.11/F=1.11；w/o fitting C=1.11/L=1.22/F=1.00；
  w/o repair C=1.00/L=1.11/F=1.22；w/o both C=1.00/L=1.11/F=1.00（满分 7）。
  判词一致指向「暗灰/无纹理几何+黑背景，GT 的砖墙/木台面/水槽/把手不可辨」——与
  P3 无材质/灯光/背景的渲染事实一致；相对论文 Codex+BlenderMCP 行 4.22/4.07/4.70
  差距巨大，属软目标未达，如实记录。**清洁口径** final appearance-only（无背景层，
  9 场景）：`runs_p8/p7/final_appearance_only/mllm_summary_final.json` →
  **C=1.000 / L=1.000 / F=1.000**（0 错），软目标（≥4.22/4.07/4.70）**未达**。
  含回贴背景层版本 C=4.667/L=5.111/F=4.667 为构造性视觉上限参考（指标循环，
  不可并排、不进判据）。
- 披露：判分器与重建协调器同为 gpt-6-luna（自评偏置）；仅作软参考。

## 6. CP3 呈报

- CP3 已确认（p2s_design 2026-12-23）：F6/F7 目标维持原门槛（不重设）：F6 硬门禁
  P-Pen 中位≤10% 且相对降幅≥50%、穿透对象数≤1 场景≥8/9、OCD 均值降幅≥30%；
  F7 硬门禁 DINOv3≥0.65 且绝对提升 ≥0.10、Closed≥95%；深化编排臂用户拍板暂不跑。
  终审返工（2026-12-23 晚）：F7 因背景层近循环改按 appearance-only 重判 → **未达**
  （DINOv3 0.585、+0.020）；F6 维持未达；未达项如实入终评与交接。
