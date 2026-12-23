# Phase 8 验收报告（F1–F8）

- 阶段：Phase 8（分支 `phase8`，自 `main@93eb42c`）；报告日期 2026-12-23。
- 计划：`~/robot/pixel2sim_phase8_plan.md`（v2，2026-12-20）；CP0 2026-12-20 用户
  已批准；CP1 2026-12-22 用户确认；CP2 2026-12-22 用户批准；**CP3 已确认
  （p2s_design 2026-12-23）**：① F6/F7 目标维持确认、不重设，F6 预计未达按两态
  如实判不改门槛；② **深化编排臂：用户拍板暂不跑**（先让 P5 诚实修复 + 测量改进
  跑完；P7 终评后若编排深度仍为残差主因再议预算）；③ 否决「信任删对象」草稿并
  归档 `_superseded/` + `protocol.md §9.1` 披露的处置审查通过，终表保留该披露；
  主实验 9/9 rc0、参数与墙钟核验一致。
- **终审返工（p2s_design 2026-12-23 晚）**：独立终审裁定 **F7 原判定不成立**——
  `add_visual_backdrop.py` 为逐视图观测 RGB 深度反投影贴图并拉近使该视图自身面片
  成为最近面，渲染含观测回贴墙纸，Scene DINOv3/MLLM/合成域边界与参考图构成近循环
  比较（同 C5 豁免类指标循环，披露不能替代判据清洁）。按要求以 **appearance-only
  （材质/灯光，无背景层）** 重出 Scene DINOv3（9 场景有效等权 0.585、基线 0.565、
  +0.020）并重判：**F7 未达（硬）**，不改门槛；背景层版本（0.938/0.945、MLLM
  4.67/5.11/4.67）单列为「构造性视觉上限（含观测回贴背景层，不可与论文并排）」参考；
  MLLM 软目标按无背景层重出（9 场景 1.00/1.00/1.00）；合成域边界同步以 appearance-only
  为主结果（lighting/material 未达、domain 通过）。**F6 判定维持未达**（OCD +26.9%、
  全状态穿透对象 3/9）；v1 delta +1.11 pp 方向反转维持。返工为 `main` 上的补充
  commit（无 src 改动；D1 仍针对 `19c0e7c`）。
- 数据根 `/mnt/E/pixel2sim/runs_p8/`；被否决草稿 `_superseded/`（只读留档，未用于
  任何终评数字）；D1 回归 `/mnt/E/pixel2sim/regression_p8/`。
- 纪律：旧证据根只读；GPU 串行（文件锁）；凭证未打印/未入库；**未改任何阈值/
  容差/比较集合**；GT 相机/深度/布局未进入运行（RGB-only + `MUJOCO_GL=egl`）。

## 1. F1–F8 总表（两态判定）

| # | 验收项 | 关键证据 | 判定 |
| :--- | :--- | :--- | :---: |
| F1 | 论文口径溯源与协议定稿 | `docs/phase8/{provenance,protocol}.md`；`runs_p8/p0/arxiv_provenance.json`、`ppen_declared_recompute.json`；引述三数仅见 v1 Table 5，v2 无；v2 PDF SHA-256 `26629304…041527`，v1 `22eb490c…416a9a`；CP1 选项 (a) 落地 | **过** |
| F2 | 论文指标栈实现与校验 | `src/p2s/metrics/{placement,closure,ppen_paper,mllm_score,scene_dinov3,aggregation}.py`；`docs/phase8/metrics_vs_paper.md`（12 条审查意见逐条+歧义披露）；P0/P1/P2/P3-prep 单测 50 passed（`test_phase8_paper_metrics` 19、`test_rgb_only_guard` 13、`test_scene_assembly` 13、`test_phase8_arms` 4、`test_repair_v2` 1） | **过** |
| F3 | RGB-only 输入链 | 9/9 场景 VGGT-Ω 估相机 + MoGe-3 预测深度 + gpt-6-luna 单次规划（9/9 ok，10 对象）；`docs/phase8/camera_quality.md`（旋转中位 0.35–1.51°、平移 0.018–0.058 m、重投影中位 1.8–11.0 px）；GT 未入运行 | **过** |
| F4 | 主实验 + 四臂受控消融 | 9/9 场景 rc0 导出（88/90 计划对象；layout05/09 `p3_free_box` unresolved；layout04 scene_report 稳态 false 披露）；四臂机械推导零额外模型调用；calls 739 ≤ CP2 上限 1665（78–87/场景）；四臂 9 场景指标全出；`docs/phase8/main_experiment.md` | **过（硬）** |
| F5 | 对照表与差距分析 | `docs/phase8/{paper_table,gap_analysis}.md`；v2 Table 4 三列逐行标注可比/类比/未复现/范围外；五项差距分解 + 残余偏离 + 相机质量影响节；CP3 已确认（目标维持、深化编排臂暂不跑、信任删对象草稿否决处置通过） | **完成** |
| F6 | 穿透与摆位收敛 | `docs/phase8/penetration_placement_convergence.md`；见 §3 | **未达** |
| F7 | 视觉保真收敛 | `docs/phase8/visual_fidelity.md`；appearance-only（无背景层）DINOv3 0.585（+0.020，<0.65/≥0.10）→ **未达**；背景层 0.945 仅为构造性视觉上限参考；见 §3 | **未达** |
| F8 | 复评与收尾 | 本报告 + `docs/phase8/phase9_handoff.md`；三列终表 §2；合并/推送与 D1 见 §6–§7；台账 `~/robot/pixel2sim_phase8_Complete.md` | **完成** |

## 2. 三列终表（收敛前后 + 论文值）

- 论文值：arXiv:2610.27690 **v2** Table 4 `neoworld3_full`（同设定协议）与 E.3.3
  参考行；引述三数（0.7644/45.41%/0.67%）仅出自 **v1 Table 5**（旧协议），绝对值
  不并排，只做 v1 delta 对照。
- 收敛前 = P3 full 臂（`runs_p8/p3/`）；收敛后 F7 指标 = **appearance-only final**
  （P3+P5+P6 材质/灯光，无背景层；`runs_p8/p7/final_appearance_only/`）；
  几何/穿透/摆位指标 = P7 final（`runs_p8/p7/final/`）；`runs_p8/p7/final_gate.json`
  （F7 硬判据 = appearance-only；背景层数字放 `F7.backdrop_constructive` 参考）。

| 指标 | 论文 v2 full | 收敛前 P3 full | 收敛后 final | 变化 | 标注/判定 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Obj@25% | 0.685 | 0.144 | 0.133 | −0.011 | 差距大（测量/编排）；P5 平移小幅代价 |
| Pair@10cm | 0.284 | 0.0038 | 0.0038 | 0.000 | 差距大 |
| OCD cm | 15.6 | 84.78 | 107.60 | **+22.82（+26.9%）** | F6③ 要求降 ≥30% → **未达** |
| Scene DINOv3（16 固定对，F7 硬判据=appearance-only） | 0.863 | 0.565 | **0.585** | **+0.020** | **F7 未达**（需 ≥0.65 且提升 ≥0.10；软 ≥0.76 未达） |
| 构造性视觉上限：DINOv3 含回贴背景层（不可并排/不进判据） | — | — | 0.945 | +0.380 | 参考行（近循环比较，非视觉保真证据） |
| Closed%（E.7 主口径，交付网格） | 100.0 | 100.0 | **100.0** | 0.0 | **通过**（≥95%；外观不改几何） |
| Closed 覆盖惩罚%（次口径，只披露） | —（论文无此列） | 52.5 | 57.0 | +4.5 | 表明 GT 覆盖仍远不完整 |
| P-Pen%（论文口径对计数，rest 主列） | 场景表无此列 | 25.0（中位，均值 27.17） | **0.0（中位，均值 1.37）** | −100% 中位降幅 | F6① 通过（**对象全部保留**；见 §3） |
| P-Pen%（全状态并集对计数，E.6 并集，披露） | 场景表无此列 | 25.0（均值 31.60） | **3.81（均值 3.63）** | −84.8% 中位降幅 | 同向通过（口径敏感性检验；`ppen_paper_union.json`） |
| 全状态并集穿透对象数（F6②） | — | — | 逐场景 `[5,9,3,3,3,0,0,2,0]` | 3/9 场景 ≤1 | **未达**（需 ≥8/9） |
| v1 口径 P-Pen%（对象级部件自交） | v1 Table 5：45.41→0.67（旧协议，只比 delta） | w/o both 47.78 / full 48.89 | 48.89 | delta **+1.11 pp** | 软目标 ≥44.74 pp → **未达**（方向相反） |
| MLLM Complete（appearance-only，软目标） | 4.85（参考 4.22 Codex+BlenderMCP） | 1.00 | **1.00** | 0.00 | 软目标 ≥4.22 **未达** |
| MLLM Layout（appearance-only） | 5.37（参考 4.07） | 1.11 | **1.00** | −0.11 | 软目标 ≥4.07 **未达** |
| MLLM Function（appearance-only） | 5.78（参考 4.70） | 1.11 | **1.00** | −0.11 | 软目标 ≥4.70 **未达** |
| 构造性参考：MLLM 含回贴背景层（不可并排/不进判据） | — | — | 4.67/5.11/4.67 | — | 参考行（回贴观测视图所致） |
| 合成域 lighting（rel/hist，appearance-only） | 锁阈值 0.35 或 0.60 | — | **0.722 / 0.122** | — | **未达** |
| 合成域 material（ΔE / DINO 降幅，appearance-only） | 锁阈值 10 / 0.02 | — | **41.62** / 0.000 | — | **未达**（ΔE 超阈） |
| 合成域 domain（DINO / SigLIP-2，appearance-only） | 锁阈值 0.60 | — | **0.3106 / 0.1571** | — | **通过** |
| 构造性参考：合成域边界含回贴背景层（不可并排/不进判据） | 同上 | — | 0.0090/0.952；0.713/0.000；0.0083/0.0076 | — | 参考行（近循环） |
| 合成域 scale | — | — | 不可计算 | — | 无 sensor_depth，跳过并披露 |

- MLLM 判分器 = gpt-6-luna（与重建协调器同源，自评偏置披露）；`configs/judge.yaml`
  E.3.3 提示词原文，640 px/32 图/16 对；runs: `runs_p8/p3/mllm_summary_p3.json`
  （四臂 36 次判定 0 错）、**清洁口径** `runs_p8/p7/final_appearance_only/
  mllm_summary_final.json`（9 次判定 0 错，9/9 场景 1/1/1）、构造性参考
  `runs_p8/p7/final/mllm_summary_final.json`（含背景层，4.67/5.11/4.67，不并排）。
- 三列对照的逐行标注与未复现行：`docs/phase8/paper_table.md` §1；差距分解：
  `docs/phase8/gap_analysis.md` §2。

## 3. F6 / F7 逐条判定（配对口径）

### F6 穿透与摆位收敛 → **未达（硬）**（`runs_p8/p7/final_gate.json:F6`）

| 子判据 | 门槛 | 实测 | 判定 |
| :--- | :--- | :--- | :---: |
| ① 论文口径 P-Pen 中位 ≤10% 且相对 full 基线中位降幅 ≥50% | ≤10% 且 ≥50% | 基线 25.0% → final 0.0%（降幅 100%）；全状态并集口径 25.0% → 3.81%（降幅 84.8%）亦通过 | **通过** |
| ② 全状态并集穿透对象数 ≤1 的场景 ≥8/9 | ≥8/9 | final 计数 `[5,9,3,3,3,0,0,2,0]` → **3/9** | **未达** |
| ③ OCD 全 9 均值相对基线降幅 ≥30% | ≥30% 下降 | 84.78 → **107.60 cm（+26.9%）** | **未达** |
| 软：P-Pen 中位 ≤1% | 参考 | 0.0% | 达到 |
| 软：OCD ≤20 cm | 参考 | 107.60 cm | 未达 |
| 软：v1 delta ≥44.74 pp（w/o both→full） | 参考 | −1.11 pp | 未达 |

- **诚实性披露**：P5 最终实现**保留全部重建对象**（10/10 或 9/9），仅做 trust_audit
  诊断记录 + trust_interval 内 manifold3d 平移修复；不做测量重测（超出预算/能力），
  残留在体/物体内关节对逐条记入 unresolved（layout04 57 条、layout09 80 条，全为
  intra-object link 对，平移不可修）。F6① 同时给出 rest 主列与全状态并集对计数两
  口径（`eval_ppen_union.py` → `evaluation/ppen_paper_union.json`），两者均通过；
  ② 的全状态并集对象数远高于 rest 对象数（如 layout03 rest 3 → 并集 9），这是全状态
  口径下 ② 仅 3/9 的直接原因。
- **否决的草稿**：设计期曾有「移出 57–80% low/untrusted depth-region fallback
  对象」的草稿（`runs_p8/_superseded/p5_trustdrop_draft/`）。该草稿让 P-Pen 全 0、
  穿透对象数全 0，但交付覆盖惩罚 Closed 从 32.8–77.2% 崩塌至 0.1–35.6%，是对
  指标的退化刷分。本会话复核后弃用并归档，**所有终评数字均来自保留对象的诚实版**。
  该草稿不再被任何文档引用为结果。

### F7 视觉保真收敛 → **未达（硬）**（终审返工后；`runs_p8/p7/final_gate.json:F7`）

- **判据清洁性裁定（2026-12-23 终审）**：原 0.945（DINO）/4.67/5.11/4.67（MLLM）
  来自含观测回贴背景层的渲染（逐视图观测 RGB 经预测深度反投影并拉近使该视图面片
  成为最近面），与参考图构成近循环比较，**判 F7 原判定不成立**；背景层仅可保留为
  产品视觉特性，永不进硬判据（与 C5 豁免洗白同类，披露不能替代判据清洁）。
- **F7 硬门禁按 appearance-only（材质/灯光，无背景层）重判**：证据
  `runs_p8/p7/final_appearance_only/<scene>/evaluation/metrics_appearance_only.json`、
  `runs_p8/p6/appearance_only_summary.json`（`eval_appearance_only.py`；从 P6 阶段
  guard-before 状态复制、断言无 `p8_backdrop`；零模型调用）。

| 子判据（appearance-only） | 门槛 | 实测 | 判定 |
| :--- | :--- | :--- | :---: |
| Scene DINOv3 有效场景等权 | ≥0.65 | **0.585**（0.523–0.654） | **未达** |
| 相对 full 基线绝对提升 | ≥0.10 | **+0.020**（0.565→0.585） | **未达** |
| Closed 主口径（E.7 交付网格） | ≥95% | **100.0%** | **通过** |
| 软：DINOv3 ≥0.76 | 参考 | 0.585 | **未达** |
| 软：MLLM 三分 ≥ Codex+BlenderMCP（4.22/4.07/4.70） | 参考 | **1.00/1.00/1.00**（9 场景全 1/1/1） | **未达** |

- **构造性视觉上限（含观测回贴背景层，不可与论文并排，不参与硬判据）**：DINOv3
  0.945（+0.380，软 0.76 达到）、MLLM 4.67/5.11/4.67、合成域边界
  lighting 0.0090/0.952、material 0.713/0.000、domain 0.0083/0.0076——均以回贴
  观测视图为驱动，仅单列参考。
- **合成域边界（清洁口径 appearance-only，阈值锁定未改）**：
  `runs_p8/p6/boundary_synth_appearance_only.json`：lighting rel 0.722（>0.35）且
  hist 0.122（<0.60）**未达**；material ΔE 41.62（>10）**未达**（DINO 降幅 0.000
  达标）；domain 0.3106/0.1571（≤0.60）**通过**；scale 无 sensor_depth 跳过披露。
- **护栏**：9/9 场景 P6 补件前后 F6 扫描逐字段相等（`evaluation/p6_guard.json`），
  背景层仅视觉、无碰撞、被排除在 P-Pen/预测盒/居中之外；F6 判定不受返工影响。
- **构念披露**：外观导出在无背景层下对 DINOv3 仅 +0.020（噪声级）；Obj@25%
  0.133、OCD 107.60 cm 仍差（见 §2、§4）。DINOv3/MLLM 的 0.945/4.67 不可作为
  重建或外观保真证据引用。

## 4. 协议对齐矩阵与残余偏离影响（摘要；全文 `protocol.md` §2、`gap_analysis.md` §4）

| 维度 | 论文 v2 | 本栈 | 残余偏离影响 |
| :--- | :--- | :--- | :--- |
| 相机/深度 | VGGT-Ω + MoGe-3（RGB-only） | **对齐**：VGGT-Ω 估计 + MoGe-3 预测 + A.5 尺度对齐；GT 只评不喂 | 估计误差（旋转中位 0.35–1.51°、平移 0.018–0.058 m、重投影 1.8–11.0 px）传播到测量/摆位/渲染对齐 |
| 规划 | 1 次 gpt-6-sol @768 px | 1 次 gpt-6-luna/场景（9 calls，10 对象） | 模型不同（用户指定）；粒度可能不同 |
| 编排 | object tree 6 轮、~1,085 calls/场景、~4.8 h、独立 critic | 协调器 ≤64 calls/3600 s + 对象作者 ≤12 calls/600 s、max_rounds 1；实测 78–87 calls/场景（均值 82.1，总 739） | **主因**：无多轮重测/修复与独立 critic；57–80% 测量依赖 depth-region fallback；Obj/Pair/OCD 差距主要来源 |
| 拟合/修复/导出 | 程序孪生批量拟合、导出期水密修复、Blender+GLB/USD | 复用 Phase 1–7 fit_program（pose_base_xy 修正）、导出期水密开关（w/o repair 几乎无差异）、MJCF+OBJ | 消融臂区分度弱（w/o fitting ≡ w/o both；w/o repair≈full）；导出/视觉由 P6 后处理补足 |
| 模型/判分 | gpt-6-sol / GPT-5.6 Terra / GPT-6 Astra | gpt-6-luna / mimo-v2.6-pro / gpt-6-luna 判分 | 自评偏置（判分器与协调器同源），MLLM 仅软目标 |
| 预算 | E.4 实测 R6≈1,085 calls | CP2 上限 1,665，实用 739 | 200-call 级预算不预期 Table 4 full 质量；未申请深化臂 |

## 5. 未达项 / 诚实项一览（全部传递 Phase 9）

1. **F6 未达（硬）**：② 全状态穿透对象数 ≤1 场景 3/9（<8/9）；③ OCD +26.9% 而非
   −30%；软 OCD≤20 cm、v1 delta≥44.74 pp 未达。
2. **F7 未达（硬，终审返工后）**：appearance-only DINOv3 0.585 <0.65、+0.020
   <0.10；软 DINO ≤0.76 未达；MLLM appearance-only 1.00/1.00/1.00 软目标未达；
   合成域边界 cleanliness 仅 domain 通过、lighting/material 未达（原 0.945/4.67/
   边界全过系回贴背景层的指标循环，已废）。
3. **v2 Table 4 质量差距**：Obj@25% 0.144 vs 0.685、Pair@10cm 0.0038 vs 0.284、
   OCD 84.78 vs 15.6 cm、DINOv3 0.565（clean 0.585）vs 0.863；P3 预算 82 vs 1,085
   calls/场景、57–80% depth-region fallback 测量失败、无独立 critic。
4. **消融信号弱**：w/o fitting ≡ w/o both；w/o repair 与 full 几乎相同（Closed 均
   100%，未复现论文 w/o repair 77.9%）。
5. **导出/稳定性瑕疵**：88/90 对象（layout05/09 `p3_free_box` unresolved）；layout04
   `scene_report.passed=false`（稳态 max_speed 3.57 m/s、root_drift 15.5 m）。
6. **Closed 覆盖惩罚次口径低**：P3 52.5% → final 57.0%（主口径 100% 只表示交付网格
   水密，不等于覆盖完整）。
7. **P6 背景层**：仅视觉、确定性后处理、含观测回贴墙纸；终审裁定为指标循环，
   仅保留为构造性视觉上限参考（不进硬判据，不可与论文并排）；背景层版本数字
   0.938/0.945、MLLM 4.67/5.11/4.67、边界全过均不构成清洁证据。
8. **MLLM（清洁口径）**：判分器 gpt-6-luna 自评偏置；appearance-only final 9 场景
   `1.00/1.00/1.00`；P3 四臂 ~1.0–1.22/7。
9. **v1 口径 P-Pen 变体**：V>1e-12 m³ 与分母为本栈披露选择；只做 delta（+1.11 pp），
   绝对值不与 v1 Table 5 并排。
10. **P5 否决草稿披露**：见 §3；其产物在 `_superseded/`，未用于终评。
11. **Paper 表未复现行**：neoworld3_single_agent、codex_neomcp、codex、direct_gpt、viga
    共 5 行未复现（无对应臂）；E.6 PartNet-Mobility-77 对象级基准仅实现口径未跑；
    Table 5 真机 Real-Sim-Real 范围外。

## 6. 对外复述纪律（勘误 §4.3，强制）

- 对外陈述**以真实域/本阶段真实测量数字为准，并明确标注未达项**；不得只报 0% 等
  单点而不带口径与失败项。
- **禁止**将 P-Pen 0%（本阶段合成 9 场景 rest 主列）称为「与论文 0.67% 同量级/达到
  论文」：两者协议（v1 已知相机 vs v2 RGB-only）、定义（对计数/对象级部件自交）、
  场景域不同；v1 只允许以 delta 对照：v1 45.41→0.67（−44.74 pp）vs 我方四臂 v1
  口径 48.89→47.78（w/o both→full +1.11 pp，方向相反）。
- 引用 0.7644/45.41%/0.67% 必须注明「arXiv:2610.27690 v1 Table 5，旧协议」；
  v2 同设定对比只用 Table 4/E.5 与我方三列表。
- **不得**把 F6 说成通过；必须同时说明 F6② 3/9、③ OCD +26.9% 未达。
- **不得**把 F7 说成通过或引用 0.945/4.67/5.11/4.67 作为视觉保真、MLLM 或边界
  通过证据——这些是含观测回贴背景层的构造性视觉上限，属指标循环；必须使用
  appearance-only 清洁数字（DINOv3 0.585、+0.020、MLLM 1.00/1.00/1.00、边界
  lighting/material 未达、domain 通过）并标注 F7 未达。
- 不得把被否决的 trust-drop 草稿结果（P-Pen 全 0/穿透对象 0）作为结果引用。
- 模型/判分器自评偏置、合成域边界参考上界口径、背景层近循环属性必须随数字披露。
- Phase 7 判定**不追溯改判**（见 §8）。

## 7. 收尾状态（合并/推送/D1/台账）

- **最终 D1 回归（代码 commit `19c0e7c`；`/mnt/E/pixel2sim/regression_p8/final/`）**：
  - run1（`run1/summary.json`）：`ok=true`，duration 1660.9 s；unit **572 passed /
    30 skipped / 0 failed**（602 collected）；benchmark 30/30 build+export+parity；
    scenes 5/5 load+scan+interaction；objects 20/20 build+export+validate，
    physics **10/20**（与 Phase 7 一致）；tire_inflator framed 0.7371（未现
    0.7519 偶发盆地）。
  - run2（`run2/summary.json`）：`ok=true`，duration 1621.0 s，各层同 run1。
  - compare（`comparison.json`）：**`ok=true`**（tolerances `param_fraction=1e-4`、
    `framed_iou=1e-4`；run1 vs run2 零差异）。
  - **det 守护复核**：`configs/det_guard.yaml`（SHA-256 `599bb3f8…3e8080`）与
    `configs/optimizer.det.yaml`/`src/p2s/optimizer/det_guard.py` 相对 `main`
    零 diff（未改口径）；`tests/unit/optimizer/test_det_guard.py` 在 D1 unit 层通过。
- **分支与合并**：`phase8` 合并入本地 `main`（merge commit `7d7be56`，2026-12-23；
  无冲突）。**推送尝试失败（如实记录）**：`GIT_TERMINAL_PROMPT=0 git push origin main
  phase8` → rc=128 `fatal: could not read Username for 'https://github.com': terminal
  prompts disabled`（本会话无可用 HTTPS 凭证，未打印/未读取任何凭证）；`origin/main`
  仍为 `93eb42c`，本地 `main` 领先 `origin/main` 若干提交（全部 Phase 8 提交与 merge）未推送（与 Phase 7 顺延的推送债合并记录，
  不伪造已推送）。
- **终审返工（2026-12-23 晚，补充 commit 直接落 `main`）**：F7 判据清洁性返工
  （appearance-only 复评、MLLM 清洁口径、合成域边界清洁口径、`final_gate.py` F7
  判据与 `final_gate.json` 更新、验收/视觉/协议/交接/台账修订）。返工仅涉及
  `tools/phase8/{eval_appearance_only,final_gate}.py` 与 docs/证据，**未改 `src/p2s`、
  tests、configs**；D1 回归仍针对代码 commit `19c0e7c` 有效。合并/推送状态：返工
  补充 commit 已合并本地 `main`；`origin` 未推送（同上无 HTTPS 凭证）。
- 台账：`~/robot/pixel2sim_phase8_Complete.md` 结项（含终审返工记录）；watchdog
  state=done。
- 测试：Phase 8 单测 50 passed（5 文件，另 D1 unit 层 572 passed）；零 TODO/占位/skip。

## 8. Phase 7 判定不追溯改判声明

Phase 7 验收结论（`docs/phase7/acceptance_report.md`）在本阶段**不因任何新工作改判**：

| Phase 7 项 | 判定 | Phase 8 处理 |
| :--- | :--- | :--- |
| F1 fixture 覆盖 37.5%（软 ≥60%） | 未达 | 维持；随交接传递 |
| F2 无传感器回退 1/5 | 未达（硬） | 维持；随交接传递 |
| F3 v4 软目标 | 未达 | 维持；随交接传递 |
| F4 双代际 4,435 calls / C5 2/5 | 未达（硬）+诚实项 | 维持；本阶段 9-scene 与四臂调用另计，不抵消 |
| F5 用户终审字面「未达」（光照/材质） | 未达（最终） | **维持**；本阶段 P6 只测合成域 9 场景边界维，真实域门禁复测属范围外 |
| F6 det 守护 / F7 / F8 | 过/完成 | 维持 |

## 9. 勘误 §4 四项处置对账（`docs/corrections/2026-12-20-hybrid-c5-ppen-correction.md`）

| 勘误 §4 项 | 处置 | 证据/落点 |
| :--- | :--- | :--- |
| 1. 口径二选一（(a) 声明式 / (b) 更名补列） | CP1 决定 **(a)**：`assembly._fixture_exemptions(declared=…)` 新增声明路径；`scan.py` 新增独立字段 `ppen_percent_declared`/`penetrating_pairs_declared`/`checked_pairs_declared`/`declared_exempt_pairs`/`max_penetration_declared_m`；既有字段与历史结论不变；5 场景重算披露（legacy 0% 复现；declared=no-exempt=31.82/53.57/6.67/7.27/58.33%） | `protocol.md §6`、`runs_p8/p0/ppen_declared_recompute.json`、`test_scene_assembly.py` 声明路径单测 |
| 2. 跨论文对比前置条件（核对 P-Pen 定义/分母/场景集） | P0 完成：引述三数仅见 arXiv:2610.27690 **v1 Table 5**（旧已知相机协议/旧定义），v2 全文无；v2 为同设定协议；v1 只做 delta 对照；核对前禁用的「同量级」表述已纳入 §6 纪律 | `docs/phase8/provenance.md`、`runs_p8/p0/arxiv_provenance.json`、本报告 §6 |
| 3. 难度对标基准（真实照片域为准并标注未达） | 真实域结果维持 Phase 7 数字不改判；本阶段合成域结果单列并披露差异（测量输入不同、无 GT）；对外纪律强制以真实域数字为准并标未达 | 本报告 §6/§8、`phase9_handoff.md §2` |
| 4. fixture 摆位深穿透 + 覆盖率 37.5% | 作为 Phase 7 handoff 候选方向全量传递；本阶段未重开真实 fixture 测量；合成 9 场景的测量根因（depth-region fallback）列为 Phase 9 首要建议 | `phase9_handoff.md §2/§3/§5` |
