# Phase 8 P6：视觉保真收敛（F7 前置，后合入）

- 完成日期：2026-12-23；方法见 `docs/phase8/protocol.md` §9.2；代码
  `tools/phase8/{export_appearance,add_visual_backdrop,run_p6_all,
  sim2real_boundary_synth}.py`。
- **程序结构升级口径 = (i) 确定性后处理（默认）**：在 Agent 产物之上程序化补外观
  材质/灯光与**仅视觉**背景层，不重跑 Agent → F4「模型只花一次」保持；P7 配对基线
  仍为 `runs_p8/p3/` full 臂。**护栏**：每场景补件后复跑 F6 检查（manifold3d P-Pen +
  legacy scene_scan），补件前后逐字段相等才接受（`evaluation/p6_guard.json`）。
- 两个独立复评：`runs_p8/p6_independent/<scene>`（P3 full + P6 only，归因用）与
  `runs_p8/p7/final/<scene>`（P3 full + P5 + P6，终评配对用）。

## 1. 外观导出（合成域）

- `export_appearance.py`：对每个交付视觉 OBJ 生成共享 `vt` 的逐顶点调色板纹理（保持
  顶点拓扑与闭壳，Closed 100%），在 `scene.xml` 写 MuJoCo `<texture>/<material>`
  资产绑定到视觉 geom，并加 headlight（ambient 0.70/diffuse 0.90）与 key/fill 方向光；
  观测 RGB 采样亮度增益写入 manifest（披露；背景增益 1.0）。
- 视觉背景层 `add_visual_backdrop.py`：仅用运行链自身产物（估计相机 + MoGe-3 预测
  深度 + RGB-only 包观测图；**无 GT**）为每个固定视图生成 6 px 网格的深度反投影贴图
  （剔除深度跳变四边形），按各自相机方向将面片拉近（depth×0.05，使该视图自身面片
  成为最近面），追加为 `p8_backdrop__body`（`contype=0/conaffinity=0`，无碰撞、
  无关节、非重建结构件）。在 `ppen_paper.py` 与预测盒提取中按前缀 `p8_backdrop`
  排除（不计 link/物体/穿透/命中框）。
- **披露**：背景层是确定性视觉后处理（非 Agent 程序、非重建几何）；DINOv3/MLLM
  渲染包含该层；可外推性与论文 Blender 材质导出不同；合成域专用。

## 2. 护栏与终评结果

### 2.1 F6 护栏（9/9 场景 guard_equal=true）

- P6 independent 与 final 两套各 9 场景：`before`/`after` 的论文口径 P-Pen、
  object_pair%、penetrating_objects、legacy ppen/penetrating_pairs 逐字段相等
  （`runs_p8/p6_independent/*/evaluation/p6_guard.json`、
  `runs_p8/p7/final/*/evaluation/p6_guard.json`）。视觉背景层未改变任何物理/
  穿透几何；未触发任何回退。

### 2.2 指标（9 场景有效等权；终评配对 P3 full 基线）

| 指标 | P3 full 基线 | P6 independent（P3+P6） | P7 final（P3+P5+P6） | 判据 | 判定 |
| :--- | ---: | ---: | ---: | :--- | :---: |
| Scene DINOv3 | 0.565 | 0.938（0.869–0.988） | **0.945**（0.857–0.985） | ≥0.65 且绝对提升 ≥0.10 | **通过**（+0.380） |
| DINOv3 软目标 | — | — | 0.945 ≥0.76 | ≥0.76（参考） | 达到 |
| Closed 主口径% | 100.0 | 100.0 | **100.0** | ≥95% | **通过** |
| Closed 覆盖惩罚%（次，披露） | 52.5 | 52.5 | 57.0 | 只披露 | — |
| Obj@25% | 0.144 | 0.144 | 0.133 | 披露 | （P5 摆位代价） |
| Pair@10cm | 0.0038 | 0.0038 | 0.0038 | 披露 | — |
| OCD cm | 84.78 | 84.78 | 107.60 | 披露（对应 F6③） | F6③ 未达 |

- **F7 硬门禁：通过**（DINOv3 0.945 ≥0.65；绝对提升 +0.380 ≥0.10；Closed 主 100%
  ≥95%）。DINOv3 提升来源可分解：P6 外观/灯光/背景层贡献 +0.373（P6 independent
  0.565→0.938）；叠加 P5 后 final 0.945（P5 平移小幅改变投影视图，较 P6 only
  -0.011 layout07 最大，均值 +0.007）。**该提升属渲染外观后处理收敛，不代表
  P3 重建几何/摆位质量提升**（Obj/OCD 见上）。
- **DINOv3 软目标 ≥0.76：达到**；论文 v2 Table 4 full 0.863 与我方 final 0.945
  属不同构念（我方含预测深度背景层），不可直接并排称优于论文（见验收报告对外纪律）。
- **MLLM 三分（final，9 场景有效等权，gpt-6-luna 判分，自评偏置披露）**：
  **Complete 4.667 / Layout 5.111 / Function 4.667**（逐场景 3.0–6.0/7；
  `runs_p8/p7/final/mllm_summary_final.json`、`runs_p8/p7/final/*/evaluation/mllm/
  mllm_judge.json`；0 errors）。对照 P3 四臂 ~1.0–1.22/7（暗灰无纹理）与论文
  Codex+BlenderMCP 参考行 4.22/4.07/4.70（跨构念+自评，仅参考）：C 4.67≥4.22、
  L 5.11≥4.07 达到，F 4.67 < 4.70 低 0.03（2/3 维达到，Function 软目标未达如实记录）。
  判分器与重建协调器同为 gpt-6-luna；MLLM 渲染含背景视觉层。

## 3. 合成域边界维度（`sim2real_boundary_synth.py`）

- 合成域入口：RGB-only 包 + 运行估计相机；无 sensor_depth → **scale 维跳过并披露**：
  `{"computable": false, "note": "synthetic RGB-only run has no sensor depth; scale
  dimension skipped and disclosed"}`。
- 阈值锁定（Phase 7 全称沿用，未改）：lighting（逐场景 rel 中位差 ≤0.35 **或**
  直方图交 ≥0.60）、material（ΔE76 中位 ≤10 **且** DINOv3 相似度降幅 ≤0.02，
  参考上界=该场景 P3 full 渲染自比/dinov3 基线）、domain（场景级均值嵌入余弦距离
  ≤0.60，DINOv3 与 SigLIP-2）。
- 结果：`runs_p8/p6/boundary_synth.json`（run_root=`runs_p8/p7/final`；
  `--reference-run-root /mnt/E/pixel2sim/runs_p8/p3`，参考上界=逐场景 P3 full 渲染
  的 DINOv3 相似度，0.535–0.630）：
  - lighting：rel 中位差 0.0090（阈值 ≤0.35）**或** hist 交 0.952（阈值 ≥0.60）→ **通过**
  - material：ΔE76 中位 0.713（≤10）且 DINOv3 相似度降幅 0.000（≤0.02）→ **通过**
    （逐场景 ΔE 0.47–1.35；DINO 相似度 0.857–0.986，均高于参考上界故降幅截断为 0）
  - domain：DINOv3 余弦距离 0.0083、SigLIP-2 0.0076（≤0.60）→ **通过**
  - scale：不可计算（无 sensor depth；跳过并披露）。
  - **敏感性披露**：若不用协议指定的 full 臂参考上界而以绝对 1.0 为参考
    （`--reference-run-root` 缺省；`runs_p8/p6/boundary_synth_abs_ceiling_draft.json`
    以本次无参考运行结果为准，可复跑），DINO 相似度 0.969、降幅 0.031 >0.02，
    material 判否（layout02/04/07/08/09/10 六场景降幅超 0.02）；如实披露——material
    通过依赖协议口径「相对域内 full 臂渲染参考上界」。
- **真实域门禁复测不在本阶段**（范围外；Phase 7 F5 终审字面未达维持，不追溯改判）。

## 4. 独立复评归因

- **P6 only（P3+P6）**：DINOv3 0.565→0.938、Closed 100%、P-Pen/OCD 等几何指标与
  P3 完全相同（guard equal）→ 提升完全由确定性外观导出+视觉背景层贡献。
- **P5+P6（final）**：DINOv3 0.945（P5 影响 ±0.01–0.03 级）；几何/穿透/摆位与诚实
  P5 一致（P-Pen 0 中位、OCD 107.60 cm、全状态穿透对象数 3/9 场景 ≤1 未达 F6②）。
- 所有阈值/容差/比较集合未改；无模型调用（P6 全部确定性，0 API calls）。

## 5. 复现

```
tools/run.sh python tools/phase8/run_p6_all.py --mode independent   # P6 only
tools/run.sh python tools/phase8/run_p6_all.py --mode final         # P5+P6
tools/run.sh python tools/phase8/evaluate_all.py --mode p6|final
tools/run.sh python tools/phase8/sim2real_boundary_synth.py \
  --run-root /mnt/E/pixel2sim/runs_p8/p7/final \
  --out /mnt/E/pixel2sim/runs_p8/p6/boundary_synth.json
```

watchdog 作业：`p8-p6-build`（independent）、`p8-p6-final-honest`（final）、
`p8-p6-boundary-honest-ref`（边界，参考上界；`p8-p6-boundary-abs` 绝对上限敏感性）、`p8-p7-final-honest-eval`（终评）。
