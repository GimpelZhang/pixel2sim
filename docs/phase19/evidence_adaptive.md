# Phase 19 P2 · 证据自适应链（F2）

- 日期：2026-12-27；执行：`p2s_worker19`；设计：`p2s_design`。
- 开关：`P2S_EVIDENCE_ADAPTIVE_CHAIN`（默认关）；实现：`src/p2s/measurement/evidence_adaptive.py`。
- 两态：**off=base**（`runs_p17/p0/off_arm_repaired`；P1 被拒 → 回退组合 off 平移到 base，
  设计裁定 2026-12-28）；on=base+P2（`runs_p19/p2/arms/p2_evidence_adaptive`，在 base
  原掩码上运行 trust 代理与分派；P1+P2 组合臂跳过，非交付候选）。
- 期望口径（设计裁定 2026-12-28）：clean_chain 的 N_dest=14 为 **GT 掩码（好证据）口径**；
  base SAM 掩码下好证据集合不同，**P2 保守期望下调为 +0~+7**（原 +7~+12 保留为 GT 世界上界
  注记）。风险：**trust ≠ 无渗漏**（一致但渗漏的掩码跨视图自洽、可被判 trust）；报告按
  trust∩渗漏对成员 vs trust 干净对象 vs 非 trust 分层报 delta。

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

## 3. 结果（2026-12-28）

- arm build（off=base；on=P2_ARM）：91 objects，trust **49**（53.8%）/ untrust 42；
  per-scene trust 3–8；simple_box 使用 49、pose changed 49、points<32 fallback 0；
  gt_free verified；symlink-free；sources unchanged。trust 使用运行期 evidence/depth +
  object cameras + 冻结三条件（设计侧独立预测 47/91 用 GT depth/views 且未含凸包项，
  差 2 已披露）。
- 两态（off=base / on=base+P2）：

| 指标 | off/基线 | on P2 | delta |
| :--- | ---: | ---: | ---: |
| Obj@25 full | 0.344444 (31/90) | 0.244444 (22/90) | −0.100000 |
| Pair@10cm | 0.057591 | 0.012346 | −0.045246 |
| OCD cm | 79.2925 | 94.1650 | +14.8725 |
| 覆盖固定分母 | 47.9124% | 48.0704% | +0.1580pp |
| DINOv3 | 0.661369 | 0.664867 | +0.003498 |
| 残差份额 | 0.81927 | 0.82396 | +0.004690 |

- 护栏 failed = [obj, pair, ocd]；coverage/DINO 改善；`adopted=false`；
  inclusion=not_adopted_guardrail_or_misjudgment_or_delta_rollback。
- 误判率（评测侧，mapped GT n=56）：good 5 / bad 51；**fp_rate=25/51=0.4902**、
  **fn_rate=3/5=0.6000**，两向均 >0.20 FAIL。
- trust∩渗漏分层两态（plan objects trust_bleed 9 / trust_clean 40 / untrusted 42；
  GT 分组 2/21/22 + mixed 11 + unscoped 34）：trust_bleed GT2 Obj 1.0→0.5、OCD
  101.84→35.60、覆盖 −19.18pp；trust_clean GT21 Obj 0.714→0.381、Pair 0.25→0、
  OCD 62.80→107.83、覆盖 −7.50pp；untrusted GT22 原链不变 Obj/Pair Δ0（OCD +1.77、
  覆盖 +1.36pp 来自分配竞争）。结论：trust_clean 亦大幅回退，simple_box 直通对 base
  掩码整体为负效应；P2 机制未达 + 已实现未采纳。
