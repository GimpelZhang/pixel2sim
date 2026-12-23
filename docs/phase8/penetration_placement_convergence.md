# Phase 8 P5：穿透与摆位收敛（F6 前置，先合入）

- 完成日期：2026-12-23；方法已写入 `docs/phase8/protocol.md` §9.1；代码
  `tools/phase8/{p5_refine.py,repair_v2.py,run_p5_all.py,repair_v2_injection.py}`；
  运行根 `runs_p8/p5/`；独立复评 `evaluation/metrics_p5.json`。
- **重要披露（否决的草稿策略）**：设计初期曾实现「信任审计移出 low/untrusted
  depth-region fallback 对象」的草稿（`runs_p8/_superseded/p5_trustdrop_draft/`）。
  该草稿令 57–80% 对象（每场景 5–8 个）从交付场景消失，P-Pen 全 0 / 穿透对象数
  全 0，同时交付覆盖惩罚次口径 Closed 从 32.8–77.2% 崩塌至 0.1–35.6%——属通过删
  对象刷穿透指标的退化捷径，**不构成收敛证据**。本会话复核后否决，正式 P5 **保留
  全部 10 个对象**（layout05/09 为 9 个，因 `p3_free_box` 在 P3 未导出），仅将
  flagged 对象写入 `p5_refine_ledger.json:trust_audit.flagged` 作诊断记录。

## 1. 修复 v2（manifold3d 驱动、信任区间内平移）

- 驱动清单：`ppen_paper.evaluate_scene(..., state_mode="rest")` 的 rest 态穿透 link
  对（`d=2V/(AD)>0.005`，全部 link 对无豁免；`mj_geomDistance` 仅快筛/记录）。
- 对每个穿透**跨物体**对：按对象 AABB 最小重叠轴求所需位移 `needed=overlap+0.004 m`，
  在**既有信任区间** `|delta| <= min(max(0.25*|v|,0.025), 0.5*half_size)` 内选择可
  移动对象与方向平移；最多 40 轮，每轮 `export_scene` 后复算 manifold3d。
- **同物体 link 对**（关节设计配合，如 oven/microwave 门与机身）不可通过平移修复 →
  保留并逐条记入 `repair_ledger.json:unresolved`（绝不隐藏/绝不删除对象）。
- 每场景零模型调用（`model_calls=0`）；9 场景全部完成。

## 2. 逐场景修复结果（rest 态；基线=P3 full 臂）

| 场景 | flagged fallback | 交付对象 | P-Pen% rest 前→后 | 穿透对象数 rest 前→后 | moves | unresolved | OCD cm 前→后 | DINOv3 前→后 | Closed 主/覆盖% 后 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| robocasa_layout02_style01 | 6 | 10 | 19.05 → 2.86 | 8 → 4 | 155 | 0 | 31.71 → 49.87 | 0.614 → 0.598 | 100.0 / 76.6 |
| robocasa_layout03_style01 | 7 | 10 | 6.82 → 0.76 | 7 → 3 | 170 | 0 | 86.34 → 128.41 | 0.534 → 0.557 | 100.0 / 66.9 |
| robocasa_layout04_style03 | 8 | 10 | 27.47 → 3.30 | 10 → 1 | 77 | 57 | 130.71 → 121.32 | 0.577 → 0.619 | 100.0 / 69.3 |
| robocasa_layout05_style05 | 8 | 9 | 51.11 → 0.00 | 8 → 0 | 78 | 0 | 71.37 → 99.46 | 0.541 → 0.558 | 100.0 / 47.2 |
| robocasa_layout06_style01 | 7 | 10 | 34.62 → 0.00 | 8 → 0 | 75 | 0 | 114.13 → 126.31 | 0.557 → 0.587 | 100.0 / 36.1 |
| robocasa_layout07_style07 | 6 | 10 | 22.22 → 0.00 | 6 → 0 | 67 | 0 | 20.91 → 83.08 | 0.601 → 0.587 | 100.0 / 37.4 |
| robocasa_layout08_style01 | 5 | 10 | 5.56 → 0.00 | 4 → 0 | 6 | 0 | 48.08 → 48.08 | 0.602 → 0.604 | 100.0 / 52.5 |
| robocasa_layout09_style09 | 8 | 9 | 52.73 → 5.45 | 8 → 2 | 81 | 80 | 157.53 → 202.04 | 0.519 → 0.520 | 100.0 / 50.2 |
| robocasa_layout10_style01 | 5 | 10 | 25.00 → 0.00 | 5 → 0 | 40 | 0 | 102.18 → 109.82 | 0.539 → 0.562 | 100.0 / 77.2 |

汇总（P5 独立复评，9 场景；`runs_p8/p5/*/evaluation/metrics_p5.json`）：

- **P-Pen（论文口径对计数）**：中位 25.0% → **0.0%**；均值 27.17% → **1.37%**；
  9/9 场景 P-Pen 下降（无上升）。最大残余 layout09 5.45%（2 个对象，均 intra-object
  link 对）；layout04 3.30%（1 对象 oven_microwave_stack，57 条 unresolved 全为
  intra-object 对）。**① 完成判据成立（rest 口径）**——且对象数 10/10（或 9/9）保持。
- **穿透对象数（rest）**：≤1 的场景 6/9（layout04 1、05/06/07/08/10 0；layout02 4、
  layout03 3、layout09 2 残留，多为 intra-object 对或区间外残余）。rest 口径未达
  8/9；终评按 F6② 全状态并集判定。
- **OCD**：均值 84.78 → **107.60 cm（上升 26.9%）**：修复平移以 2.5–50 cm 的信任
  区间位移解开穿透，但把对象移离了 GT 中心（layout07 20.9→83.1、layout03 86.3→128.4、
  layout09 157.5→202.0 最明显），摆位精度下降；Obj@25% 0.144→0.133、Pair@10cm 同
  0.0038。**③ OCD 下降 ≥30% 未达（方向相反），如实报告，不改门槛**。
- DINOv3 均值 0.565→0.577（微增，属网格/渲染噪声级）；Closed 主口径 100%（保持）；
  v1 P-Pen 均值 48.89→48.89（无变化：v1 口径按对象级部件自交计数，与平移修复的
  跨对象对减少无关；intra-object 部件自交仍存）。
- 交付覆盖惩罚 Closed：P3 52.5% → P5 52.5%（对象全部保留，无覆盖崩塌；与否决草稿
  的 0.1–35.6% 形成对照）。

## 3. 注入验证（`repair_v2_injection.py` → `runs_p8/p5/injection/summary.json`）

| 指标 | 结果 | 门禁 | 判定 |
| :--- | ---: | ---: | :---: |
| 故障例 | 18 | ≥15 | 通过 |
| 负样本 | 18 | ≥15 | 通过 |
| 检出率 | 18/18 = 100% | ≥95% | 通过 |
| 修复后无穿透率 | 18/18 = 100% | ≥90% | 通过 |
| 负样本误修 | 0 | =0（硬） | 通过 |

## 4. 单元测试与归因

- `tests/unit/metrics/test_repair_v2.py`（合成穿透对修复/负样本零移动）+ P5 相关
  单测通过（见 `docs/phase8/metrics_vs_paper.md` 更新）。
- **归因**：P5 仅做 rest 穿透对平移修复，零模型调用；独立复评只开 P5 改动
  （相对 P3 full）。摆位变差（OCD 上升）与 P-Pen 下降是同一信任区间平移的直接
  权衡，不是测量改善；flagged 的 depth-region fallback 测量对象未被移除、其测量
  根因（SAM3 多视图关联失败）不在 P5 能力内修复，故如实保留并在 F5 差距分解中
  归入「测量失败」主因。
- **F6 终评（P7，配对 P3 full 基线，`runs_p8/p7/final_gate.json`）**：
  - ① 论文口径 P-Pen：rest 主列基线中位 25.0% → final 中位 **0.0%**（下降 100%
    ≥50%，≤10%）；全状态并集对计数口径（`eval_ppen_union.py`，
    `evaluation/ppen_paper_union.json`）基线中位 25.0%（均值 31.60%）→ final 中位
    **3.81%**（均值 3.63%，下降 84.8%）→ **① 两口径均通过（诚实，对象全部保留）**。
  - ② 全状态集并集穿透对象数 ≤1 的场景：final 逐场景计数
    `[5, 9, 3, 3, 3, 0, 0, 2, 0]`（layout02..10）→ **3/9**（仅 layout07/08/10 达标）
    < 8/9 → **未达**。全状态并集高于 rest（部分对象在关节摆动/协议态下与邻体
    或自身 link 相交），这是 F6② 设计所要求的口径。
  - ③ OCD 全 9 场景均值 84.78 → **107.60 cm**（**+26.9%**，非下降 ≥30%）→ **未达**。
  - **F6 总判定：未达（硬）**。软目标：P-Pen 中位≤1% 达到（0.0%）；OCD≤20 cm
    未达（107.60）；v1 delta ≥44.74 pp 未达（w/o both→full = −1.11 pp）。
- 详见 `docs/phase8/acceptance_report.md`。
