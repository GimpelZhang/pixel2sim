# Phase 19 验收报告（实例掩码再生与证据自适应链）

- 日期：2026-12-28；执行：`p2s_worker19`；设计判读：`p2s_design`；用户授权：按 Plan 执行、按
  Plan 建议决策（2026-12-27）；archive_override 入 `docs/phase19/p0_freeze.json`。
- 计划：`~/robot/pixel2sim_phase19_plan.md` v2（sha256 `b7fc7c36…`，size 27837）。
- 运行根：`/mnt/E/pixel2sim/runs_p19/`；回归：`/mnt/E/pixel2sim/regression_p19/`。
- 仪器零切换（semantic_v2 + Umeyama）；GT-free 运行期；纹理口径 v2。

## 0. 判定摘要（两层，未达如实）

| 层 | 结论 |
| :--- | :--- |
| 机制层 F1（P1 提示再生+重分割） | **未达 + 已实现未采纳**：三门/召回门全败（P90 0.4309>0.35、一致性 0.6498<0.8、召回退步 9/37）；护栏 [Obj,Pair,OCD,DINO] 拒（Obj −0.1444/−13，OCD +47.47） |
| 机制层 F2（P2 证据自适应链，off=base） | **未达 + 已实现未采纳**：误判率 fp 0.4902 / fn 0.6000 双向 >0.20；护栏 [Obj,Pair,OCD] 拒（Obj −0.1000/−9，OCD +14.87） |
| 机制层 F3（P3 条件残余补全） | **条件未触发**（P1/P2 均未采纳；触发式不改）→ 未运行，如实记 `triggered=false` |
| 档线层 | Obj 0.3444（31/90）<0.42；DINO 0.661369 ≥0.65 → **未达论文基线档** |
| 交付臂 | 采纳集 ∅ → 离线基臂 `runs_p17/p0/off_arm_repaired`（真实域 v11 沿用免重跑） |
| F4 归档 | archive_checklist 34/34、D1 最终 compare ok、真实域不回归、收官 v9、Phase 20 建议 archive → **PASS**（`final_gate` F4=true；merge `6b5d10f`，已推送 origin） |

## 1. P0（五诊断+清洗扩基线+探针+冻结）

- **CP0 分支 A**（设计复核通过）：渗漏对 20≥8（同类邻接对 2cm 体素 IoU>0.25；含同 GT
  shared 对并标记；layout05 10、layout09 3、layout03 2、layout06 2、其余 1；layout02 0）；
  prompt_audit 无消歧比 20/20=1.0≥0.5；P0-5 本地 SAM3 探针 4/4 可变（3 渗漏对 pair IoU
  0.891/0.889/0.820→0.187/0.501/0.011；对照对 0.003→0.025 记 prompt-risk）。
- **clean_chain（P0-3）**：干净 1:1 连接 40 GT；good 34；**N_dest=14**（delivery 主口径）、
  N_dest_measured=19；位移 |delivery−simple| 0.172/0.448/1.317 m；|measurement−simple|
  0.761/1.384/4.132 m；残差 center 桶 20（原 26）≥8 武装 → **情形甲**（桥表区间 +4~+14，
  Obj 0.3889–0.5000）。
- **arm2_decomposition**：ARM1 good 71；ARM2 20/90；fail 70 = no_plan_link 31（真实规划/
  映射覆盖缺口：29 结构 GT 子实体 + 2 free box 缺 off 臂 body，单列 `no_plan_link_rows.json`）
  + 掩码类 39（empty 1 / same_class_bleed 7 / cross_class_bleed 9 / low_recall 16 /
  non_bleed_centroid_offset 6 / other 0）；敏感性：pure SAM 20/90、空视图回退 depth_region
  8/90（更差）；3 个 no_plan_link GT 经合并 assignment 通过单列。三分列：掩码 39 / 链 14 /
  结构 31。
- **clean_chain 失败归因（A6 锚点修正）**：raw_orig vs base stored median 0.423 ≤0.7613；
  size_shift_untransplanted 42/91；delta_direction_sanity 31/91=0.341 预警。
- **cleaning_baselines（P0-4）**：扩 5 方向；arm2 raw 20→best neighbor_mask_subtract 25
  (+5)、depth_gate 24；arm3 raw 19→best depth_gate 23 (+4)、neighbor 20；cross_view_majority
  有害（17/9）；**封存为探针**（均 <+7），neighbor_mask_subtract 记后续可选后处理候选。
- **arm2_identity_check.json 补齐**：identity 17/90、assignment 20/90、differing 9。
- **零可见点对象** 3（layout06 p3_sink、layout09 countertop_microwave、layout10 refrigerator）。
- **冻结**：`docs/phase19/p0_freeze.json` 9 文件 + 25 attached；verify ok（5 frozen + 8
  attached amended，见 §5）；off 臂复现 exact（9 指标 delta=0、DINO delta=0、passed）。
- **D1 基线**：worktree@`b5ca3ff`，run1/run2 各 842 passed/30 skipped/0 failed，compare ok。
- **P0 amendments**：A1 召回门 v2（GT 可见表面覆盖率，逐对象不减）；A2 措辞规则 v2；
  A3 清洗封存；A4 三分列口径；A5 跨视图一致率仪器勘正（遮挡感知精确率 + eligible GT
  分母；P0-5 重算 0.93–0.99；CP0b 重算 0.046→0.650 仍 PASS）；A6 P1 披露口径。

## 2. F1（P1 提示再生+重分割）

- 实现：`src/p2s/perception/prompt_regen.py`（每场景 1 planning call gpt-6-luna、schema
  校验+自动重试 1 次、主名词封闭表/禁短横线/全文约束、near-probe 标记、loader 优先
  evidence/mask_regen 逐视图回退原 mask 并记 mask_source+sha256）；measurement loader
  接入 `backend.measure`/`recheck`；交付 delta-transplant 至 base 已精化 facts/pose
  （外观/OBB/交付链保留）。
- CP0b：attempt1 FAIL（短横线复合词/无主名词零响应）→ 实现修正后 attempt2 **PASS**
  （planning 1 call 18.26s + SAM3 51.16s = 69.42s≤900；pass_bleed 0.600、winning bleed；
  pass_consistency 0.5（A5 后）、pass_recall 0.4）。
- 全量：9 场景 91 对象；11 planning calls（layout04/08 各 validation retry 1 次）；
  10/10 valid，0 prompt fallback；changed 79；fallback/untrusted 8；size_shift 42；
  应用保真度 regen 564/1456 (38.7%)、87/91 混用、4 全 regen、8 零 regen。
- 掩码门：bleed mean 0.1274 PASS / P90 0.4309 FAIL；一致性 0.6498 FAIL（eligible 37 中
  17≥0.8）；召回 v2 eligible 37、median new .4148 vs old .4104、退步 9 FAIL。
- 两态：Obj 0.2000（−0.1444/−13）、Pair 0.01393（−0.0437）、OCD 126.76（+47.47）、
  覆盖 49.97%（+2.06pp）、DINO 0.659136（−0.00223，≥地板）、残差 0.84019；护栏 4 项失败；
  adopted=false。
- 子集分解：all_regen 4 对象 Obj raw pass 2→2（Δ0）、方向 2/4；zero_regen 8 对照 delta 0；
  mixed 79 raw pass +3 但 delivered −19。
- 失败归因三分：①机制无效为主（direction 0.341、非 shifted 组亦退、P90 反超）；
  ②部分生效（38.7% regen、87/91 混用）；③一阶近似边界（size_shift 42、delta 1.45m 级）；
  全强度测试列未来线。
- 文档：`docs/phase19/prompt_regen.md`。

## 3. F2（P2 证据自适应链，off=base）

- 实现：`src/p2s/measurement/evidence_adaptive.py`（冻结 trust 三条件、simple_box 5/95
  写 facts、<32 点回退+untrusted、跳过 prior_calibration 尺寸膨胀/scale_refit/box_refit
  二次修正、保留 OBB 朝向与交付姿态写入；默认关；单测双路径+默认关）。
- arm build（off=base）：trust 49/91、simple_box 使用 49、pose changed 49、lt32 fallback 0；
  gt_free/ symlink guard pass。
- 误判率（mapped GT 56）：good5/bad51；fp 25/51=0.4902、fn 3/5=0.6000 → 双向 FAIL。
- 两态：Obj 0.2444（−0.1000/−9）、Pair 0.01235（−0.0452）、OCD 94.165（+14.87）、
  覆盖 48.07%（+0.158pp）、DINO 0.664867（+0.00350）、残差 0.82396；护栏 3 项失败；
  adopted=false。trust∩渗漏分层：trust_bleed GT2 Obj 1.0→0.5；trust_clean GT21
  Obj 0.714→0.381、OCD +45.03；untrusted GT22 Δ0。
- 文档：`docs/phase19/evidence_adaptive.md`。

## 4. F3（P3 条件残余补全）

- 触发式 `P1/P2 adopted AND residual_center_bucket≥8` 未满足（P1/P2 均未采纳）→
  `triggered=false`，不运行；零可见点名单 3、残差桶 20、模块与先验已就绪；
  `docs/phase19/residual_completion.md`。

## 5. P4/P5（交付臂、真实域、D1、收官 v9）

- 交付臂=base（采纳 ∅）；delivery_arm_changed=false；真实域 v11 沿用：C5 4/5、
  lighting 5/5（0.0760）、ΔE 37.6273 ≤37.63 passed。
- 账本：`runs_p19/p5/{mechanism_summary,negative_results_index,budget_receipts,
  migration_matrix,clean_sixth_check,arm_build_symlink_guard,phase20_recommendations,
  closeout_summary}.json`；预算 receipts=11（≤1000；P0/P2/P3/P4 模型调用 0，GPU 本地墙钟
  入 mask_regen 报告）。
- 收官 v9：`docs/phase19/closeout_assessment_v9.md`（头条：链是噪声补偿器 + 双墙续章；
  三列终表、四臂预算终表、增量两态、两层判定、证伪链更新、P13 只读并列记录）。
- Phase 20 双建议：continue/intermediate 未触发；**archive 触发**（净增 0，采纳 ∅）。
- D1 最终：见 `docs/phase19/p0_d1.md` 与 `regression_p19/final/comparison.json`。
- 合并完成（2026-12-28）：`phase19` → `main` `--no-ff` merge commit **`6b5d10f`**
  （author GimpelZhang）；`final_gate.json` F1/F2/F3=false 如实、F4=true、archive 34/34；
  `closeout_summary.json` merged=true、merge_commit `6b5d10f`、d1_compare_ok=true；
  origin 推送 main + phase19。
- 机制计数：P15–P19 **17 机制全拒**（P15 3 + P16 4 + P17 4 + P18 4 + P19 2；
  合成口径 12 列 + P19 P1/P2），名单见 `runs_p19/p5/mechanism_summary.json::all_rejected_mechanisms_17`。
