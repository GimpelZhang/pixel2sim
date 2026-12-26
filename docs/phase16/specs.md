# Phase 16 · P0 规格附录（设计会话出品；与桥表同批冻结）

- 日期：2026-12-26；设计：`p2s_design`；交付 `p2s_worker16` 誊入 `docs/phase16/`
  与 `runs_p16/p0/`（并入 `p0_freeze.json`）。
- 目的：堵住 Phase 8–15 同类假过风险（评测侧回喂/仪器漂移/证据泄漏/归档漏项）。
  本规格与 `pixel2sim_phase16_bridge_table.md` 同为预注册，冻结后不改（bug 修正
  走 amendments 机制：只修不放宽）。

## 1. P1 相机校正的评测对齐规则（防仪器漂移假过）

**风险**：运行时校正相机会改变 Umeyama 映射（estimated→GT）本身；若两态用不同
映射口径或校正产物回喂评测侧基准，Obj/份额会出现非重建质量的假改善。

**规则（硬）**：

1. **映射输入=各臂自己的运行时最终相机**。on 臂的校正产物写 `runtime_input/
   estimated_cameras.<mechanism>.json`（或原文件+sidecar 修订记录），off 臂用
   原 `estimated_cameras.json`；评测器按臂读各自文件重算 Umeyama。**禁止**两态
   共用同一份映射矩阵，也禁止用 off 臂映射评 on 臂（反之亦然）。
2. **GT 不入运行**：校正目标只用运行时观测（渲染 vs 观测深度/掩码残差）；GT 相机/
   GT 深度/布局一律评测侧专属。运行目录入口断言延续 Phase 8（无 `cameras.json`
   真值/无 GT 深度/无预置 plan）。
3. **评测侧诊断披露（只评不喂）**：校正前后相机误差 vs GT（中位角差/平移差/逐视图
   分布）入 `runs_p16/p1/camera_correction_diag.json`；诊断数值不回喂任何运行/拟合。
4. **分母冻结**：90 GT 对象 / 134 GT 邻接对保持不变；matching-set 迁移矩阵照 P14/P15 规则
   入档。校正不改变 matched_set 冻结文件。
5. **Umeyama 失配容差沿用**：文档冻结 B8 1e-3；off 臂复现校验先过（裁定 #1）。

## 2. P2 `fitted_facts.json` 格式（仅 harness 写；不改 program.py）

```json
{
  "stage": "phase16_p2_fitted_facts",
  "written_by": "harness",
  "object_id": "<id>",
  "round": 2,
  "entries": {
    "<fact_path>": {
      "value": 0.612,
      "previous": 0.60,
      "source": "measured | fitted | assumed",
      "views_seen": ["view_03", "view_07"],
      "admitted": true,
      "admission_reasons": [],
      "parity_bbox_delta_m": 0.0031
    }
  },
  "program_sha256": "<未改动断言：build 前后一致>",
  "widening": {"applied": false, "constants": []},
  "hinge_objective": {"enabled": true, "weights": {"mean_iou_gain": 1.0,
    "worst_view_drop": 1.0, "any_view_drop": 1.0, "edge_growth": 1.0,
    "pose_bounds": 1.0, "param_bounds": 1.0}}
}
```

- **写入权**：仅 harness（`src/p2s/agents/scene_coordinator.py` 修复轮路径）；
  Object Author / 模型只读。`program.py` 两次 sha256 必须一致（build 前后）。
- **覆盖语义**：build 时以 `entries.<path>.value` 覆盖程序内同名参数默认值；
  twin 与 Blender 取同一覆盖源；parity 不过（bbox >5 mm 或 silhouette IoU <0.97，
  论文 A.3.3 口径）→ **拒绝物化**、回退默认值、记 ledger。
- **重入范围**：`_ensure_pose` 强制重入仅修复轮；每轮 ledger 记
  `{object_id, round, params_before/after, admitted, duration_s}`。
- **加宽记录**：`widening.applied=true` 时逐常量记 `{name, old_range, new_range,
  bound_hit}`；不跨零、≤3 轮+末轮重定中（A.3.3 字面）。

## 3. P3 shape discovery critic 证据白名单与留痕（GT-free）

- **输入白名单**（与 P10 critic 试点 `configs/critic_model.yaml` 同源规则）：
  运行时 RGB、运行时深度、证据掩码、渲染图、运行时对象表（id/类别/盒摘要）、
  深度不一致区域坐标。**禁入**：`_gt/`、GT 相机/深度/布局、GT 实体清单、
  评测产物、`assignment_bucket_audit` 类诊断。
- **调用预算**：gpt-6-luna（critic role）≤5 calls/场景、9 场景 ≤45；receipts
  沿用去重键 `(object_id, round, role, call_seq)`；解析失败如实记（不静默重试>1）。
- **新对象物化**：主路径 Object Author（mimo-v2.6-pro）；fallback 标
  `measured_box_fallback` 不计「已创作」（裁定 #5）。
- **payload 扫描断言**（沿 P10 `gt_in_input_verified` 方法）：新对象流程产物
  须过同一扫描（`scenes_p8/_gt|gt_objects|gt_cameras|gt_scene|fixture_boxes|
  ground_truth` 零命中）。

## 4. F4 `archive_checklist` 条目（`gate_p16.yaml` 逐字段机读；P0 冻结）

| id | 检查 |
| :--- | :--- |
| `triple_column_final_table` | 验收报告含三列终表（P15 终值 → P16 终值 → 论文锚点） |
| `mechanism_two_state_table` | P1–P4 逐机制 off/on 两态表 + 采纳状态 + realized_delta |
| `tier_formula_unchanged` | `closeout_paper_tier_rule` = `obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65`（与 gate 文件一致） |
| `bridge_table_prereg` | 桥表成文且 `bridge_table.json` 机读（§7 字段集） |
| `off_arm_repro_check` | off 臂复现校验记录（B8 1e-3 + DINOv3 0.6584620916108925） |
| `five_ceiling_lineage` | 五天花板锚点逐项链接（P15 固化，不重攻声明） |
| `hinge_weight_table_frozen` | hinge 权重表冻结记录（等权 1.0，运行中未改） |
| `fitted_facts_harness_only` | `program.py` sha256 不变断言 + `fitted_facts.json` 仅 harness 写 |
| `camera_correction_eval_rules` | §1 五条逐项（映射分臂、GT 不入运行、诊断只评不喂、分母冻结、B8） |
| `critic_gt_free_verified` | critic payload 扫描断言 + receipts 去重计数 |
| `new_object_provenance` | 新对象 source 标注（authored vs `measured_box_fallback`） |
| `untrusted_view_wiring` | untrusted 视图实际排除出 copy fit/frame check 的代码路径证据 |
| `guardrail_adoption_log` | 五项护栏逐机制判定 + 回退/未采纳清单（如实现未采纳） |
| `negative_results_index` | 全量负结果索引（逐条链接 execution_deviations/corrections） |
| `budget_receipts` | receipts 实际 vs CP0 预算（典型 ~485/最坏 ≤1,000） |
| `d1_final_compare_ok` | 最终 D1 双跑 + compare ok（B8 1e-3） |
| `freeze_verify_ok` | 冻结校验 ok（n_amended 如实） |
| `p8_p15_no_retro_verdict` | Phase 8–15 封存判定不追溯改判声明 |
| `phase17_dual_recommendation` | Phase 17 双建议（继续/封存）+ 触发条件 + 资源估算 |
| `user_approval_and_merge` | 用户批准合并 + merge commit + 推送证据 |

## 5. 一致性清单义务（`docs/phase16/plan_conformance_checklist.md`）

逐任务一行：计划条款 → 实现文件 → 判定（已完成/已实现未采纳/未达如实/偏差+补正）。
偏差补正链沿用 `runs_p16/p5/execution_deviations.json` + 验收报告 §7。
