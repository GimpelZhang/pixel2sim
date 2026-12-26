# Phase 15 P5 · 真实域维持 v11（YCB 5 场景，F3）

- 运行根：`/mnt/E/pixel2sim/runs_p15/p5_work/ycb_v11/`（fresh 全管线）；后处理产物
  `/mnt/E/pixel2sim/runs_p15/p5/`（`real_v11_summary.json`、`appearance_v11/`、
  `sim2real_boundary_v11.json`、`stability_report.json`、`repair_report.json`、
  `obb_gate_summary.json`、`plan_spacing_summary.json`、
  `entity_improvement_migration.json`）。
- 代码：`tools/phase15/real_v11_run.py`（run/migrate/gate/spacing/collision/repair/
  score/appearance/boundary/stability/summary）、`tools/phase15/real_v11_eval.py`；
  单测沿用既有 OBB 门控/P3 单测（重跑通过）。
- 全管线重跑口径：**fresh Phase 5 runner（gpt-6-luna Scene Coordinator +
  mimo-v2.6-pro Object Authors）+ fresh plan cache**（`runs_p15/p5_work/plan_cache_v11`，
  非 P12/P13/P14 缓存）；5/5 场景 `ok`，receipts **340**（50+71+70+71+78），
  冷启动规划探测 **10**，合计 **350 ≤ 1,000**（≤ 总预算典型 562；YCB 项 340 略高于
  典型 332、远低于最坏 700）。可执行率 **100%（25/25）**。

## 1. 实现与链路（对应计划 P5 步骤）

1. **P1/P2 迁入**（`entity_improvement_migration.json`）：
   - P1 指纹：真实域对象全为 free 探针类 → 按规则跳过（0 额外实例，如实 no-op）；
   - P2 有界摆位精修 v2：测量重查（≤0.10 m/≥3 视图/score≥50）+ 支撑接触（≤0.12 m）
     在 4 场景采纳共 **13 个对象**（000055: 5、000049: 4、000057: 3、000051: 1；
     000050: 0）。
2. **OBB 信任门控沿用**（`gate`，沿用 P13 冻结校准先验 `runs_p12/p5/prior_calibration.json`）：
   25 候选逐条记录（日志覆盖率 1.0）：**采纳 12 / 拒绝 13**（size_inconsistent 12、
   center_shift 1）；单测重跑通过。
3. **规划间距治理**（`spacing`）：重复/堆叠新增 **0**。
4. **碰撞求解链重跑**（`collision` 全局求解 + `repair` 精确 `mj_geomDistance` 有界
   搜索，≤3 轮/场景熔断）：轮次 = 000050 0、000049 0、000055 1、000057 1、000051 3（缺陷修复前）；缺陷修复后重解：000057 +1 轮、000051 +2 轮（详见 §1.1）。
5. **重评分**（`score`）：全部 5 场景从 scene.xml 重扫（C5/P-Pen/交互）。

### 1.1 碰撞求解发现（诚实披露）

- 精确求解器 `collision_solve.solve_scene_distance` 存在**对象对聚合缺陷**：
  循环按 body 名遍历时对同一对象对 `out[(obj_a, obj_b)] = best` 做覆盖写入，
  多体对象的后一个 body 对会覆盖前一个 body 对的更小距离（应取对象对最小距离）。
  实测 000057：对象对 `(black_hand_tool, tomato_soup_can)` 有 2 个 body 对，
  `arm_lower–can = −0.0362 m`（穿透）被 `arm_upper–can = +0.0020 m` 覆盖，
  求解器误判 `final_violations=0`，修复后评分仍残留 `ppen 6.67% /
  max_penetration −0.0362 m`。000051 同类聚合缺陷导致 3 轮后仍残留 4 对
  （`blue_canister` 与 4 对象，max_penetration −0.3141 m）。
- 纪律处置：000051 已用满 3 轮修复上限（熔断规则「修复轮>3/场景即停报量」），
  **未**继续加轮，也未改阈值；P14 冻结判定不追溯改判（该缺陷为 P15 fresh v11 暴露）。
- **CP2 设计裁定处理（2026-12-26/27）**：修复聚合缺陷（`_merge_object_pair_distance`
  对同对象对全部 body 对取最小，None 不擦除有限最小值）+ 对既有 v11 场景重解/重评分
  （零模型调用；规划/测量缓存不动；原修复轮记录保留于
  `repair_report_pre_aggregation_fix.json`）：
  - 单测：`tests/unit/scene/test_phase15_collision_aggregation.py`（2 passed；
    合成多体对象用例复现 000057 模式：真实最小 −0.0362 不再被 +0.0020 覆盖；
    `_merge_object_pair_distance` 双向序/None 测试）；
  - 重解结果（`collision_fix_resolve_report.json`）：000057 修复后 1 轮
    violations 1→0（ppen 6.67%→0、C5 True）；000051 修复后 2 轮（4→4 violations，
    最小穿透 −0.2215→−0.1132 m，剩余 4 对均含 `blue_canister`，trust interval
    内有界平移不再进展 → 按熔断停止，残留如实）；
  - 修复后重评分 + 重跑外观/边界（0 calls）：C5 **4/5**（000050/000049/000055/
    000057 过；000051 仍 26.67%）；lighting 5/5（0.0760）；ΔE 37.627 不变；
    色度标定采纳仍 2/5（000050/000055）。
6. **外观与逐场景色度/曝光标定（全 5 场景扫，采纳护栏）**
   （`appearance_v11_report.json`）：fresh `fit_materials_v2` + balanced lighting 后，
   对**全部 5 场景**尝试逐场景色度/曝光标定（4 轮、`geom_gain_bounds 0.3–3.0`、
   `light_gain_bounds 1.0–1.0`），护栏：lighting 规则保持过且 ΔE 严格下降才采纳，
   否则回滚 raw v11：

| 场景 | lighting 过 | ΔE 前 | ΔE 后 | 采纳 |
| :--- | :---: | ---: | ---: | :---: |
| 000050 | 是 | 40.03 | 39.33 | **采纳** |
| 000055 | 是 | 34.97 | 32.88 | **采纳** |
| 000049 | 否（回退后 lighting 保持） | 37.63 | 41.53 | 回滚 raw v11 |
| 000057 | 是 | 21.77 | 22.49 | 回滚 raw v11 |
| 000051 | 是 | 38.59 | 38.83 | 回滚 raw v11 |

- 采纳护栏**: 2/5 场景采纳**（000050/000055）；最终交付 ΔE 中位 **37.627**
  > 28（P14 34.85 → P15 37.63，**回退 +2.78**，未达如实）。
7. **边界四维重测**（`sim2real_boundary_v11.json`）：scale 0.0194（≤0.05 过）、
   lighting 0.0825（≤0.35 或 hist≥0.60 过，5/5 all-pass）、material 37.627
   （阈值 10 未过）、domain 0.3746（≤0.60 过）。
8. **规划三列 + 冷启动**（`stability_report.json`）：管线（cache replay）Jaccard
   **1.0**、缓存命中率 1.0、0 calls；冷启动（禁用缓存）Jaccard **0.5417**
   （10 calls，≤20）；重复/堆叠新增 **0**；裸 LLM 0.352（0.25–0.50 披露，管线列不
   替代裸列）。

## 2. F3 两态判定（不改门槛）

| 判据 | 阈值 | P14 基线 | Phase 15 v11 | 判定 |
| :--- | :--- | ---: | ---: | :---: |
| ① YCB C5（含碰撞求解修复链重跑 + 聚合缺陷修复重解） | 硬 ≥5/5 维持 | 5/5 | **4/5**（000050/000049/000055/000057 过；000051 ppen 26.67%/残留 −0.1132 m） | **未达（回退 −1；修复前 3/5→修复后 4/5）** |
| ② 真实域 lighting | 硬 5/5 维持 | 5/5 | **5/5 all-pass（0.0825）** | **过** |
| ③ 真实域材质 ΔE（六战第 3 周期） | 硬 ≤28 | 34.85 | **37.627**（五场景扫，护栏采纳 2/5） | **未达** |
| ④ 规划三列 + OBB 门控沿用 | 硬 | 管线 1.0/冷 0.4833/裸 0.352；门控 15/12 | **管线 1.0、冷启 0.5417、裸 0.352 披露**；重复 0；**OBB 门控 12/13、日志覆盖 1.0、单测过** | **过** |
| 全管线重跑口径 | 硬（非缓存免测量，预算 332 起） | — | **fresh runner + fresh plan cache；receipts 350（340+10）≤1000** | **过** |

**F3 硬未达如实**：① C5 修复前 3/5 → 聚合缺陷修复重解后 **4/5**（000057 恢复、
000051 残留 4 对/最小 −0.1132 m，trust interval 内有界搜索不再进展，按熔断停止），
仍 <5/5 回退 −1；③ 材质 ΔE 37.63 >28（色度/曝光标定护栏仅采纳 2/5）；②④ 与
全管线重跑口径过。回退与缺陷均如实入档，未改门槛/未重判 P14。

## 3. 一致性

- §6 文件：`tools/phase15/real_v11_run.py`、`tools/phase15/real_v11_eval.py` 存在
  且为入口；单测：既有 OBB/P3 测试重跑通过 + P1–P4 新单测。
- GT-free 运行期：规划/作者/测量/修复/外观均只读运行期输入（RGB/深度/相机/
  adapted 输入），GT 仅评估侧 `score_scene_artifacts` 使用。
- 预算：receipts 350（340 fresh 全管线 + 10 冷启动），未触熔断（修复轮 ≤3/场景；
  重跑批 0），远低于最坏 ≤1,000。
- 偏差披露：① fresh 全管线 receipt 340 略高于 YCB 典型 332（+8）但低于最坏 700；
  ② P2 迁入在真实域采纳 13 对象（非 no-op），可能影响 OBB/碰撞链起点，如实披露；
  ③ 精确求解器对象对聚合缺陷：缺陷修复单测 2 passed；修复后重解使 000057 恢复
  通过（C5 3/5→4/5），000051 仍有 4 对残留（min −0.1132 m，trust 有界搜索停滞），
  000051 缺陷前 3 轮记录保留披露；④ 色度标定 3/5 场景触发护栏回滚；⑤ 裸 LLM
  0.352 沿用既有披露值，冷启动复跑 0.5417 分列；⑥ 缺陷修复后外观/边界按新几何
  重跑（零模型调用），lighting 0.0825→0.0760 仍 5/5。
