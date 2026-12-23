# Phase 8 P4/P7：论文三列对照表与 F6/F7 终评

- 论文值：arXiv:2610.27690 v2 Table 4（RoboCasa365 scenes 02–10）；引述三数（v1 Table 5）只作 delta 对照，绝对值不并排。
- 我方口径：P1 指标栈（`docs/phase8/metrics_vs_paper.md`）；Obj/Pair/OCD 为 9 场景（失败场景 Obj=0/Pair=0/OCD=场景 GT 对角线填充）；P-Pen（论文 E.6 场景级对计数）失败插 100%；Closed/DINOv3/MLLM 有效场景等权。
- 本表仅含 P3 四臂（不含背景层）；P7 final 的 F7 清洁口径为 appearance-only（无背景层；含回贴背景层的 0.945/4.67 为构造性视觉上限参考，不可并排、不进硬判据）；终判：F6 未达、F7 未达（见 `acceptance_report.md` §3）。

## 1. 主实验/四臂对照（v2 Table 4 行映射）

| 论文行 | 对应关系/标注 | 论文 Obj@25% | 论文 Pair@10cm | 论文 OCD cm | 论文 DINOv3 | 论文 Closed% | 我方臂 | 我方 Obj@25% | 我方 Pair@10cm | 我方 OCD cm | 我方 DINOv3 | 我方 Closed% |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| neoworld3_full | 可比行（协议对齐；残余偏离见 protocol.md） | 0.685 | 0.284 | 15.6 | 0.863 | 100.0 | full | 0.144 | 0.004 | 84.8 | 0.565 | 100.0 |
| neoworld3_wo_fitting | 可比行（构念对齐：跳 optimizer.fit 保留测量初值） | 0.640 | 0.233 | 19.4 | 0.832 | 100.0 | w_o_fitting | 0.122 | 0.004 | 89.9 | 0.576 | 100.0 |
| neoworld3_wo_repair | 可比行（E.7：仅关导出期水密修复） | 0.685 | 0.284 | 15.6 | 0.863 | 77.9 | w_o_repair | 0.133 | 0.004 | 88.9 | 0.567 | 100.0 |
| codex_blendermcp | 类比行/构念差异（论文外部 Codex+BlenderMCP vs 我方 w/o both；我方仍为分层协调器管线，非 Codex） | 0.197 | 0.005 | 56.9 | 0.761 | 99.9 | w_o_both | 0.122 | 0.004 | 89.9 | 0.576 | 100.0 |

### 未复现 / 参考行（论文值保留，不与我方数值并排）

| 论文行 | 标注 | 论文 Obj@25% | 论文 Pair@10cm | 论文 OCD cm | 论文 DINOv3 | 论文 Closed% |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| neoworld3_single_agent | 未复现行（我方无单场景 agent 臂；w/o both 不等同） | 0.419 | 0.072 | 28.0 | 0.809 | 99.1 |
| codex_neomcp | 未复现行（外部 Codex+NeoMCP 基线未跑） | 0.412 | 0.069 | 27.8 | 0.846 | 96.2 |
| codex | 未复现行（外部 Codex） | 0.270 | 0.012 | 50.6 | 0.743 | 82.5 |
| direct_gpt | 未复现行（外部 Direct GPT） | 0.118 | 0.007 | 109.1 | 0.662 | 98.3 |
| viga | 未复现行（外部 VIGA） | 0.288 | 0.018 | 42.5 | 0.785 | 91.5 |

- E.6 对象级穿透（PartNet-Mobility-77）未复现：仅实现测量口径；本表场景级论文 P-Pen 为准。
- MLLM 三分（gpt-6-luna 自评判分偏置披露）：full: C=1.00/L=1.11/F=1.11; w_o_fitting: C=1.11/L=1.22/F=1.00; w_o_repair: C=1.00/L=1.11/F=1.22; w_o_both: C=1.00/L=1.11/F=1.00

## 2. v1 Table 5 P-Pen 故事 delta 行（旧协议；绝对值不可比）

| 来源 | 臂 | P-Pen% | delta | 标注 |
| :--- | :--- | ---: | ---: | :--- |
| v1 Table 5 | NeoWorld-3 w/ BlenderMCP → full | 45.41 → 0.67 | −44.74 pp | 旧协议（known cameras/旧定义）；归因=整套 NeoMCP+NeoSDK vs BlenderMCP；绝对值不并排 |
| 我方 v1 口径 | w/o both → full | 47.78 → 48.89 | +1.11 pp | v1 口径对象级部件自交（V>1e-12 m³）；delta 方向/幅度对照 |

## 3. 四臂聚合字段（P3 配对基线；F6/F7 终判见 `final_gate.json` 与验收报告 §3）

| 指标 | full | w/o fitting | w/o repair | w/o both | 论文参考 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Obj@25% | 0.144 | 0.122 | 0.133 | 0.122 | 0.685 |
| Pair@10cm | 0.004 | 0.004 | 0.004 | 0.004 | 0.284 |
| OCD cm | 84.8 | 89.9 | 88.9 | 89.9 | 15.6 |
| Scene DINOv3 | 0.565 | 0.576 | 0.567 | 0.576 | 0.863 |
| Closed% (primary) | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| P-Pen paper% median | 25.00 | 25.00 | 25.00 | 25.00 | — |
| P-Pen v1% mean | 48.89 | 47.78 | 47.78 | 47.78 | — |
| scenes ≤1 penetrating object | 0/9 | 0/9 | 0/9 | 0/9 | — |
| delivered/valid scenes | 9/9 | 9/9 | 9/9 | 9/9 | — |

