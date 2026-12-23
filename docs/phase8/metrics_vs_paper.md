# Phase 8 P1：论文指标栈与原文逐条对照（F2）

- 论文：`~/Documents/NeoWorld-3.pdf` = arXiv:2610.27690 v2（SHA-256
  `26629304cb23e0c0c059147e47ed33a3409ae70a4805c9cd4a3a21ae2c041527`）；原文核查见
  `docs/phase8/provenance.md`。
- 机读协议：`configs/paper_protocol.yaml`、`configs/judge.yaml`。
- 单元测试：Phase 8 五文件合计 **50 passed**（`test_phase8_paper_metrics.py` 19 含
  `import manifold3d` 预检/边界/已知 GT 合成用例；`test_rgb_only_guard.py` 13；
  `test_scene_assembly.py` 13；`test_phase8_arms.py` 4；`test_repair_v2.py` 1）。
- 原则：原文定义逐字实现、口径歧义显式披露；不重定义阈值、不用近似替代。

## 1. 指标实现总表

| 指标 | 论文原文位置 | 原文定义要点 | 实现 | 已知 GT 合成单测 |
| :--- | :--- | :--- | :--- | :--- |
| Obj@25% | E.3.3 | 全部 GT 物体中重建**中心**落在该 GT 物体自身尺寸 25% 内；尺寸=GT 框对角线；下限 10 cm；未匹配失败；分母=全部 GT | `src/p2s/metrics/placement.py::obj_at_25` / `obj_tolerance` / `evaluate_placement` | `test_obj_at_25_tolerance_formula_and_center_vs_size`、`test_obj_at_25_unmatched_counts_as_failure` |
| Pair@10cm | E.3.3 | GT 中心水平距离 ≤1.5 m 的邻接对中，重建相对偏移误差 ≤10 cm 的占比；未匹配对失败；分母=全部 GT 邻接对 | `placement.py::pair_at_10cm` / `neighbor_pairs` | `test_pair_at_10cm_neighbor_criterion_and_unmatched_failure`、`test_pair_at_10cm_vertical_offset_counts_as_offset_error` |
| OCD | E.3.3 | 预测部件按邻近性分配到语义兼容 GT 物体、同物体合并后取中心；三维欧氏中心距离（cm）；场景内已匹配物体平均；未匹配不入距离均值但计放置失败 | `placement.py::ocd_cm`、`assign_components_to_gt` | `test_ocd_cm_matches_and_unmatched_policy`、`test_assign_components_merges_same_object_and_respects_category` |
| Closed（主） | E.7 | 交付网格中通过索引闭壳检查（每边恰两面、朝向一致、顶点邻域流形、无零面积/重复三角形）的**面积加权百分比**，按场景平均；保边界耳切 | `src/p2s/metrics/closure.py::scene_closure` / `scene_closure_from_run`，检查器复用 `p2s.physics_export.mesh_integrity.inspect_file`（不双实现） | `test_closure_reuses_inspect_file_and_area_weights` |
| Closed（覆盖惩罚次口径） | E.7（77.9% 消融行语义） | 未交付/失败物体按 GT 面积计 0 分，随终表并报披露 | `closure.py::scene_closure_with_coverage_penalty`（`area_source=gt`, `report_only=true`） | `test_closure_coverage_penalty_adds_gt_area_as_failure` |
| Scene DINOv3 | E.3.3 | 16 参考–预测 RGB 对**按固定 view ID** 配对；L2 归一化全局特征余弦；按视图平均、按有效场景等权 | `src/p2s/metrics/scene_dinov3.py::scene_dinov3_pairs` / `scene_dinov3` / `evaluate_scene_dinov3` | `test_scene_dinov3_fixed_pairs_and_legacy_kept_separate`、`test_scene_dinov3_aggregation_excludes_undelivered` |
| 旧 4 视角匈牙利 | —（旧口径） | 非论文口径：4 视角最佳匹配 | `scene_dinov3.py::legacy_scene_dinov3`（仅追溯，禁止与 16 对混用） | 同上 |
| MLLM 三分 | E.3.3 | 同一提示词；16 对视图 32 图；标注 view ID + GT/prediction；长边 640 px；一次响应三整数分 1–7 与 evidence；重复平均、有效场景等权 | `src/p2s/metrics/mllm_score.py` + `configs/judge.yaml` | `test_mllm_prompt_matches_paper_and_32_labeled_images`、`test_mllm_parse_response_and_repeat_averaging`、`test_mllm_judge_scene_averages_repeats` |
| E.6 穿透预处理 + 求交 | E.6 | fixed follower 并入 rigid link；连通分量；顶点 1e−8 D 合并；去退化/重复面；闭分量向外定向，开分量不补洞复检；manifold3d 双精度；d=2V/(AD)>0.005 | `src/p2s/metrics/ppen_paper.py::_clean_and_split_components` / `_orient_component` / `SceneLinks` / `_intersection_thickness` | `test_manifold3d_import_and_thickness_threshold` |
| E.6 场景论文 P-Pen | E.6（按计划 P0 口径） | 全部 link 对求交、不豁免；主列=对计数%，次列=物体对计数%；状态集并集对象计数 | `ppen_paper.py::evaluate_scene`（`state_mode="rest"|"all"`）/ `evaluate_run` | `test_ppen_paper_separated_boxes_and_object_pair_column`、`test_ppen_paper_state_sweep_reports_object_union` |
| v1 口径 P-Pen 变体（CP1 新增） | v1 Table 5 §4.1 | 「reconstructed articulated objects whose constituent parts intersect」对象级部件自交占比；v1 无阈值 → disclosed `V>1e-12 m³`；rest；仅 delta（w/o both→full）对照 v1 Table 5 45.41→0.67，绝对值不并排 | `ppen_paper.py::evaluate_scene_v1` | `test_ppen_v1_object_self_intersection_variant` |
| 聚合规则 | 计划 §1 F6/F7 | P-Pen/OCD：全 9 场景最差分插补；Closed/DINOv3：有效/已交付场景等权 | `src/p2s/metrics/aggregation.py::worst_fill_mean` / `valid_equal_mean` / `summarize_family` | `test_aggregation_policies_differ_for_failed_scenes` |
| P-Pen 声明式豁免字段 | 勘误 §4.1 选项 (a) | 新增独立字段 `ppen_percent_declared` 等；既有 `ppen_percent`/C5 不变 | `scan.py::scene_scan`（新增 declared 字段）、`assembly.py::_fixture_exemptions(declared=...)` | `tests/unit/scene/test_scene_assembly.py::test_declared_exemption_path_is_independent_of_legacy_fields` 等 |

## 2. 审查意见 12 原文要点清单（逐条落实）

1. **Obj@25% 是中心误差不是尺寸误差**：`obj_tolerance` 只参与中心判定；预测框尺寸变化不影响中心判定（单测覆盖）。
2. **tol = max(0.25×GT 对角线, 0.10 m)**：`obj_tolerance` 显式下限 10 cm（大物体 0.433 m、小物体 0.10 m 两例单测）。
3. **Pair@10cm 邻接对按 GT 中心水平距离 ≤1.5 m**：`neighbor_pairs` 用 x-y 平面距离；垂直差大不影响邻接资格；偏移误差用三维向量差（单测含 20 cm 垂直偏移失败）。
4. **未匹配计失败**：Obj/Pair 分母为全部 GT 物体/对，未匹配计失败；OCD 未匹配不入距离平均但计入放置准确率失败（单测覆盖）。
5. **共同平移不变性**：Pair@10cm 比较相对偏移，两物体共同平移仍通过（单测覆盖）。
6. **失败场景聚合两种规则不同且有意**：F6（P-Pen/OCD）全 9 场景最差分插补；F7/Closed（论文 E.3.3/E.7）有效/已交付场景等权，失败场景不入均值并单列「未交付」；`aggregation.py` 两函数分离，单测验证差异。
7. **Closed 主口径 = E.7 delivered 面积加权**：分母为已交付网格面积；覆盖惩罚次口径（GT 面积补零）仅报告（单测覆盖）。
8. **Closed 检查器复用既有 `mesh_integrity.inspect_file`**：`closure.py` 不重写闭壳判据，只做面积加权与场景/覆盖层（单测断言闭/开/退化行为）。
9. **Scene DINOv3 = 16 固定 view-ID 对**：不用匈牙利最佳匹配；旧 4 视角匈牙利实现改名 `legacy_scene_dinov3` 仅供追溯；乱序/错配 view 的预测会被固定配对检出（单测把预测换对后该对相似度 0）。
10. **MLLM 640 px、32 图、view ID + GT/pred 标注、单提示词三分**：`build_judge_content` 输出 32 图（16×2）与 32 个标签块；PIL 解码确认长边 ≤640 且纵横比保持；提示词逐字进入 `configs/judge.yaml` 并在单测检查关键句。
11. **E.6 预处理逐字**：合并 coincident 顶点（1e−8 D）、去退化/重复面、连通分量、闭合流形向外定向、开分量不补洞；manifold3d `Mesh64` 双精度；单测以两 1 m 立方体重叠 0.5 m（d≈0.1443 穿透）与 1 mm（d≈0.00058 不穿透）验证公式与阈值。
12. **P-Pen 双列 + 与旧 C5 区分**：场景论文口径主列 link 对计数%、次列物体对计数%；旧 `ppen_percent`（mj_geomDistance 2 mm、C5 输入）字段与语义完全不变；declared 字段独立新增。

## 3. 原文歧义与显式选择（不隐瞒）

| 歧义点 | 原文表述 | 本实现选择 | 理由 |
| :--- | :--- | :--- | :--- |
| E.6 的 `A` | "intersection volume V and surface area A" | 取**交集实体自身表面积**；`d=2V/(A·D)` | 与 E.6 对分量 `2V_i/A_i` 的「均厚」写法一致 |
| 场景跨物体对的 `D` | E.6 为 PartNet 单物体设定，只给物体对角线 D | 跨物体 link 对取两物体 rest 对角线**较小值** `min(D_a,D_b)`；物体内对取该物体 D | 保守归一化，避免大物体掩盖小物体穿透 |
| 五组同步协议态 | E.6 只写 “five synchronized protocol states with the default signed 90° revolute excursion” | 铰链：`{-1, -0.5, 0, 0.5, 1}×90°` 截断到关节范围；滑动：同系数 ×0.1 m 截断 | 原文未展开；以「同步」「默认 90° 带符号摆幅」最直接解释，披露于协议 |
| 状态集场景级适用范围 | E.6 逐对象评测 | 逐物体摆动其关节（其余 rest），扫描所有涉及该物体的 link 对并取并集 | 对象级可扩展且与 F6②「逐场景物体数」对齐 |
| Pair@10cm 偏移误差维度 | "relative offset is within 10 cm" | 三维偏移向量误差的欧氏范数；邻接资格仅水平 1.5 m | 原文区分「horizontally」修饰邻接与偏移；垂直误差算偏移 |
| 面积加权闭壳的耳切 | E.7 场景 USD 多边形面保边界耳切 | 交付 OBJ 为三角网格（无多边形面），直接使用索引闭壳检查；保留边界由三角化拓扑保证 | 本栈导出为三角形网格；不引入重三角化改变几何 |
| 场景 GT 物体集 | 论文未在 E.3.3 展开 RoboCasa 场景 GT 对象清单 | 采用项目确定性 10 实体 GT（8 fixture + 2 自由件，与模型计划无关，只读 `_gt/`） | 与 Phase 3 协议一致；`scene_gt_align.py` 固化并在报告披露 |
| v1 P-Pen 阈值/分母（CP1 决定） | v1 只说「reconstructed articulated objects whose constituent parts intersect」，无阈值与精确分母 | 分母=交付且含 link 的物体（含单 link 自由件；另披露 total_objects）；分子=任一同物体 link 对交集体积 `V>1e-12 m³`；rest；只算 delta | v1 原文未给出；按 CP1 决定披露 epsilon；绝对数不与本协议并排 |

## 4. 运行/验证

- 单测：`tools/run.sh python -m pytest tests/unit/metrics/test_phase8_paper_metrics.py tests/unit/scene/test_rgb_only_guard.py tests/unit/scene/test_phase8_arms.py tests/unit/metrics/test_repair_v2.py tests/unit/scene/test_scene_assembly.py -q`（50 passed）。
- 口径落地：`docs/phase8/protocol.md`、`configs/paper_protocol.yaml`。
- P-Pen declared 重算：`/mnt/E/pixel2sim/runs_p8/p0/ppen_declared_recompute.json`
  （legacy 0% 复现；declared = no-exempt 31.82/53.57/6.67/7.27/58.33%）。
