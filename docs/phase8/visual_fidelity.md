# Phase 8 P6：视觉保真收敛（F7；终审返工后重判）

- 完成日期：2026-12-23；**终审返工**：2026-12-23 独立终审裁定原 F7 判定不成立并
  要求重判（理由：`add_visual_backdrop.py` 为逐视图观测 RGB 深度反投影贴图并拉近
  使该视图自身面片成为最近面，渲染含观测回贴墙纸，DINOv3/MLLM 与参考图构成**近
  循环比较**；0.945 不能作为 F7 硬门禁依据）。本文件已按 appearance-only（材质/
  灯光，无背景层）重判：**F7 未达（硬）**。
- 方法见 `docs/phase8/protocol.md` §9.2；代码 `tools/phase8/{export_appearance,
  add_visual_backdrop,run_p6_all,sim2real_boundary_synth,eval_appearance_only}.py`。
- 口径 (i) 确定性后处理：在 Agent 产物之上程序化补外观材质/灯光（以及可选的仅视觉
  背景层，**仅作产品特性/构造性参考，永不进硬判据**），不重跑 Agent → F4「模型只
  花一次」保持；P7 配对基线仍为 `runs_p8/p3/` full 臂。护栏：每场景补件后复跑 F6
  检查（manifold3d P-Pen + legacy scene_scan），补件前后逐字段相等才接受
  （`evaluation/p6_guard.json`）。
- 证据根：
  - P6 independent（P3 full + 外观+背景层，参考）：`runs_p8/p6_independent/<scene>`；
  - final（P3+P5+外观+背景层，F6/几何终评）：`runs_p8/p7/final/<scene>`；
  - **appearance-only final（F7 硬门禁口径；P3+P5+材质/灯光，无背景层）**：
    `runs_p8/p7/final_appearance_only/<scene>`；评估汇总
    `runs_p8/p6/appearance_only_summary.json`。

## 1. 外观导出与背景层（清洁性裁定）

- `export_appearance.py`（P6 外观导出）：对每个交付视觉 OBJ 生成共享 `vt` 的逐顶点
  调色板纹理（保持顶点拓扑与闭壳，Closed 100%），在 `scene.xml` 写 MuJoCo
  `<texture>/<material>` 资产绑定到视觉 geom，并加 headlight 与 key/fill 方向光；
  观测 RGB 采样亮度增益写入 manifest（披露）。
- `add_visual_backdrop.py`（背景层，**构造性视觉上限，非 F7 判据**）：仅用运行链自身
  产物（估计相机 + MoGe-3 预测深度 + RGB-only 包观测图）为每个固定视图生成 6 px 网格
  深度反投影贴图，按各自相机方向将面片拉近（depth×0.05，使该视图自身面片成为最近
  面），追加为 `p8_backdrop__body`（`contype=0/conaffinity=0`，无碰撞/关节），并在
  `ppen_paper.py`/预测盒/居中里按前缀 `p8_backdrop` 排除。**终审裁定**：该层把参考
  观测 RGB 直接回贴进预测渲染，DINOv3/MLLM/合成域边界对参考图的相似度构成近循环，
  不能作为视觉保真硬判据；仅可作为「含观测回贴背景层的构造性视觉上限」单列参考，
  **不可与论文并排**，**不参与 F7 硬门禁**。背景层可保留为产品可选视觉特性。

## 2. F6 护栏与终评结果

### 2.1 F6 护栏（9/9 场景 guard_equal=true）

- P6 independent 与 final 两套各 9 场景：`before`/`after` 的论文口径 P-Pen、
  object_pair%、penetrating_objects、legacy ppen/penetrating_pairs 逐字段相等
  （`evaluation/p6_guard.json`）。背景层仅视觉，未改变物理/穿透几何；未触发回退。
- appearance-only 副本由 P6 阶段目录（guard 的 before 状态，`p6_stage/final/`；
  断言无 `p8_backdrop`）复制生成 `runs_p8/p7/final_appearance_only/` 并复评
  （`tools/phase8/eval_appearance_only.py`，零模型调用）。

### 2.2 指标（9 场景有效等权；终评配对 P3 full 基线）

| 指标 | P3 full 基线 | **F7 判据口径：final appearance-only**（无背景层） | 构造性参考：final 含背景层（不可并排/不进判据） | F7 门槛 | 判定 |
| :--- | ---: | ---: | ---: | :--- | :---: |
| Scene DINOv3（16 固定对） | 0.565 | **0.585**（0.523–0.654） | 0.945（0.857–0.985） | ≥0.65 且绝对提升 ≥0.10 | **未达**（+0.020） |
| DINOv3 软目标 | — | 0.585 <0.76 | 0.945 ≥0.76（不参与） | ≥0.76（参考） | **未达** |
| Closed 主口径% | 100.0 | **100.0** | 100.0 | ≥95% | **通过** |
| Closed 覆盖惩罚%（次，披露） | 52.5 | 57.0 | 57.0 | 只披露 | — |
| Obj@25% | 0.144 | 0.133 | 0.133 | 披露（P5 摆位代价） | — |
| Pair@10cm | 0.0038 | 0.0038 | 0.0038 | 披露 | — |
| OCD cm | 84.78 | 107.60 | 107.60 | 披露（对应 F6③ 未达） | — |

- **F7 硬门禁：未达**。DINOv3 0.585 <0.65 且相对基线 0.565 仅提升 **+0.020**
  （<0.10）；Closed 主 100% 达标但不足以单独通过。不改门槛，如实判未达。
- **DINOv3 提升分解**：P3 full 0.565 → appearance-only final 0.585 仅 +0.020
  （外观导出/灯光贡献噪声级，最大场景 layout04 0.654、最低 layout09 0.523）；
  +0.360 来自含观测回贴背景层的构造性渲染（0.585→0.945）——该部分为近循环比较，
  **不构成视觉保真证据**。论文 v2 Table 4 full 0.863（无回贴）与我方干净口径
  0.585 差距真实存在。
- **MLLM 三分（gpt-6-luna 自评判分，自评偏置；软目标，不判硬）**：
  - F7 判据口径 appearance-only：**C=1.000 / L=1.000 / F=1.000**（9/9 场景 1/1/1，
    0 错；`runs_p8/p7/final_appearance_only/mllm_summary_final.json`）→ 软目标
    （≥ Codex+BlenderMCP 参考 4.22/4.07/4.70）**未达**。
  - 构造性参考（含背景层，不可并排/不进判据）：C=4.667/L=5.111/F=4.667
    （`runs_p8/p7/final/mllm_summary_final.json`）——其高分由回贴观测视图驱动，
    不构成清洁 MLLM 证据。P3 四臂 ~1.0–1.22/7 作对照。
- **构造性天花板披露**：含背景层数字 0.938/0.945（DINOv3）与 4.67/5.11/4.67
  （MLLM）仅单列为「构造性视觉上限（含观测回贴背景层，不可与论文并排）」参考行，
  永不进入硬判据。

## 3. 合成域边界维度（`sim2real_boundary_synth.py`；口径同步返工）

- 合成域入口：RGB-only 包 + 运行估计相机；无 sensor_depth → **scale 维跳过并披露**。
- 阈值锁定（Phase 7 全称沿用，未改）：lighting（逐场景 rel 中位差 ≤0.35 **或**
  直方图交 ≥0.60）、material（ΔE76 中位 ≤10 **且** DINOv3 相似度降幅 ≤0.02，
  参考上界=该场景 P3 full 渲染的 DINOv3 相似度）、domain（均值嵌入余弦距离 ≤0.60，
  DINOv3 与 SigLIP-2）。
- **清洁口径（appearance-only final；`runs_p8/p6/boundary_synth_appearance_only.json`）**：
  - lighting：rel 中位差 **0.722**（>0.35）且 hist 交 **0.122**（<0.60）→ **未达**
    （逐场景 rel 0.47–1.69 全否）；
  - material：ΔE76 中位 **41.62**（>10，逐场景 30.1–54.8）→ **未达**（DINO 降幅
    0–0.010 ≤0.02 但 ΔE 远超）；
  - domain：DINOv3 0.3106、SigLIP-2 0.1571（≤0.60）→ **通过**；
  - scale：不可计算（无 sensor_depth；跳过并披露）。
- **构造性参考（含背景层；`runs_p8/p6/boundary_synth.json`）**：lighting 0.0090/0.952、
  material 0.713/降幅 0.000、domain 0.0083/0.0076 全过——但背景层回贴观测图使
  lighting/material 与参考图近循环，**不作为清洁证据**；仅单列构造性参考。
- **真实域门禁复测不在本阶段**（范围外；Phase 7 F5 终审字面未达维持，不追溯改判）。

## 4. 独立复评归因

- **P6 appearance-only（P3+P5+材质/灯光）**：DINOv3 0.565→0.585（+0.020）；
  Closed 保持 100%；Obj/Pair/OCD/P-Pen 与诚实 P5 相同（外观不改几何/摆位）。
- **P6 含背景层（构造性参考）**：DINOv3 0.945、MLLM 4.67/5.11/4.67——提升几乎全部
  来自背景层回贴；不可作为重建/外观保真收敛证据。
- **合成域边界**：清洁口径仅 domain 通过；lighting/material 未达（与外观导出的
  材质/灯光尚不能匹配真实观测一致）。含背景层版本全过属近循环构造性上限。
- 所有阈值/容差/比较集合未改；P6 全部确定性 0 模型调用（MLLM 判分为独立评测 API）。

## 5. 复现

```
tools/run.sh python tools/phase8/run_p6_all.py --mode independent   # P6 only
tools/run.sh python tools/phase8/run_p6_all.py --mode final         # P5+P6 (+backdrop)
tools/run.sh python tools/phase8/evaluate_all.py --mode p6|final
# F7 判据口径（appearance-only，无背景层）：
tools/run.sh python tools/phase8/eval_appearance_only.py
python3 tools/phase8/final_gate.py
# 边界（清洁口径 appearance-only）：
tools/run.sh python tools/phase8/sim2real_boundary_synth.py \
  --run-root /mnt/E/pixel2sim/runs_p8/p7/final_appearance_only \
  --reference-run-root /mnt/E/pixel2sim/runs_p8/p3 \
  --out /mnt/E/pixel2sim/runs_p8/p6/boundary_synth_appearance_only.json
```

watchdog 作业：`p8-p6-build`（independent）、`p8-p6-final-honest`（final）、
`p8-p6-boundary-honest-ref`（含背景层参考边界）、`p8-p7-final-honest-eval`（终评）、
**`p8-appearance-only-eval`（F7 清洁口径）**、**`p8-mllm-final-appearance`（MLLM
清洁口径）**、**`p8-boundary-appearance`（边界面清洁口径）**。
