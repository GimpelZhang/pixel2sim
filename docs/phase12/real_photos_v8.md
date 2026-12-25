# Phase 12 P5 · 真实域第六战（F4）

- 运行根：`/mnt/E/pixel2sim/runs_p12/p5_work/ycb_v8/`（Phase 5 流水线，run-id
  `ycb_v8`，workers=1）；外观 `runs_p12/p5/appearance_v8/`；边界
  `runs_p12/p5/sim2real_boundary_v8.json`；汇总
  `runs_p12/p5/real_photos_v8_summary.json`、`measure_migration.json`、
  `rescore_report.json`、`plan_stability.json`（管线列）与
  `plan_stability_raw.json`（裸 LLM 披露列）、`prior_calibration.json`。
- 工具：`tools/phase12/real_v8_run.py`、`tools/phase12/real_v8_eval.py`；
  `src/p2s/appearance/apply_materials.py`（`lighting_gain_mode="balanced"`）；
  复用 `tools/phase5/run_real_photos.py`（Phase 11 规划稳定性补丁）、
  `tools/phase11/plan_stability.py`、`p2s.measurement.{prior_calibration,obb_fit}`、
  `p2s.appearance.fit_materials_v2`。
- watchdog：`p12-p5-ycb-v8`（rc=0，2795s）+ `p12-p5-ycb-v8-fix`（重跑 1 批 +
  rescore 修正，rc=0，3446s）。
- **CP2 参数（p2s_design 2026-12-26 确认）**：迁 P1 `prior_calibration` + P2
  `obb_fit`（`scale_refit` 不迁）；P3/P4 不迁；lighting 修复=逐视角曝光/亮度感知
  标定 + all-scene 复核；规划双列；HB 沿用 P10 HB v1；预算 332+备用，熔断修复轮
  ≤3/场景、重跑 ≤1 批。

## 1. 执行记录与限流重跑（如实披露）

1. 首遍 `--stage all`（`p12-p5-ycb-v8`）：000050/000055 正常完成；000049 中途
   messages 端点 HTTP 429 限流（作者多轮重试后仍以 5/5 导出完成但质量退化，30
   calls）；000057/000051 在规划阶段 429 直接失败（无 scene.xml）；规划稳定性
   阶段部分/全部 429。
2. 限流恢复后重跑 **1 批**（`p12-p5-ycb-v8-fix`）：重跑 000049/000057/000051
   3 场景（000049 58 calls、000057 70 calls、000051 43 calls；均 ok=True），
   再跑 measure/appearance/boundary/stability/summary。重跑使用**首遍冻结的先验
   校准**（`prior_calibration.json`，无 GT 无监督观测），保证 000050/000055 与
   重跑场景同一口径（000050/55 measure 复算 adoption=0，幂等）。
3. 发现并修正 measure 后 rescore 复用旧 `scene_report.json` 的问题（P11 布局迁移
   曾归档 scene_report；本 runner 首版遗漏）：新增 `rescore` 阶段归档旧 report 并
   按当前 `scene.xml` 重算扫描（零模型调用），重算后 ppen/C5 为最终口径。
4. 调用消耗（receipts）：最终记录 phase5_ycb **304** + 裸规划探测 **10** = **314**；
   被限流重跑丢弃的首遍 000049 尝试 30 calls 另记（累计消耗 **344**），仍低于典型
   预算 532（§9.1）。

## 2. P1/P2 迁移与 lighting 修复（归因）

### 2.1 P1 prior_calibration + P2 OBB 迁移（真实域）

- 先验校准：5 场景首遍无监督证据盒统计（无 GT；`gt_used=false`）；类目修订仅
  box extent 0.35→0.368（n=5，q90）；其余类目 n<3 不修订。
- OBB 迁移：对每对象由 12 视角 mask+depth 证据拟合 OBB（旋转卡壳+2–98% 分位+
  类别先验约束；高置信裁剪、低置信不裁剪）；采纳 2 帧以上证据且中心差 ≥5 mm。
  首遍 000050 采纳 3/5、000055 6/6；重跑 000049/000057/000051 各 5/5（合计 15 个
  新采纳；中心差均值 **0.172 m**、最大 **0.775 m**）。
- **结果（负结果如实）**：重算扫描后（rescore_report）P-Pen 相对 measure 前变化：
  000050 10.0→10.0、000055 13.3→**33.3**、000049 10.0→**50.0**、
  000057 6.67→6.67、000051 0.0→**13.3**（C5 由 measure 前 1/5（000051 通过）降为
  **0/5**）。OBB 在真实桌面对象上基于可见表面包络的中心/尺度会大幅偏移（遮挡与
  单侧可见），直接迁移损害穿透/可交互性。如实记负结果；后续若再用须加信任门控/回退。

### 2.2 lighting 修复（balanced 逐视角曝光感知标定）

`fit_scene(..., lighting_gain_mode="balanced")`：每次迭代按当前渲染逐视角观测/
渲染亮度中位数，网格搜索使「逐视角相对误差中位数」最小的标量增益（而非
obs/ren 比值中位数），最多 4 轮。对 v8 各场景生效；v7 材料上的预验证：
lighting 全场景过（000051 0.4122→0.331，聚合 0.1256）。v8 实测 lighting
聚合 **0.1197**，**5/5 场景 all-pass**（逐场景 0.008–0.297）。

## 3. F4④ 规划稳定性（双列强制披露）

| 层 | 同输入两次规划物体集 Jaccard（5 场景） |
| :--- | :--- |
| **管线级（含确定性计划缓存，F4④ 判据列）** | ids **1.0**（5/5，categories 1.0）；缓存命中 5/5 |
| **裸 LLM 两次调用（temperature=0，无缓存，披露列）** | ids 均值 **0.352**（范围 **0.25–0.50**），categories 均值 0.286 |

- 重复/堆叠新增 = **0**（治理合并记录 0 残留）；不重规划刷分。
- 裸 LLM 两次调用方差较 P11（0.552，0.333–0.667）更大（0.352，0.25–0.50），
  如实披露：gpt-6-luna 端点 temperature=0 固有波动；管线级缓存是可复现工程方案。

## 4. YCB v8 逐场景（统一 C5 谓词、阈值不动；post-measure/post-rescore）

| 场景 | 规划/导出 | 调用 | measure 前 P-Pen% | **最终 P-Pen%** | checked 对 | maxpen (m) | 交互 | C5 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| 000050 | 5/5 | 63 | 10.0 | 10.0 | 10 | −0.017 | 过 | 否 |
| 000055 | 6/6 | 70 | 13.3 | **33.3** | 15 | −0.078 | 过 | 否 |
| 000049 | 5/5 | 58 | 10.0 | **50.0** | 10 | −0.045 | 过 | 否 |
| 000057 | 6/6 | 70 | 6.7 | 6.7 | 15 | −0.043 | 过 | 否 |
| 000051 | 5/5 | 43 | 0.0 | **13.3** | 15 | −0.069 | 过 | 否 |

- 合计：规划 27 / 导出 27（可执行率 **100%**）、最终调用 **304**（+裸探测 10）；
  C5 **0/5**（measure 迁移前 1/5：000051 通过；迁移后降为 0/5，见 §2.1）。
- HB 对照沿用 Phase 10 HB v1（5 场景 22/22 可执行、C5 2/5、calls 326；无门槛，
  记录）。

## 5. 边界四维复测（`sim2real_boundary_v8.json`，全部 computable）

| 维度 | v8 值 | 阈值 | 判定 | 对比 v7 |
| :--- | ---: | :--- | :---: | :--- |
| scale | 0.0194 | ≤0.05 | **过** | 同 v7 |
| lighting | **0.1197** / hist 0.2548（逐场景 0.008–0.297，**5/5 all-pass**） | rel≤0.35 或 hist≥0.60（每场景） | **过** | v7 0.1325/0.3396 未过（000051 0.4122）→ 修复 |
| material | **35.77** | ≤28（F4③ 硬） | **未过** | v7 26.98 过；v8 计划物体集不同 + balanced 标定，逐场景中位 35.77 |
| domain | 0.3807 | 记录（可算 ≤0.60） | 过/记录 | v7 0.3903 |

- material 逐场景 ΔE 中位：000057 20.22、000055 31.00、000049 35.77、000050
  38.60、000051 41.51 → 中位 **35.77**（>28）。如实记未达；与 v7 差异主因：v8
  新规划物体集与类目（裸 LLM 波动）、balanced 亮度标定改变渲染亮度分布对 Lab ΔE
  的影响（P11 v7 逐场景 22.99–45.33、中位 26.98 亦高方差）。

## 6. F4 两态判定（不改门槛）

| 判据 | 阈值 | 基线（P11 v7） | Phase 12 P5 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① YCB C5 | 硬 ≥3/5 | 1/5 | **0/5**（measure 前 1/5） | **未达** |
| ② lighting 边界 | 硬全场景 all-pass | 未过（000051 0.4122） | **过**（5/5，聚合 0.1197，max 0.297） | **过** |
| ③ 材质 ΔE（真实域） | 硬 ≤28 | 26.98 | **35.77** | **未达** |
| ④ 规划双列 | 硬：管线 Jaccard≥0.9、重复/堆叠新增 0；裸披露 | 管线 1.0 / 裸 0.552 | **管线 1.0 / 新增 0**；裸 0.352（0.25–0.50）披露 | **过** |

**F4 整体（硬）判定：未达**（C5 0/5 <3/5、材质 ΔE 35.77 >28；lighting 修复与规划
双列纪律过）。披露：可执行率 100%（27/27，诊断）、边界四维可算复测记录、HB 沿用。

## 7. 一致性

- §6 文件：`tools/phase12/real_v8_eval.py` 存在且为入口；`real_v8_run.py` 为运行
  入口；`apply_materials.py` 新增 `lighting_gain_mode="balanced"`（默认行为不变）。
- CP2 偏差：无（迁移 P1 prior_calibration + P2 OBB、scale_refit 不迁、P3/P4 不迁、
  balanced lighting、规划双列、HB 沿用、预算内）。
- 计划偏差披露：限流重跑 1 批（3 场景）与 rescore 修正（见 §1）；预算内；如实记
  负结果（OBB 迁移伤穿透、material ΔE 未达）。未改阈值/仪器/比较集合。
