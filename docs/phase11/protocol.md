# Phase 11 实验协议 v1（计划 2026-12-25 对齐）

- **版本定义**：本文件为 **protocol v1**（对齐
  `~/robot/pixel2sim_phase11_plan.md`，2026-12-24 编写）。阈值/聚合/分母/失败规则/
  调用计数以机读冻结文件 **`configs/gate_p11.yaml`** 为准；终评脚本
  `tools/phase11/final_gate.py` 只读该文件；汇总 `tools/phase11/collect_gate_inputs.py`。
- 计划：`~/robot/pixel2sim_phase11_plan.md`（v1）。
- 运行基线：`main@b57b4de`（Phase 10 合并并推送完成）；运行根
  `/mnt/E/pixel2sim/runs_p11/`；回归 `/mnt/E/pixel2sim/regression_p11/`。
- 前十阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、旧证据只读、
  GT 防泄漏、RGB-only、三列对照、仪器修正协议、防 trust-drop、防灌水、GT-free 运行期、
  判据冻结、清洁双检、摆位三段归因）。Phase 10 封存判定不追溯改判。
- 本阶段新增纪律：
  - **材质化对照纪律**（F2）：DINOv3 提升必须拆解为「结构材质化 / 对象部件 / 灯光」
    三因素贡献（独立复评归因）；持平如实记负结果。
  - **规划稳定性纪律**（F4②）：规划调用带种子/温度=0 或后处理去重合并；同输入可复现
    为硬判据；禁止以「重规划到过门」刷 C5。
  - **收官评估义务**（F6）：报告必须给出「是否达论文基线档」判定
    （档线 Obj≥0.419 且 Scene DINOv3≥0.65）与剩余差距清单。

## 1. 冻结基线（Phase 10 修正仪器终值，P0 入 `gate_p11.yaml`）

| 指标 | Phase 11 基线（P10 终值） | 论文锚点 |
| :--- | ---: | :--- |
| Obj@25% | 0.3333（命中 57/90） | 0.197 / 0.419（单场景）/ 0.583 / 0.685 |
| Pair@10cm | 0.0475 | 0.176（R1）/ 0.284 |
| OCD | 86.31 cm | 56.9（C+BM）/ 22.5 / 15.6 |
| 测量残差份额 | 0.7867（P1 post；P0 pre-P1 0.777） | — |
| 邻接对偏移误差中位 | 1.3714 m（58/134 已匹配邻接对，P0 实测冻结） | — |
| Scene DINOv3（清洁） | 0.5813 | 0.761 / 0.863 |
| 材质 ΔE（合成域） | 25.77 | — |
| 固定分母覆盖 | 46.52% | — |
| 结构几何场景 | 8/9（面积占比 1.3355） | — |
| 真实域 YCB C5 | 0/5（exe 100%，calls 416） | — |
| 真实域材质 ΔE | 28.58 | 边界锁定 10 |
| range IoU | 5 对象 8 关节均值 0.185 | — |
| PartNet-Mobility-77 抽样 | 0 对象（本地缺失） | — |

仪器：`semantic_v2` 分配 + Umeyama 对齐（Phase 10 修正仪器，冻结沿用）；旧仪器/
历史列仅作双列披露。邻接对偏移误差定义见
`runs_p11/p0/pair_offset_baseline.json::denominator_definition`（已匹配 GT 邻接对
= GT 中心水平距离 ≤1.5 m 且两 GT 对象均被 semantic_v2 分配；误差 = 交付相对偏移
与 GT 相对偏移之差的范数中位；未匹配对计入 Pair@10cm 失败、不计入中位分母）。

## 2. 判据（F1–F6，阈值逐条见 `configs/gate_p11.yaml`）

- **F1 测量精度深化**：Obj@25% ≥0.42（硬）/≥0.50（软）；Pair@10cm ≥0.10（硬）/
  ≥0.18（软）；OCD ≤55 cm（硬）/≤25（软）；测量残差份额 ≤65%（硬）；三段残差
  前后对照 + 独立复评归因成文（硬）。
- **F2 视觉外观闭环（合成域）**：清洁 Scene DINOv3 ≥0.65（硬）；合成域材质
  ΔE ≤20（硬）；固定分母覆盖 ≥60%（硬）；清洁双检过（硬）；三因素归因表
  （结构材质化/对象部件/灯光）成文（硬）。
- **F3 布局全局优化（Pair 专项）**：Pair@10cm ≥0.12（硬）；邻接对偏移误差中位
  ≤8 cm（硬）；防取舍护栏（Obj/OCD 不劣于 F1 终值，硬）；独立复评归因（硬）。
- **F4 真实域稳定收敛**：YCB 5 组 C5 ≥3/5（硬，统一谓词、阈值不动）；规划稳定性
  Jaccard ≥0.9 且无重复/堆叠新增（硬）；可执行率 ≥85%（硬）；材质 ΔE ≤28（硬，
  不回退 28.58）；lighting 边界过（硬）；边界四维复测记录（硬）；HB 对照沿用
  （Phase 10 HB v1 已跑，无门槛，记录）。
- **F5 对象级基准与铰接补齐**：PartNet-Mobility-77 数据落位并抽样 ≥10 对象测算
  （硬，E.6 口径：manifold3d d>0.005、rest/sweeps）；range IoU 扩展到全部 range
  收窄对象（硬）；Astra 软探索不扣分。
- **F6 终评与收官评估**：三列终表、收官评估（档线判定+剩余差距清单+Phase 12 建议）、
  验收报告、Phase 12 交接、合并（硬）；完成判据含最终 D1 双跑+compare ok、清洁双检、
  冻结校验、用户批准合并。

## 3. 检查点

- **CP0（2026-12-24 用户批准）**：PartNet-Mobility-77 下载许可；预算
  ~1,000–1,400 calls、最坏 ≤1,800；Astra 软探索维持；MLLM 判分器选型
  `gpt-6-luna`。
- **CP1（P0+P2 后）**：测量精度分析解读 + DINOv3 材质化结果确认（F2 主假设成立与否），
  归 `p2s_design` 判读。
- **CP2（P4 前）**：真实域运行参数（规划稳定性方案 + 预算）确认，归 `p2s_design`。

## 4. 冻结文件清单（P0）

- `configs/gate_p11.yaml`（判据/聚合/预算/基线）
- `docs/phase11/protocol.md`（本文件）
- `tools/phase11/final_gate.py`（终评脚本）
- `tools/phase11/collect_gate_inputs.py`（输入汇总）
- `tools/phase11/verify_freeze.py`（冻结校验）
- `tools/phase11/measure_precision.py`（P0 测量精度分解 + 邻接对基线）
- 单测：`tests/unit/metrics/test_phase11_gate.py`
