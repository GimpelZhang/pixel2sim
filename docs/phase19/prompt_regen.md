# Phase 19 P1 · 分割提示再生 + 重分割（F1）

- 日期：2026-12-27；执行：`p2s_worker19`；设计：`p2s_design`。
- 开关：`P2S_PROMPT_REGEN`（默认关）；独立常量 `LOW/HIGH` 等见门禁。
- 计划：`~/robot/pixel2sim_phase19_plan.md` §1 F1 / §6；冻结定义：`docs/phase19/specs.md`。

## 1. 方法

1. **每场景 1 次规划调用**（gpt-6-luna，`src/p2s/perception/prompt_regen.py`）：
   16 张运行期 RGB 视图（768 px）+ 运行期 plan（object_id/category/description/
   原 segmentation_prompt/free）→ JSON `{scene_id, objects:[{object_id,
   regen_prompt, instance_of}]}`。提示措辞规则 v2：短语优先（≤8 词）、可见属性+
   稳定器具锚、避免长复合空间从句、禁否定词、禁图像方位词。GT-free：不读 GT 任何产物。
2. **校验与回退**：缺对象条目 / `instance_of` 指向不存在或自身 / 词数>8 / 否定词 /
   图像方位词 / 未 object-anchored / 重复 prompt → 回退原 segmentation_prompt 并逐项记
   `fallback_reason`；调用失败 ≤2 次重试后记负结果整场景沿用原提示。
3. **本地 SAM3 重分割**：按最终提示对 16 视图重推理（同一 checkpoint `/mnt/E/pixel2sim/
   models/sam3/sam3.pt`、confidence 0.5），写 `objects/<oid>/evidence/mask_regen/<view>.npy`；
   原 `evidence/mask/` 保留可比。
4. **测量链 loader**：`P2S_PROMPT_REGEN` 开启时统一经 `resolve_masks()` 读
   `evidence/mask_regen/`（优先；逐视图非空判定）；缺失/空掩码视图回退
   `evidence/mask/` 并记 `mask_source`（per_view + counts + mask_sha256 + 原/新目录哈希）；
   `facts.json` 写 `mask_source`+provenance。接入 `backend.measure` 与 `recheck`。
5. **现链交付（delta-transplant，P17 先例同构；设计批准）**：
   - 同一确定性链（深度 scale/offset 对齐 → `associate_measure` 关联+雕刻 →
     低置信/单视图 `remeasure_from_evidence` recheck → box）分别在 **原掩码** 与
     **loader 掩码** 上运行，得 `raw_orig` / `raw_new`；
   - `delta = raw_new_center − raw_orig_center` 平移到 base arm 已精化 facts/pose
     （bbox/pose 平移；保留 OBB 朝向、尺寸精修与交付链；`update_scene_object_poses` 更新
     `scene.xml`，外观/结构保留）；
   - 披露条件 (a)：`raw_new` 与 `raw_orig` 盒任一轴相对变化 >20% → 记
     `size_shift_untransplanted` 并计数（残余误差不得归因掩码机制）；
   - 披露条件 (b)：记录 `|raw_orig_center − base_arm_stored_refined_center|` 分布；中位
     >0.3 m 即停下报设计；
   - 防 trust-drop：无任何非空 regen 掩码或链失败 → 保留原测量/facts 并标 untrusted
     （记录原因）；对象集不变、不删除/合并不静默。
6. **掩码门评测**（`tools/phase19/mask_gates.py`，评测侧）：
   - (a) 同类邻接对（GT 盒中心水平距 ≤1.5 m；`_category_compatible` 双向）2cm 体素占据
     IoU（掩码+GT 深度/GT 相机反投影）均值 ≤0.25 且 P90 ≤0.35；跨类邻接对另列无门；
   - (b) 跨视图一致率：逐对象非空视图两两重投影 IoU 中位，聚合中位 ≥0.80（同页披露
     通过对象比例）；
   - (c) 召回门 v2（P0 amendment A1）：评测侧 GT 可见表面覆盖率
     `recall(o)=|GT 可见点被 SAM 掩码 2cm 最近邻覆盖|/|GT 可见点|`，逐对象
     `recall_new ≥ recall_old`；聚合报 median 与退步对象数；非空视图数/可见点数仅披露。

## 2. 命令

```bash
# CP0b（layout05 单场景预检；含 1 次规划调用，计入 P1 预算）
P2S_RUN_NETWORK=host tools/run.sh python tools/phase19/prompt_regen_arm.py cp0b
# 其余 8 场景（复用 layout05 plan_regen 与 arm）
P2S_RUN_NETWORK=host tools/run.sh python tools/phase19/prompt_regen_arm.py build --scenes all
tools/run.sh python tools/phase19/prompt_regen_arm.py eval
tools/run.sh python tools/phase19/prompt_regen_arm.py summaries
```

## 3. 结果（2026-12-28）

### 3.1 CP0b（layout05 单场景预检）

- attempt1 FAIL（pass_bleed 0.4 / consistency 0.0 / recall 0.333，max 0.4≤0.5）：规划调用生成
  措辞含短横线复合词（`light-counter…`/`purple-counter…`）且缺主名词，SAM3 零响应；设计裁定
  =实现修正（措辞规则 v2 模板 + 主名词封闭表 + 禁短横线 + 校验失败自动重试 1 次 +
  `prompt_near_probe_literal` 计数 + N 口径修正）+ 一次性复测（归档 `runs_p19/p1/archive_attempt1/`）。
- attempt2 **PASS**：planning 1 call（18.26s）+ SAM3 51.16s = 69.42s ≤900s；10/10 valid，
  validation_retry 未触发，near-probe=0，soft>8=0；`pass_bleed=9/15=0.600`（winning gate=
  bleed，primary_gate_not_passed=false）；`pass_consistency=0.0`、`pass_recall=0.4`；
  A5 仪器勘正后零调用重算 consistency median 0.046→0.650，pass_consistency 0→0.5，
  CP0b 仍 PASS；eligible GT 分母落实（layout05 eligible 1/4）。

### 3.2 P1 全量 arm build（9 场景）

- planning calls 合计 **11**（9 场景各 1，layout04/layout08 各 1 次 validation retry；预算
  典型 10/worst 27 内）；全部场景 10/10 entries valid，prompt fallback=0，near-probe=0，
  soft>8=0；墙钟 per scene 96–115s。
- arm build：objects 91，changed 79，`size_shift_untransplanted=42`，fallback/untrusted 8
  （8 对象无任何非空 regen 掩码 → 整对象回退原测量并标 untrusted：layout03 dishwasher、
  layout04 perimeter_base_cabinets/wall_cabinets、layout07 p3_range_hood、layout08
  dishwasher/kitchen_island、layout09 range_hood、layout10 microwave）；gt_free verified；
  arm symlink-free；sources unchanged。
- 应用保真度：掩码视图 1456 = regen 564 (38.7%) + fallback original 892 (61.3%)；
  87/91 对象含回退视图；4 对象全 regen；8 对象零 regen（混合掩码=保守测试，不给未分割
  视图记功）。
- A6 披露：`raw_orig` vs base stored refined center n=91 median **0.423m**（mean 1.009，
  p90 2.984）≤ 修正锚 0.7613m（clean_chain raw→refined 位移中位）→通过（非漂移；
  原 0.099/0.3 锚为量纲错配）；delta |raw_new−raw_orig| 全体 median 0.107 / p90 2.818，
  size_shift=T 1.45 / F 0.005；`delta_direction_sanity` 主口径 **31/91=0.341 ≤0.5 →
  预警**（aligned+mapping 口径 36/77=0.468）。

### 3.3 F1 掩码三门 + 召回门 v2（修后评测器；pass=false）

| 门 | 值 | 阈值 | 判定 |
| :--- | ---: | :---: | :--- |
| 渗漏 IoU mean（110 同类邻接对） | 0.1274 | ≤0.25 | PASS |
| 渗漏 IoU P90 | 0.4309 | ≤0.35 | FAIL（基线 0.387 恶化） |
| 跨视图一致率 median（A5） | 0.6498 | ≥0.80 | FAIL（eligible 37 中 17≥0.8） |
| 召回门 v2（eligible 37） | median new 0.4148 / old 0.4104，退步 9 | 逐对象不减 | FAIL |

eligible 分母：included 56 → eligible 37，非合格 19 排除；no_gt_counterpart 不进 F1 比率。
退步对象 9（见 `runs_p19/p1/mask_quality_gates.json`）。

### 3.4 两态增量与护栏

| 指标 | off/基线 | on P1 | delta |
| :--- | ---: | ---: | ---: |
| Obj@25 full | 0.344444 (31/90) | 0.200000 (18/90) | −0.144444 |
| Pair@10cm full | 0.057591 | 0.013932 | −0.043659 |
| OCD cm | 79.2925 | 126.7605 | +47.4679 |
| 覆盖固定分母 | 47.9124% | 49.9675% | +2.0551pp |
| DINOv3 | 0.661369 | 0.659136 | −0.002233（≥地板0.658462） |
| 残差份额 | 0.81927 | 0.84019 | +0.020921 |

- 五项护栏 failed = [obj, pair, ocd, delivered_arm_dinov3]；`adopted=false`；
  `delivery_arm_inclusion=not_adopted_guardrail_rollback`。
- 分层披露（A6；GT 分组按 mapping0：shifted 20 / non_shifted 26 / mixed 10 / unscoped 34）：
  shifted 组 Obj 0.40→0.05、Pair 0.5→0、OCD 100.68→162.59、覆盖 48.09→37.39%；
  non_shifted 组 Obj 0.577→0.5、Pair 0.188→0.125、OCD 64.90→64.63、覆盖 33.44→28.55%；
  两组皆未获益（shifted 回退更大）；mixed/unscoped 数值见 `prompt_regen_summary.json`。
- 失败归因三分：①机制无效（三门未过、覆盖+2.06pp 但 Obj −13）；②部分生效（87/91 混合
  掩码，38.7% 视图为新分割）；③一阶近似失真（42/91 size-shift，delta 中位 1.45m）。
  全强度测试（全视图 regen 无回退）列为未来线，不在 P19 内复测。
- 子集分解（零调用，`runs_p19/p1/subset_decomposition.json`）：
  - all_regen 4 对象：delta 中位 0.0107；方向改善 2/4=0.50；raw box Obj pass (mapped GT)
    2/4→2/4（Δ0）；delivered Obj pass 3→3（Δ0）；
  - zero_regen 8 对象（全回退对照）：delta=0；方向改善 0/8；raw pass 1/7→1/7（Δ0）；
    delivered 4→2（Δ−2，来自其它对象移位后的分配竞争）；
  - mixed 79 对象：delta 中位 0.247；方向改善 29/79=0.367；raw pass 16/66→19/66（+3）；
    delivered 38→19（−19）。
  判读：全强度组（4 全 regen）亦未带来 Obj 改善，机制无效为主因；部分生效与一阶近似为
  背景/次生边界；三分列入负结果索引。

