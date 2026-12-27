# Phase 16 P3 · 问题发现补全（论文 A.2.3）

- 任务：F3 的问题发现子机制 `p3_issue_discovery`；模型调用 =
  critic(gpt-6-luna) 9 次（1/场景）+ Object Author(mimo-v2.6-pro) 16 次（7+9，
  2 新对象）= **25 calls**（预算：critic ≤45 + author 10–20 计入备用 100）。
- 实现（`src/p2s/scene_loop/issue_discovery.py` + `monitor.py` +
  `copy_pose.py` / `scene_fixtures.py` / `scene_coordinator.py` 接线）：
  1. **shape discovery critic**：`render_vs_observed` 用 MuJoCo 分段渲染取模型
     覆盖（背景=-1，避免远背景深度伪装表面），按视图将观测深度稳健仿射对齐到
     场景度量帧（模型覆盖片上 `obs -> (obs-b)/r`，披露每视图 r/b）；深度不一致
     阈值自适应 `max(0.10 m, 3×场景中位残差)`（重建粗糙，固定 0.1 m 会全场景
     报警；resolved 值记录）；3D 体素聚类（0.25 m）成区域 → 白名单 payload
     （运行时对象表/区域/视图；`scan_payload_gt_free` 零 GT 标记扫描）→
     gpt-6-luna critic ≤5 calls/场景 → 候选新对象 → 视图支持度测量（≥3 视图，
     深度不一致区回溯）→ 入 plan；主路径 Object Author（mimo-v2.6-pro）真实
     创作；仅失败/熔断兜底 `measured_box_fallback` 且不计 authored；总新对象上限
     2；receipts 去重键 `(object_id, round, role, call_seq)` 写
     `traces/critic_receipts.jsonl`；解析失败最多重试 1 次且如实记录；
  2. **escapes**：模型视野之外（分段背景）但观测深度有效的像素 → room issue
     （owner=`room`）写入 `issues.json`；`escape_fix_status` 判定：仅当模型深度
     与观测深度差 ≤0.1 m 占优才记 fixed，仅被遮挡（blocked）不算修复；
     修复轮分派：`SceneCoordinator` 修复轮收集 owner=room 的 open issues →
     `scene/room_issue_dispatch.json` 并注入子代理 extra_instruction；
  3. **camera check**：残差历史（每轮加入）中残差 ≥3× 场景中位**连续两轮** →
     camera problem issue（owner=camera）；逐视图 floor/wall 对照：各视图对齐后
     观测深度拟合平面（|n·up|≥0.9 floor / ≤0.2 wall），平面内点像素上场景渲染
     深度残差；相对阈值 `max(0.10 m, 3×场景 floor/wall 残差中位)` 超阈视图
     untrusted；**接线**：untrusted 视图真正排除出 frame check
     （`monitor.py` 过滤 `__frame_check` 残差与 degrade 判定）与 copy/fixture
     测量（`copy_pose.search_pose(untrusted_views=...)`、
     `scene_fixtures.measure_plan_fixtures(untrusted_views=...)`），并写
     `scene/untrusted_view_wiring.json` 路径证据。
- 臂构建（`runs_p16/p3/arms/p3_issue_discovery`，基于组合基臂；
  `issue_discovery_arm_build.json`；watchdog `p16-p3-arm-build4` 1001.5 s）：
  - critic 9 calls（每场景 1）；shape discovery 区域每场景 1–2 个；新对象 2 个
    均 **Object Author 真实创作**（layout02 `countertop_red_pot` 7 calls；
    layout04 `potted_plant` 9 calls；provenance=`object_author`；`author_calls`
    16）；未发现未规划 coffee_machine（如实 negative）；
  - escapes：10–16 issue/场景（owner=room）；camera check：untrusted 视图
    0–6（layout05 1、06 1、09 6、10 3，其余 0）；critic payload
    `gt_in_input_verified=true` 9/9；wiring 记录 9/9；
  - 清洁/外观：integrate 后按组合基臂外观层重新注入（`reapply_appearance`）。
- 两态结果（全量列；off=`runs_p16/p0/base_arm_eval.json`；on=
  `runs_p16/p3/arm_eval_p3_issue_discovery.json`）：

| 指标 | P15 终值 / off 基线 | P3 ON | Δ vs 两态基线 | 护栏 |
| :--- | ---: | ---: | ---: | :---: |
| 全量 Obj@25% | 0.344444 | 0.344444 | 0.000000 | ✓ |
| 同集 Obj@25% | 0.526316 | 0.526316 | 0.000000 | — |
| 全量 Pair@10cm | 0.057591 | 0.057591 | 0.000000 | ✓ |
| 同集 Pair@10cm | 0.103448 | 0.103448 | 0.000000 | — |
| 固定分母覆盖 | 47.912415% | 47.732258% | **−0.180158 pp** | ✗ |
| 全量 OCD (cm) | 79.292509 | 79.470399 | **+0.177889** | ✗ |
| 测量残差份额 | 0.819270 | 0.818996 | −0.000274 | — |
| 邻接对偏移中位 (m) | 1.289822 | 1.289822 | 0.000000 | — |
| Scene DINOv3 | 0.6613692 | 0.6613270 | −0.000042 | ✗ |

- 护栏判定：失败指标 `closed_coverage_fixed_denominator_percent / ocd_cm_full /
  delivered_arm_dinov3` → 回退，记「已实现未采纳」；F3 问题发现子机制**未达如实**（新对象入场景带来
  覆盖/OCD 轻微劣化；unplanned coffee_machine 未修复，Obj 0 增量）。
- 门禁输入：`runs_p16/p3/issue_discovery_summary.json`（含 `mechanisms` 两子机制、
  `critic_gt_free_verified`、`new_object_provenance`、`untrusted_view_wiring`）。
