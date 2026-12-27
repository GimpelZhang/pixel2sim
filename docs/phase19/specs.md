# Phase 19 · P0 规格附录（设计会话出品；定义冻结，与桥表同批）

- 日期：2026-12-27；设计：`p2s_design`；执行 `p2s_worker19` 誊入 `docs/phase19/specs.md` +
  机读 `runs_p19/p0/specs.json`（入 `p0_freeze.json::attached_files`，带哈希）。
- 性质：**定义冻结**（非阈值变更）。冻结后口径 bug 修正走 amendments（只修不放宽）。

## 1. clean_chain 干净链毁损诊断（P0-3）

### 1.1 干净 GT↔plan 连接

```
mapping0 = _plan_to_gt_mapping(...)                 # P13 同源，semantic_v2
exclude  = flaw_1_fallback_ids (11 非 free)          # oracle_arm_audit.flaw_1
         ∪ flaw_2_shared_groups (16 组/37 对象)      # oracle_arm_audit.flaw_2
m1       = {(p,g) ∈ mapping0 : p ∉ exclude and g ∉ exclude}
# 强制 1:1：同 g 多 p 时保留 |box_center(p) − gt_center(g)| 最小者（并列按 p 的 id 稳定序）
# 被弃行记 "multi_mapped_excluded"（逐行披露，不静默）
```

### 1.2 两级链口径

| 级 | chain 输出取值 | 说明 |
| :--- | :--- | :--- |
| measurement | `oracle_p1/<scene>/objects/<plan_id>/facts.json::bbox`（经 `_alignment` 变换到 GT 系） | 测量链产物 |
| delivery | `oracle_perception` 交付位姿中心（predicted_object_boxes 口径） | 评测所见 |

- **good evidence（ARM1 同法）**：GT 可见点（`_gt_masks_for_scene` points）5/95 百分位盒中心，`|c − gt_center| ≤ max(0.25×diag, 0.10)`。
- **N_dest（主口径）** = `good ∧ ¬delivery_pass`（delivery 级）；**N_dest_measured** = `good ∧ ¬measurement_pass`（辅报）。
- 位移分布：`|chain_center − simple_center|` 的 median / mean / p90，两级各一份。
- 产物：`runs_p19/p0/clean_chain.json`（逐对象行含 mapping 来源、exclusion 标记、两级 pass/fail）。

### 1.3 情形触发线（§4.2 用）

`N_dest ≥ 5 → 情形甲`；`N_dest ≤ 1 → 情形乙`；`2–4 → 中间带`（P2 区间按 N_dest×[0.5,0.8] 公式代入，两情形区间同页披露；**公式与折扣不改**）。

### 1.4 F3 残余中心桶

`residual_center_bucket` = `extent_attribution.json` 55 行中 `bucket == center_error`（26 行）经 §1.1 干净连接过滤后的行数；产物记逐行 id。

## 2. bleed_pairs / prompt_audit（P0-4）

### 2.1 渗漏对

- 点云：SAM 掩码（`evidence/mask/*.npy`）+ **GT 深度 + GT 相机**（`runs_p13/p4/cache/gt_depth` + `scenes_p8/_gt/<scene>/cameras.json`）反投影。
- **主指标**：2 cm 体素占据 IoU（体素=2 cm，与雕刻栅格同）；辅报包含率 `min(|A∩B|)/min(|A|,|B|)`。
- 对象对筛选：`_category_compatible`（冻结兼容表）为「同类」；GT 盒中心水平距 ≤1.5 m 为「邻接」；**跨类邻接对另列（无门）**。
- **渗漏对** = 同类邻接对中体素 IoU > 0.25 者。

### 2.2 提示消歧判定（prompt_audit）

- 提示对 (A,B) 记 `disambiguated=true` 当且仅当**双方各含相对锚点短语**：
  `anchor := （邻居类别词 | 邻居 id 词 | 唯一锚名词） + （方位词 ∈ {left, right, above, below, on top of, under, in front of, behind, next to, adjacent to}`（中英同义词表冻结于 specs.json）；
  **单词 upper/lower/left/right/red 等单独不计**；`segmentation_prompt` 缺失/None 记 `no_prompt`（不计 disambiguated）。
- 分母 = **IoU>0.25 的同类渗漏对**；`undisambiguated_ratio ≥ 0.5` → 分支 A。
- 产物：`runs_p19/p0/{bleed_pairs,prompt_audit}.json`（逐对行 + 汇总）。

## 3. prompt_sensitivity 探针（P0-5）

| 项 | 规格 |
| :--- | :--- |
| 场景/对象 | layout02 + layout05；对象=bleed_pairs 出数后最大渗漏对的 2–3 对 |
| 新提示写法 | view-stable、object-anchored 正面短语（以另一对象身份/类别为锚）；**禁否定词、禁图像方位词**；每对象 1 条 |
| 可变判据 | 新旧掩码 3D 点云 IoU < 0.9 **或** 非空视图数变化 ≥2，**且**该对三门（渗漏 IoU / 跨视图一致 / 召回）至少一项改善 |
| 不响应判据 | 逐视图新旧掩码 IoU ≥ 0.99（输出不变）→ `sam3_unresponsive` → **分支 B** |
| 调用 | 零 LLM；SAM3 本地 GPU；墙钟计入 CP0b |

## 4. arm2_identity_check.json 补齐（证据完整性）

- 运行 `tools/phase18/arm2_identity_check.py`；落盘 **`runs_p18/p0/arm2_identity_check.json`**，字段：`{stage, generated_at, command, identity_paired: {passed,total,obj_at_25}, assignment_based: {...}, differing_gt_count, rows}`。
- 期望值（以实测为准）：identity 17/90、assignment 20/90、differing 9。
- sha256 入 `p0_freeze.json::attached_files`（与其余五份 P18 证据 JSON 并列）。

## 5. P2 运行期 GT-free 可信代理（冻结，§1 补全）

```
trust(o) = (非空掩码视图数 ≥ 3)
        AND (非空视图两两重投影 IoU 中位 ≥ 0.6)
        AND (运行时投影凸包内掩码像素占比 ≥ 0.5)
```
- 仅用运行期 RGB/深度/掩码/相机；**GT 可见率 V（P18 公式）只作评测侧事后审计**。
- 误判率（评测侧）：`fp_rate = |坏证据被判可信| / |坏证据|`、`fn_rate = |好证据被判不可信| / |好证据|`（好坏基准=GT 侧：好=GT 可见率 V≥0.4 且 GT 盒中心误差 ≤tol）；两向分别 >20% → P2 回退。

## 6. 机读字段（`runs_p19/p0/specs.json` 最小集）

`{clean_chain: {mapping_rule, exclude_sources, one_to_one_tiebreak, n_dest_definition, displacement_stats, scenario_thresholds: {alpha: 5, beta: 1}}, bleed_pairs: {voxel_m: 0.02, iou_threshold: 0.25, adjacency_m: 1.5, category_table: frozen}, prompt_audit: {anchor_pattern, wordlist, denominator, threshold: 0.5}, prompt_sensitivity: {scenes, n_pairs, change_iou: 0.9, unresponsive_iou: 0.99}, trust_proxy: {...}, gt_free_markers, evidence_jsons: [six sha256]}`

## 7. 一致性与不重攻登记（P0 随 specs 入档）

- 十二机制全列 + 像素清洗（仅扩基线探针）+ P18 交付链条件修 + P16 fitted facts（基础设施复用不重开）——`prior_mechanisms_not_reopened` 条目来源。
- `archive_override` 记录：用户指令原文/时间、P18 记录不改写声明、立项证据哈希。
