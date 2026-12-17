# Phase 6 P1 · fixture 保真根因定位

## 0. 结论摘要

基线（Phase 5 CP2 口径，旧输入）fixture 匹配覆盖率 **1/47（2.1%）**、匹配对仅 1 对
（尺寸误差附注中位数 0.2024）。逐场景复现「测成小盒/塌缩同框」后，定位到 **四类根因**：
计划要求的测量区域、摆位、重建盒三类工程缺陷，以及一个更上游的输入标定缺陷
（Phase 3 场景渲染器相机四元数/内参转换错误，2026-12-16 报 `p2s_design` 批准修复）：

1. **测量区域缺失或过宽**：`scenes_p3/<scene>/plan.json` 的 8 个 fixture `region` 全为
   `null`；coordinator 的 `_prepare_object` 无裁剪，`measure_region` 在全场景深度点上
   聚成连通域，大量点经墙/台面/地面相连，返回整场景级盒；失败后 `_hybrid_measure_box`
   用全场景 2%–98% 深度分位盒。
2. **摆位塌缩**：背景物按上述「测量盒中心」摆位，全场景分位盒给所有背景物几乎同一中心，
   `cap_measured_box` 又保留该中心并裁剪尺寸，导致多实例同框/重叠；例：layout02
   `hybrid_final` 的 8 个 fixture 中 6 个同框 `[1.2,0.65,0.9]@[2.43,-2.79]`，`top`
   测成 `2.22×1.55×0.46`；layout05 `left_base_cabinet` 测成
   `0.298×0.346×0.447@[1.41,-4.02]`（GT `0.65×1.0×0.89@[0.31,-4.32]`）。
3. **重建盒/尺寸上限双表漂移**：`scene/hybrid.py` 的 `SIZE_CAPS` 常量与
   `configs/fixture_priors.yaml` 并行存在；简化重建盒（fallback box）与背景缩放仅按
   旧常量/整场景分位；超限/极小测量盒未统一按 fixture 先验替代；无 region 的无语义
   聚类落不到实例范围（`measure_region` 的 6cm voxel 连通域常被墙/台面连通）。
4. **上游场景相机标定缺陷（最主要根因）**：
   `tools/phase3_render_scenes.py` 中
   - `_look_at_quat` 把期望的 MuJoCo 相机局部→世界旋转构造成 `r_cv @ diag(1,-1,-1)`，
     正确应为 `r_cv.T @ diag(1,-1,-1)`；非对称视角（除 orbit03/top01 等 r_cv 对称的
     少数视角外）实际渲染朝向 = `cameras.json` 记录的转置。修正前用记录相机矩阵做
     GT 射线可见性检查，planned 实例可见率仅：layout02 1/8、layout04 3/11、
     layout05 4/14、layout07 1/16、layout09 2/13，多数视图实际拍到砖墙/天花附近。
   - `_camera_matrices` 按同一错误约定转回，且把已是角度制的 `model.cam_fovy`（45）
     又做 `np.degrees(45)=2578°`，使 `cameras.json` 的 `fx=458.9` 而非
     `512/(2·tan(45°/2))=618.04`；MoGe 场景深度生成用错 `K` 得到的 `fov_x=58.3°`
     （实际 45°）也造成深度尺度偏差。
   - 证据：修复相机约定后，4 个可见 free object 视图的重投影与彩色像素质心吻合
     1–8 px；旧数据仅对称视角自洽；`p2s_design` 独立复算确认公式与实测，批准重渲染。

## 1. 输入修复与自检

1. **保留旧输入**：`/mnt/E/pixel2sim/scenes_p3_broken_baseline/` 保存完整旧
   RGB/cameras/plans/depth（旧基线 1/47 与 Phase 3–5 场景数字均基于该代输入，见验收
   报告追溯章节）。
2. **修复渲染器**：`tools/phase3_render_scenes.py`
   - `_look_at_quat`: `r_mj = r_cv.T @ diag(1,-1,-1)`；
   - `_camera_matrices`: `r_cv = diag(1,-1,-1) @ r_mj.T`，`fovy = cam_fovy`（不再
     `degrees`），并按实际 `fovy` 写 K；新增纯函数 `_cv_camera_from_pose` 供单测；
   - 相机 `FOVY_DEG` 45→55°（同一 16 视角布局；为满足「≥70% planned 实例在 ≥2 视角
     可见」门禁：45° 时 layout05 仅 8/14，55° 时 14/14），并将 `fovy_deg` 写入
     `cameras.json`。
   - 单测：`tests/unit/scene/test_scene_camera_calibration.py`（19 passed：look_at→矩阵
     →四元数→矩阵往返、投影/主点、focal 不再二次转度）。
3. **重渲 5 场景**：`scenes_p3/<scene>/rgb/`、`cameras.json`、`free_objects.json`、
   `scene_meta.json` 由修复后渲染器生成；缓存目录 `scenes_p3` 的 plan 由
   `phase3_build_scene_plans.py` 重建（恢复 free 标记）。
4. **标定自检** `tools/phase6/verify_render_calibration.py`（强制门禁，报告
   `/mnt/E/pixel2sim/runs_p6/render_calibration.json`）：
   - quat 往返最大误差 ≤1e-6；
   - 每视角 `fx` 与 `res/(2·tan(fovy/2))` 绝对误差 ≤1e-6、K 主点居中、R 正交 det=1；
   - GT 射线可见性：planned 实例 ≥2 视角可见比例（50% 网格射线、≥3 射线/视角）：
     layout02 8/8、layout04 10/11、layout05 14/14、layout07 16/16、layout09 13/13
     （全部 ≥70%）；
   - YCB 适配器同自检（`tools/phase5/ycbv_prepare.py` 路线）：K 与 BOP
     `scene_camera.json` 逐项误差 0、T 正交/首帧世界系；GT 物体原点投影落入可见掩码
     （8px 膨胀）比例 0.883–0.972（5/5 通过）。
5. **重跑 MoGe 场景深度**：`tools/phase4/perceive_scene_depth.py` 用修复后的
   `fov_x`（45° 等价换算）重新生成 5 场景 `depth/`、`valid/` 与 `depth_meta.json`。
6. **度量深度二次校准**：新 MoGe 深度已接近公制但存在逐视角尺度偏差（GT 几何检验
   显示 per-view ratio 0.82–1.47）。输入包内的纯色 free object 是已知 3D 锚点
   （`free_objects.json`）；对每个可见其颜色连通域的视角，
   `scale = z_true / median(raw_depth)`（在投影锚点 18 px 内取最近颜色连通域，避免
   台面彩绘误检）。5 场景标定覆盖：layout02/04/07 16/16、layout09 10/16、
   layout05 3/16（其余视角用已标定尺度中位数回退，raw 本身接近公制）；
   例：layout02 scales 0.69–1.07，layout04 0.82–1.90，layout07 1.06–1.35，
   layout09 0.85–1.45。

## 2. 三类计划根因的修复

| 根因 | 修复 | 代码/配置 |
| :--- | :--- | :--- |
| 测量区域缺失/过宽 | 逐视角法向（朝向相机）选轴对齐竖直面；按平面坐标聚类成面 runs；按高度带（base/upper）与切向支撑轮廓切分（支撑谷底 ≤0.35 中位数处断开），去掉同时出现在 base/upper 且切向重合 >0.8 的墙面 run；不再用整象限裁剪 | `src/p2s/measurement/scene_fixtures.py`（`_extract_runs`/`_filter_wall_pairs`/`_split_runs`）、`tests/unit/measurement/test_scene_fixtures.py` |
| 摆位塌缩/同类多实例 | 同一条壁面 run 按类别先验宽度平铺为多实例，切向位置用 `copy_pose.row_initial_poses`（`Pose`/朝向）生成拷贝摆位；深度由墙面距离（0.35–0.9m 有效）或类别先验补全，底/顶按 base/upper 先验高度与地面/台面约束；与墙/岛/上柜类别对齐 | 同上（`_generate_tiles`）；`measure_plan_fixtures` |
| 重建盒/尺寸上限双表 | 删除 `hybrid.py` 的 `SIZE_CAPS` 常量；`cap_measured_box` 从 `configs/fixture_priors.yaml` 的 `axes_m`/`extent_m`/`height_m` 读取上限并保留底面；无测量候选项的 plan 条目写 prior fallback 盒并标 `untrusted`；`p3_free_*` 仍用输入 free object spawn 规格 | `src/p2s/scene/hybrid.py`、`src/p2s/measurement/fixture_priors.py` |

新测量模块接口：`measure_plan_fixtures(scene_input, plan, priors_path=None, legacy=False)`
返回每个 plan fixture 的 box（min/max/size/center/source/untrusted/band/plane/tangent）。
`legacy=True` 复现 Phase 5 背景 fallback（全场景 2–98% 分位 + 旧 `SIZE_CAPS`），仅用于
新输入上的 before 对照。

## 3. 复测入口与结果（CP2 口径）

- 复评模式：`tools/phase4/hybrid_eval.py --replay fixed|legacy --plan-root ... --run-id ...`
  不调用任何模型：对每个 plan 条目用测得盒写 `object.xml`（box geom 精确 AABB）
  + `facts.json`，`scene.assembly.integrate` 生成 `scene.xml`。
- 评估：`tools/phase6/fixture_fidelity_eval.py`（CP2 口径：planned group GT 实例、
  bbox IoU≥0.3 贪心一对一匹配，匹配对三边最大相对误差中位数）。

| 输入/代码 | predicted | matched | 覆盖率 | 匹配对尺寸误差中位数 | 证据 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| 旧输入 baseline（Phase 5 hybrid_final，参考） | 47 | 1 | 1/47 = 2.1% | 0.2024（仅 1 对，附注） | `runs_p5/fixture_baseline_hybrid_final_v2.json` |
| 新输入 + legacy 旧测量/摆位代码 | 40 | 0 | 0.0% | — | `runs_p6/p1/eval_legacy.json` |
| **新输入 + 新测量/摆位代码** | **40** | **13** | **13/40 = 32.5%** | **0.2269** | `runs_p6/p1/eval_fixed.json` |

逐场景（new fixed）：layout02 4/8 (0.364 err median0.257)、layout04 1/8 (0.047)、
layout05 2/8 (0.113)、layout07 2/8 (0.227)、layout09 4/8 (0.238)。
F1 硬门禁：覆盖率 ≥30% **通过**（32.5%，绝对匹配 13）；尺寸误差中位数 ≤0.25 **通过**
（0.2269）。软目标覆盖率 ≥60% **未达（如实记录，不改门槛）**。
静态审计：Phase 5 已在旧输入 Phase 3 delivered 上记录轮廓 6 + 边缘 7 issues；本次
P1 的 L1 静态审计模块与单测在 D1 回归中保持通过；box-proxy replay 不运行 SAM 掩码
感知，因此回放场景没有 observed masks，静态审计对这些对象如实记为无掩码跳过
（不以渲染盒自造观测掩码）。故障注入复测：15/15 检测、15/15 归因、3/3 小件删除
（`docs/phase6/fault_injection.md`、`runs_p6/p1/fault_injection/fault_injection.json`）。

## 4. 追溯说明（供 P8 写入验收报告）

旧输入上的 Phase 3–5 场景相关数字均基于「旧标定输入」：fixture 覆盖率 1/47、
C5 场景门禁 5/5（模板判定）、D6 场景相似度、外观/帧检查结果只能作为历史记录，
不与新输入数字直接混比；本阶段在新输入上报告 before（legacy）与 after（fixed），
并在最终验收报告的「Phase 3–5 场景输入标定缺陷追溯影响」章节列出重算计划。
