# 更正：合成场景 C5「5/5、P-Pen 0%（hybrid_final）」与论文数字不可比

- 日期：2026-12-20
- 触发：Phase 8 规划阶段对「本项目复现 NeoWorld-3 程度」评估的复核；评估对话中
  曾出现「合成场景 C5 5/5、P-Pen 0%，与论文加 NeoSDK 后 0.67% 同量级」的表述，
  本文档对该表述作出更正。
- 性质：不改代码、不改阈值、不改任何运行产物；只更正解读与跨论文对比口径。
- 涉及既有文档：`docs/phase4/hybrid.md`（P-Pen 0% 的表与总账）、
  `docs/phase3/c5_exemptions.md`（豁免清单口径）、`docs/phase7/acceptance_report.md`
  （§5 D7 行引用的「P-Pen 0%」语境）、`docs/phase7/phase8_handoff.md`（建议补一项处置）。

## 1. 被更正的结论

| 原表述 | 更正后 |
| :--- | :--- |
| 「合成场景 C5 5/5、P-Pen 0%（hybrid_final），与论文加 NeoSDK 后 0.67% 同量级」 | C5 5/5 与 P-Pen 0% 是真实运行数字，但其口径是「仅检查自由件对」；与论文（`arXiv:2610.27690` 消融中 45.41%→0.67%）在谓词、分母、场景域三方面均不一致，**不构成任何同量级或达到论文级穿透质量的证据**。 |

## 2. 证据

### 2.1 分母豁免：检查子集只含自由件对

P-Pen 唯一实现 `src/p2s/scene/scan.py`（文件头 docstring：静止状态、
`mj_geomDistance`、穿透阈值 `penetration_tol_m = 0.002`）。豁免层在
`src/p2s/scene/assembly.py:161`（`_fixture_exemptions`）：**全部非自由件对象之间的对
无条件加入豁免集**，代码不检查任何 `contact_exempt` 声明（各场景 `plan.json` 中
contact fragment 声明数为 0）；对象内部父子对另按
`intra_object_designed_fit` 豁免（`src/p2s/scene/scan.py` ~L117–127）。

实际被检查（计入分母）的对 = 涉及自由件的对。以 layout02 为例，12 个 body、
66 个对，检查对 21 = `p3_free_box`(11 对) + `p3_free_cylinder`(10 对)，与自由件
无关的 45 对（68%）全部豁免。

### 2.2 自由件不是重建物

`docs/phase3/phase4_handoff.md` §4.5：RoboCasa 默认 Kitchen 无自由小件，
`p3_free_box` / `p3_free_cylinder` 为**显式生成的交互测试件**，非从场景图像重建。
因此检查子集测的是「协调器把两个已知几何测试件摆到不穿透」这一自洽性，
不是重建几何的穿透率。

### 2.3 不豁免对照数（hybrid_final 逐场景 `scene_report.json`）

证据根：`/mnt/E/pixel2sim/runs_p4/hybrid/hybrid_final/hybrid_report.json`
（`hybrid_final/<scene>` 为指向 `hybrid_20261215_1050/`、`hybrid_20261215_region/`
的符号链接；逐场景 `scene/scene_report.json`）。

| 场景 | 检查对/总对 | 豁免对 | 检查子集 P-Pen | 不豁免对照 P-Pen（`ppen_percent_no_exempt`） | 最大穿透·检查子集 | 最大穿透·含豁免（`max_penetration_all_m`） |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| robocasa_layout02_style01 | 21/66 | 45 | 0% | **31.8%** | 0 m | −0.664 m |
| robocasa_layout04_style03 | 13/28 | 15 | 0% | **53.6%** | 0 m | −0.775 m |
| robocasa_layout05_style05 | 17/45 | 28 | 0% | **6.7%** | 0 m | −0.197 m |
| robocasa_layout07_style07 | 19/55 | 36 | 0% | **7.3%** | 0 m | −0.375 m |
| robocasa_layout09_style09 | 15/36 | 21 | 0% | **58.3%** | 0 m | −0.650 m |

若按接近论文分母的不豁免口径，P-Pen 为 6.7–58.3%、最深穿透 0.77 m；
最差场景高于论文报的无 NeoSDK 基线 45.41%。C5 门禁（P-Pen<3%、checked>0、
|max_pen|≤5 cm、交互）在该口径下**不成立**——门禁结论依赖豁免口径，这一点在
`docs/phase4/hybrid.md` 的表与总账中未披露（该文档只列了 checked/total 对，
未列 `ppen_percent_no_exempt` 与 `max_penetration_all_m`）。

### 2.4 谓词差异（既有声明，重申出处）

`docs/phase3/phase4_handoff.md` §4.3 原话：「P-Pen 是工程化近似：
`mj_geomDistance < −2 mm` 的 Link 对 / 全部 Link 对，含跨物体与父子对，
遵守 `contact_exempt`；**与论文数值不可直接比较**」。论文数字
（45.41%→0.67%）出自 kickoff 引述的 NeoWorld-3 论文消融
（`pixel2sim_kick_off.md`，`arXiv:2610.27690`）；本仓库无法离线核对论文的
精确定义，任何跨论文数字对比前应先对论文原文核实其 P-Pen 定义与分母。

### 2.5 场景难度与域差异

- 合成域：输入为标定渲染图（且 Phase 4 交付运行于 2026-12-15，使用的是 Phase 6
  才发现并修复缺陷的**旧相机标定代际**），测量误差小、摆位接近 GT；实体 6–10 个，
  自由件 2 个且为 primitive；背景 50–70% 为 NeoWorld-10K 导入实体，用**测量盒
  box 碰撞体、统一缩放、置于测量盒中心**（`docs/phase4/phase5_handoff.md` §3.8
  自述「不追求几何保真」）；fixture 为压缩盒体近似。
- 论文域：真实多视角采集、满 mesh 铰接物体（NeoWorld-10K 级）。
- 视觉保真侧证：hybrid 场景 DINOv3 0.43–0.56（`docs/phase4/hybrid.md`）、
  Phase 7 新标定重算 0.493–0.583（`docs/phase7/acceptance_report.md` F1 行），
  均低于论文场景级 0.7644（kickoff 引述）。
- 最有力的内部对照：同一管线在真实照片域 P-Pen 13.3–50%、C5 2/5
  （Phase 7 F4，`docs/phase7/acceptance_report.md` §3）。0% 是合成域 + 豁免口径
  的产物，不是管线穿透修复能力的证据。

## 3. 对既有结论的影响

1. `docs/phase4/hybrid.md` 与 Phase 4 验收中的「P-Pen 0%、C5 5/5 通过」**维持
   有效**——按当时定义的门禁口径如实计算；但该数字的语义应理解为
   「自由件穿透门 + 交互门」，不是场景级重建穿透率，也不是论文可比数字。
2. Phase 3 `c5_exemptions.md` 的豁免清单与 CP2 决策（`docs/phase3/collider_strategy.md`
   §54：「P-Pen 定义沿用计划口径……遵守 `contact_exempt`」）与
   `assembly.py` 现实现存在口径差：计划措辞是**声明式豁免**，实现是
   **全量 fixture-fixture 豁免**。
3. 「复现程度评估」中所有引用该数字的对比语句（含同轮给出的性能小结）
   以本文档为准。

## 4. Phase 8 处置建议（供 `docs/phase7/phase8_handoff.md` §3 增补）

1. **口径二选一并落文档**：(a) 把豁免收紧为真正的声明式清单
   （`contact_exempt` 或协调器 declared 嵌套关系），重算 5 场景并披露
   no-exempt 对照数；或 (b) 保留现行口径，但把指标与门禁在文档中更名为
   「自由件穿透门（free-object penetration gate）」，并在
   `docs/phase4/hybrid.md` 表中补列 `ppen_percent_no_exempt` /
   `max_penetration_all_m` 两列。
2. **跨论文对比前置条件**：核对 `arXiv:2610.27690` 原文的 P-Pen 定义、分母与
   测量场景集合，再决定是否存在可比口径；核对前禁止引用「同量级」表述。
3. **难度对标基准**：真实照片域（Phase 7 F4 双代际）是目前唯一与论文域相近的
   应力测试，任何「复现性能」对外陈述应以该域数字为准并如实标注未达项。
4. fixture 摆位深穿透（−0.20～−0.77 m）与 fixture 覆盖率 37.5% 相互印证，
   归入 Phase 8 既有候选方向「fixture 测量改进」（`phase8_handoff.md` §3.4）。

## 5. 证据文件索引

- 代码：`src/p2s/scene/scan.py`（P-Pen 唯一实现）、`src/p2s/scene/assembly.py:161`
  （`_fixture_exemptions`）、`src/p2s/metrics/c5.py`（统一 C5 谓词）。
- 数据：`/mnt/E/pixel2sim/runs_p4/hybrid/hybrid_final/{hybrid_report.json,
  robocasa_layout*/scene/scene_report.json}`（符号链接到
  `hybrid_20261215_1050/`、`hybrid_20261215_region/`）。
- 文档：`docs/phase4/hybrid.md`、`docs/phase3/c5_exemptions.md`、
  `docs/phase3/collider_strategy.md`、`docs/phase3/phase4_handoff.md`、
  `docs/phase4/phase5_handoff.md`、`docs/phase7/acceptance_report.md`、
  `docs/phase7/phase8_handoff.md`。
