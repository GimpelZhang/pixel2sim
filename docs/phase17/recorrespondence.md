# Phase 17 P2b · 重对应/重定位（F2b，主攻）

- 任务：F2b `p2b_recorrespondence`；预注册：交换+中心桶合计 −5~−15、Obj +0.04~+0.12。
- 实现：`src/p2s/scene/recorrespondence.py`（默认关 `P2S_RECORRESPONDENCE`）。
  - 候选 = **已观测掩码**（每场景所有对象 evidence mask bundle 经 P1 风格 2D 跨视图
    绑定得到的 identity cluster；含 carved 3D box、binding_score、外观直方图）；
  - 评分 = 0.50 × 几何尺寸相似度（实例 visual 局部 extents vs 候选 3D box size）+
    0.35 × 外观相似度（实例自身 dominant profile vs 候选）+ 0.15 × 候选内部一致性；
  - 全局确定性贪心一对一匹配（实例/候选各至多一次；tie-break 按 id）→ **不删除/
    不复制/不合并**；仅当分配候选 ≠ 自身候选且分数超过 own + 0.05 时重绑定；
    无候选/无外观 profile → explicit untrusted + 保留原测量；
  - 重绑定后 facts bbox = 候选 3D box；fit pose 平移 delta 落到新盒中心（场景尺度
    位移，独立于 P2a ±0.2 m 界）；写 `recorrespondence.json` + 迁移矩阵 + 行级 ledger。
- 臂构建（`runs_p17/p2b/arms/p2b_recorrespondence`；独立物化无 symlink、源未变；
  watchdog `p17-p2b-arm-build2` rc=0 132.2 s）：candidate 数 9–11/场景；**8
  rebound**（layout02 rear_base_cabinets、layout03 back_wall_base_cabinets/
  upper_wall_cabinets、layout04 perimeter_base_cabinets、layout06 p3_sink_cabinet_run、
  layout09 sink_counter/upper_cabinets/oven_microwave_stack）、3 untrusted（layout06
  p3_sink、layout09 countertop_microwave、layout10 refrigerator）保留原测量、
  79 kept；防 trust-drop 检查 9/9 passed（实例集合不变、候选唯一、untrusted 有
  reason）；GT-free scan 9/9 通过。
- 两态结果（off=`runs_p17/p0/off_arm_repaired`；on=上述臂；`arm_eval_p2b_recorrespondence.json`）：

| 指标 | off（P16 冻结） | on | Δ |
| :--- | ---: | ---: | ---: |
| 全量 Obj@25% | 0.344444 | 0.300000 | **−0.044444** |
| 同集 Obj@25% | 0.526316 | 0.456140 | −0.070175 |
| 全量 Pair@10cm | 0.057591 | 0.047490 | **−0.010101** |
| 同集 Pair@10cm | 0.103448 | 0.086207 | −0.017241 |
| OCD full (cm) | 79.292509 | 85.609016 | **+6.316507** |
| OCD same-set (cm) | 81.781758 | 86.707442 | +4.925684 |
| 测量残差份额 | 0.819270 | 0.821243 | +0.001973 |
| 固定分母覆盖 | 47.912415% | 48.559029% | **+0.646614 pp** |
| 邻接中位 (m) | 1.289822 | 1.084198 | −0.205624 |
| Scene DINOv3 | 0.6613692 | 0.6620727 | +0.000704 |

- 护栏：失败 [Obj, Pair, OCD] → **回退「已实现未采纳」**；F2b 机制层未达如实。
  预注册未达：wrong_assignment 合计 55→59（exchange 31/center 28，+4；桶诊断
  `runs_p17/p2b/recorrespondence_summary.json::assignment_bucket_eval`）；区间不
  修订。覆盖 +0.647pp 与 DINO +0.0007 改善如实披露但不抵消护栏。
- 轻量归因（`identity_binding_attribution.json::p2b_light_attribution`）：8 个重绑定
  逐个 from/to、old/new score、old/new center 位移；new wrong assignments 逐行。
- 门禁输入：`runs_p17/p2b/recorrespondence_summary.json`。
