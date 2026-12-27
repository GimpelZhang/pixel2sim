# Phase 19 P2 · 证据自适应链（F2）

- 日期：2026-12-27；执行：`p2s_worker19`；设计：`p2s_design`。
- 开关：`P2S_EVIDENCE_ADAPTIVE_CHAIN`（默认关）；实现：`src/p2s/measurement/evidence_adaptive.py`。
- 两态：off=**P1-on**（`runs_p19/p1/arms/p1_prompt_regen`）；on=P1+P2
  （`runs_p19/p2/arms/p2_evidence_adaptive`）；增量归因按 P18 §6 规则。

## 1. 方法

- **单一分派点**：facts 生成后按开关与 `trust(o)` 分派（`dispatch_adaptive_facts`）：
  - `trust(o)`（运行期 GT-free，冻结）：
    `(非空掩码视图数 ≥3) AND (非空视图两两重投影 IoU 中位 ≥0.6)
    AND (运行时投影凸包内掩码像素占比 ≥0.5)`；
    凸包占比定义：对对象全部非空视图掩码+深度反投影点云取 3D 凸包，投影到每个非空
    视图得 2D 凸包多边形，计算该视图掩码像素中心落在多边形内比例，取非空视图中位；
  - **trust 路径**：`simple_box` facts writer（运行期可见点 5/95 百分位盒；总点数 <32 →
    回退原链 + `untrusted`）；写 facts（bbox/source/confidence/evidence_adaptive），
    f it 平移 `delta = new_box_center − old_facts_center`，`update_scene_object_poses`；
    跳过：prior_calibration 尺寸膨胀、scale_refit、box_refit 二次修正；保留：OBB 朝向
    估计（原 facts 的 yaw/obb 字段不改）与交付姿态写入；
  - **非 trust 路径**：保持 P1 原链 facts/pose 不变。
- **防 trust-drop**：对象集不变；points<32 回退对象保留原测量并标 untrusted；
  non-trust 对象不删除/合并。
- **误判率（评测侧，GT 仅评测侧）**：好证据 = GT 可见率 V≥0.4 且运行期 simple-box
  中心（经 Umeyama 对齐）误差 ≤ Obj@25 容差；坏证据 = 其余。
  `fp_rate = |坏判可信|/|坏|`、`fn_rate = |好判不可信|/|好|`；两向分别 >20% → P2 回退。
- **采纳语义**：`adopted = guardrail_all5_pass AND obj_delta > 0`（增量 obj_delta 对
  off=P1-on）；误判率两向 ≤20% 为正向门；Obj 增量=0 记中性不采纳。

## 2. 命令

```bash
tools/run.sh python tools/phase19/evidence_adaptive_arm.py all
```

## 3. 结果

（P2 完成后填入：arm build 统计、trust 分布、误判率两向、两态增量（vs P1-on / vs 基线）、
五项护栏、采纳判定。）
