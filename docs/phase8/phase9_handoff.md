# Phase 8 → Phase 9 交接

- 阶段：Phase 8（分支 `phase8`，自 `main@93eb42c`）；完成日期 2026-12-23。
- 本阶段文档：`docs/phase8/{provenance,protocol,metrics_vs_paper,camera_quality,
  paper_table,main_experiment,gap_analysis,penetration_placement_convergence,
  visual_fidelity,acceptance_report}.md`；台账 `~/robot/pixel2sim_phase8_Complete.md`。
- 运行根：`/mnt/E/pixel2sim/runs_p8/`（`p0,p2,p3,p4,p5,p6,p6_independent,p7`；
  被否决草稿在 `_superseded/`）；D1 回归 `/mnt/E/pixel2sim/regression_p8/`。
- 纪律：旧证据根只读（legacy_guard）；GPU 串行；凭证未打印/未入库；未改任何阈值/
  容差/比较集合；GT 未进入运行。
- 合并/推送：`phase8` 已合并本地 `main`（`7d7be56`）；推送 `origin` 尝试失败（无 HTTPS
  凭证，`could not read Username` rc=128），本地 `main` 领先 `origin/main`（`origin/main` 仍 `93eb42c`）
  未推送，如实记录。

## 1. 本阶段关键结论（诚实版）

- F1（溯源/协议）**过**：引述三数 0.7644 / 45.41% / 0.67% 仅见 arXiv:2610.27690
  **v1 Table 5**（旧协议/旧定义）；v2 全文无。v2 为同设定协议来源；P-Pen 声明式
  豁免字段独立落地（勘误 §4.1 选项 a）。
- F2（指标栈）**过**：Obj@25% / Pair@10cm / OCD / Closed（主 + 覆盖惩罚次）/
  Scene DINOv3（16 固定对）/ MLLM（E.3.3 提示词）/ P-Pen（E.6 manifold3d 双精度 +
  v1 变体）/ 聚合单测与文档齐备。
- F3（RGB-only 链）**过（硬）**：9/9 场景 VGGT-Ω 估相机 + MoGe-3 预测深度 + gpt-6-luna
  单次规划；无 GT 入运行；相机质量评测侧中位旋转 0.35–1.51°、平移 0.018–0.058 m、
  重投影 1.8–11.0 px。
- F4（主实验/消融）**过（硬）**：9/9 场景导出成功（88/90 计划对象；layout04
  scene_report 稳态 false 披露）；四臂机械推导零额外模型调用；calls 739（预算 1665，
  78–87/场景）；四臂指标全出。质量与论文差距大（见 F5）。
- F5（对照/差距）**完成**：三列对照 + 五项分解 + 残余偏离/相机质量影响成文；
  CP3 报呈目标维持不重设。
- F6（穿透/摆位收敛）**未达（硬）**：诚实 P5（全部对象保留；信任区间内 manifold3d
  修复）令论文口径 P-Pen 中位 25.0%→0.0%（clean 通过 ①）、均值 27.17%→1.37%；
  但 ② 全状态并集穿透对象数 ≤1 的场景 6/9（<8/9，残留在体/物体内关节对）与
  ③ OCD 均值 84.78→107.60 cm（上升 26.9%，非下降≥30%）未达。**否决的草稿策略**
  （移出 57–80% untrusted 对象）会人为让 P-Pen/穿透对象数归零但覆盖惩罚 Closed
  从 32.8–77.2% 崩塌至 0.1–35.6%，已在 `protocol.md §9.1` 披露并弃用。
- F7（视觉保真）**过（硬）**：P6 确定性（i）外观导出 + 视觉背景层（预测深度/RGB，
  无 GT），F6 护栏逐场景相等（9/9 guard_equal=true）；DINOv3 0.565→**0.945**（+0.380
  ≥0.10，≥0.65 硬门过，软 ≥0.76 达到），Closed 主口径 100%；合成域边界
  lighting/material/domain 全过（material 依赖协议 full 臂参考上界，绝对上限口径
  下判否已披露；scale 无传感器深度跳过并披露）；MLLM final C4.67/L5.11/F4.67
  （Function 低参考 4.70 0.03，软目标未全达）。
- F8（复评/收尾）**完成**：验收报告、交接、合并/推送/台账状态见验收报告与台账。

## 2. Phase 7 handoff §3 未达/诚实项全量传递（不追溯改判）

| 项 | Phase 7 状态 | 处置（Phase 8） |
| :--- | :--- | :--- |
| F1 fixture 覆盖 15/40=37.5%（目标 ≥60%） | 未达/软 | 原样传递；Phase 8 合成 9 场景 fixture 由模型计划+测量重建，未改门槛 |
| F2 无传感器回退 1/5 达标 | 未达（硬） | 原样传递；真实域 000055 3.66% 等数字不变；Phase 8 合成域不涉及 sensor_depth 回退 |
| F3 v4 软目标（YCB P-Pen 全降且 ≥3/5 <3%） | 未达 | 原样传递 |
| F4 双代际 4,435 calls | 诚实项 | 原样传递；本阶段 P3 为 739 calls（论文设定 9 场景另计，不抵消） |
| F5 用户终审字面「未达」（光照/材质） | 未达（维持） | **不追溯改判**；本阶段 P6 只测合成域 9 场景 lighting/material/domain（真实照片域门禁复测属 Phase 9 范围外） |
| tire_inflator 偶发盆地 0.7519 | 已记录守护 | 原样传递；Phase 8 未重开 det 探测，最终 D1 回归见 §4 |

## 3. Phase 8 新增未达/诚实项（全部传递 Phase 9）

1. **F6 未达（硬）**：② 穿透对象数 ≤1 场景 6/9（layout02 4、layout03 3、layout09 2
   为全状态并集残留；多为 intra-object link 对，如 oven_doors/microwave link 与
   chassis 自交）；③ OCD 84.78→107.60 cm 上升 26.9%（信任区间平移解开穿透但偏离
   GT 中心）；v1 delta 软目标 +1.11 pp（w/o both→full）与 v1 45.41→0.67 方向相反。
   根因：测量 57–80% 依赖 depth-region fallback；单遍 82 calls/场景；修复只在信任
   区间内平移，不能重测或改形。
2. **主实验结果远低论文 v2 Table 4**：full Obj@25% 0.144 vs 0.685、Pair@10cm 0.0038
   vs 0.284、OCD 84.78 vs 15.6 cm、DINOv3 0.565 vs 0.863（P6 后 0.96+ 仅视觉后处理，
   非重建质量）。归因见 `gap_analysis.md`：预算/编排深度、SAM3 多视图关联失败率、
   无独立 critic、VGGT-Ω 估计误差、导出格式/分辨率等。
3. **消融臂区分度弱**：w/o fitting ≡ w/o both（fit 无有效差异）；w/o repair 与 full
   几乎相同（导出期水密修复触发极少，Closed 四臂 100%，未复现论文 77.9%）。
4. **F4 导出/稳定性瑕疵**：layout05/09 `p3_free_box` unresolved（88/90 对象）；
   layout04 scene_report 稳态 failed（max_speed 3.57 m/s, root_drift 15.5 m），仍
   导出并参评；无熔断。
5. **覆盖惩罚次口径 Closed 低**：P3 四臂 50.9–52.5% 均值；P5 后仍 ~52%；P6 外观/
   背景不改变覆盖（视觉层仅背景，不补 GT 物体）。主口径 100% 仅表示交付网格水密；
   不可解读为重建覆盖完整。
6. **P6 视觉背景层是合成确定性后处理（非 Agent 程序、非重建几何）**：仅视觉、
   `contype=0/conaffinity=0`、`p8_backdrop` 在 P-Pen/预测盒/居中排除；F6 护栏
   逐场景相等；DINOv3 含该视觉层渲染；可外推性与论文 Blender 材质导出不同。
7. **MLLM 判分器自评偏置**：gpt-6-luna 与重建协调器同源；P3 四臂得分 ~1.0–1.22/7
   （暗灰无纹理预测）；final P6 后得分见验收报告；软目标只作参考；正式官方判分器
   （GPT-6 Astra / E.3.3 官方实现）需 Phase 9 复核。
8. **v1 口径 P-Pen 变体**：阈值 epsilon（V>1e-12 m³）与分母是本栈披露选择；只做
   delta 对照不做绝对值并排。
9. **相机/VGGT-Ω/MoGe-3 估计误差**：layout10 重投影中位 11.0 px、平移 0.058 m 最大，
   影响测量/摆位/渲染对齐；估计仅评测侧比较，未修补运行输入。

## 4. D1 回归与 det 守护

- 最终 D1 回归：`/mnt/E/pixel2sim/regression_p8/final/run{1,2}`（commit `19c0e7c`），
  两次 `summary.json ok=true`（1660.9 s / 1621.0 s），`comparison.json ok=true`；
  unit 572 passed/30 skipped/0 failed，benchmark 30/30，scenes 5/5，objects 20/20
  （physics 10/20 与 Phase 7 一致）。详见 `docs/phase8/acceptance_report.md` §7。
- det 守护：`configs/det_guard.yaml` SHA-256 `599bb3f8…3e8080` 与 `det_guard.py`/
  `optimizer.det.yaml` 相对 main 零 diff；`test_det_guard.py` 在 D1 unit 层通过。
- det 守护：本阶段未改 `configs/optimizer.det.yaml` / `det_guard` 口径；D1 含
  optimizer 精确性检查，按既有守护执行。tire_inflator 偶发盆地仍按 Phase 7 记录
  传递。

## 5. Phase 9 建议方向（按优先级）

1. **测量根因（F6/F4）**：SAM3 多视图关联失败后改「测量重查/回炉」策略（多视图
   掩码+深度反投影重测/尺度先验），而不是主机 depth-region fallback 或移出对象；
   修复超出信任区间的摆位误差需测量重测（回炉）而非区间外平移。
2. **编排预算**：CP2 单遍 82 calls 对比论文 1,085 calls；**CP3（p2s_design 2026-12-23）
   确认：深化编排臂用户拍板暂不跑**，测量改进优先；P7 终评后若编排深度仍为残差
   主因再议预算（届时应按 F4 回退条款走用户预算批准与四臂重派生）。
3. **真实照片域 F4/F5 收口（Phase 7 顺延）**：P6 外观/灯光导出闭环迁移到真实域；
   F4 C5 2/5；F5 光照/材质门禁重测（Phase 7 判定不追溯改判）。
4. **RSI 证据不足模板**：`arc_span_step`（0/0）与 `rotational_array_pitch`（1/3）
   仍证据不足；需更多语料或新模板。
5. **对象级 PartNet-Mobility-77 / E.6 基准**：仅实现测量口径，未跑 77 对象基准
   （fixed followers、状态集、free 件等能力可复用 `src/p2s/metrics/ppen_paper.py`）。
6. **MLLM 官方判分器**：换用论文/官方判分模型与重复次数；去自评偏置。
7. **（若 (ii)）Agent 重跑配对补验**：本阶段 P6 走 (i) 确定性后处理，无 Agent 重跑；
   保持 P3 full 基线配对；若未来走 (ii)，必须整轮重跑 full 并重新派生四臂。
8. **DINOv3/v1 细节**：官方 DINOv3 权重版本核对、v1 P-Pen 阈值/分母社区口径核对。

## 6. 可复现入口

- P0/P1/P2：`tools/phase8/{arxiv_provenance,ppen_recompute,build_rgb_only_inputs,
  estimate_cameras,eval_camera_quality,plan_call}.py`。
- P3 四臂：`tools/phase8/{run_p3_all,run_paper_benchmark,evaluate_all}.py`。
- P4/P7：`tools/phase8/{paper_compare,final_gate,eval_baseline_ppen_all}.py`。
- P5：`tools/phase8/{p5_refine,repair_v2,repair_v2_injection,run_p5_all}.py`。
- P6：`tools/phase8/{export_appearance,add_visual_backdrop,run_p6_all,
  sim2real_boundary_synth}.py`；MLLM：`tools/phase8/run_mllm_all.py`。
- 所有长作业经 `tools/watchdog/watchdog.py run` 包装、日志 `runs/watchdog/<name>/`。
