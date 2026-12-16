# Phase 6 P2 · 真实域健壮性与测量评估

## 1. 崩溃根因与恢复（000049 / 000055）

Phase 5 P9 日志（`runs/watchdog/p5-p9-real/log.txt` 第 851、1292 行）显示两个场景在
最后一个物体 autoreset/收尾后、场景 `scene.xml` 已写入并完成作者回合时，子进程被
native 运行时终止：

```
libc++abi: __cxa_guard_acquire detected recursive initialization: ...
[real_photos] 000049: done ok=False calls=None
```

`__cxa_guard_acquire` 递归静态初始化来自子进程收尾/评分阶段的 C++ 扩展静态对象
初始化顺序冲突（原生运行时级 abort，Python 异常无法捕获）；崩溃发生在
`scene.xml` 与 react 轨迹已落盘之后，旧父进程只依赖子进程正常返回的
`real_summary.json`，因此整场数据被丢弃（000049 已导出 2/5、000055 已导出 5/6 也记成错误）。

P2 修复：

- `src/p2s/agents/real_runner.py`：
  - 子进程非零/负信号（`describe_returncode`，如 `killed by SIGABRT (6)`）由
    `run_scene_with_recovery` 捕获；
  - 若 `scene/scene.xml` 存在，`score_scene_artifacts` 从已完成产物恢复：
    重读 `plan.json`、`objects/*/object.xml`、回执 `traces/tool_receipts.jsonl`、
    场景扫描 `scene_scan`（用 `_fixture_exemptions` + `scene_scan`）、交互测试与
    C4/C5 口径，写 `real_summary.json` 并标记 `recovered_from_scene_xml=true`；
  - 丢失子进程 stdout/stderr 时保存 `child_log_tail` 与 `recovery_reason`，不丢产物。
- `tools/phase5/run_real_photos.py` 已接入恢复路径、`configs/real_gates.yaml`
  的修复轮预算/墙钟上限和 `RealBackend(desktop_refine=True)`。
- 单测 `tests/unit/agents/test_real_runner.py`：模拟 `scene.xml` 写完后返回 134
  的崩溃（恢复成功、回执计数、导出列表、C5/interaction 字段）、无 `scene.xml`
  的 `-6` SIGABRT 路径、正常分数路径与回执解析。

## 2. 修复轮预算与集成丢弃/预算耗尽路径

`configs/real_gates.yaml`（P2 显式预算，加载器 `src/p2s/agents/real_gates.py`）：

| 键 | 值 | 含义 |
| :--- | ---: | :--- |
| `max_repair_rounds` | 3 | 每场景修复轮上限 |
| `repair_round_wall_seconds` | 1200 | 单轮修复墙钟上限（20 min） |
| `scene_wall_seconds` | 10800 | 场景总墙钟上限 |
| `object_wall_seconds` | 1800 | 单物体作者墙钟上限 |
| `coordinator_call_cap` / `object_call_cap` | 64 / 24 | 调用上限（沿用 CP0 口径） |
| `duplicate_centres` | `keep_all_instances` | 重复中心不丢弃实例 |
| `allow_unmeasured_repair` | true | 预算耗尽的物体由后续修复轮补全 |

- 重复中心压缩（`scene_coordinator._ensure_exported`）：不再把已重建物体
  `object.xml` 改名为 `.duplicate` 丢弃；所有实例保留，真值同款行在评分侧合并且
  日志只记录「instance retained」。
- 预算耗尽（`ObjectAuthor` 返回 `budget_exhausted` / `wall_clock_exhausted`）：
  不再强行 `finish` 不完整几何；写 `unmeasured.json`（`status=unmeasured`，
  含 failure/budget），初始作者轮跳过 export/pose，修复轮把它加入 implicated
  列表并清除标记后用该轮预算重试；修复轮按 `repair_round_wall_seconds` 切片。
  预算停止记录在 summary 的 `budget_stops`。
- 单测覆盖 gates 配置加载、unmeasured 写入/清除标记；coordinator 修改通过
  D1 回归与后续 P3 端到端验证。

## 3. 桌面物体分割与尺度先验

- `src/p2s/perception/desktop_objects.py`：颜色种子 + SAM-HQ 组合
  - 方案：SAM-HQ 掩码存在时以其为 ROI 与种子；SAM 掩码漏检（空）时从收窄
    ROI 的最近深度前景（前景深度像素本身，避免膨胀引入背景色）取颜色种子；
    SAM 掩码漏入背景时，用 ROI 边框环颜色作背景参考，取对比度 ≥2×Lab 容差的
    前景像素作种子；
  - 小掩码/漏检优先颜色种子，大 SAM 掩码仅在颜色种子覆盖显著且 IoU<0.85 时修复
    （少改 SAM-HQ 的 28/30 既有能力）；
  - 收窄 ROI 沿用 P3/P1 的 `narrow_region`（膨胀 bbox + `pad_fraction`）；
- `src/p2s/mcp_server/backend.py`：`RealBackend(desktop_refine=True)` 在 `measure()`
  掩码对齐后对观测视图执行细化并写回 `evidence/mask/<view>.npy`；
- `src/p2s/measurement/desktop_measure.py`：`desktop_samhq_masks`（整裁剪框
  SAM-HQ 提示）+ `refine_desktop_masks` + `carve_bbox` + `constrain_box`
  并写 `facts.json`（source method `desktop_samhq_color_seed_prior`）；
- `configs/fixture_priors.yaml` 新增 21 个真实桌面类目先验区间（can/canister/
  bottle/cleanser/box/carton/package/bowl/cup/mug/drill/tool/clamp/scissors/
  marker/brick/block/banana/fruit/plate）；测量盒受 `constrain_box` 截断并标记
  untrusted 原因。
- 单测：`tests/unit/perception/test_desktop_objects.py`（3 passed）、
  `tests/unit/measurement/test_desktop_measure.py`（2 passed）、
  `tests/unit/agents/test_real_runner.py` 中桌面 seed/泄漏/前景测试 3 passed。

## 4. 真实域物体测量评估（5 组 YCB-Video 场景，前后对照）

口径与脚本：`tools/phase6/real_measure_eval.py`，结果
`/mnt/E/pixel2sim/runs_p6/p2/real_measure/real_measure.json`。
GT 盒：BOP 帧内 `mask_visib` + 深度反投影（`depth * depth_scale * 0.001`）
转换到 adapted 世界系，取 2–98 百分位 AABB（只含可见表面，是 GT 盒的近似下界）；
预测盒按中心欧氏距离贪心一对一匹配，位置误差为中心距离（m），尺寸误差为三边
最大相对误差。**注意：前后两次预测中心不同，最近邻匹配给出的配对可能变化，
本表是测量机制对照而非同一配对精度提升的统计检验；未改任何阈值。**

| scene | before 位置/尺寸中位 | after 位置/尺寸中位 | before 匹配/预测 | after 匹配/预测 |
| :--- | :---: | :---: | ---: | ---: |
| 000050 | 0.514 / 4.427 | 0.187 / 1.063 | 5/5 | 5/5 |
| 000055 | 0.168 / 0.565 | 0.139 / 1.495 | 6/6 | 6/6 |
| 000049 | 0.231 / 7.318 | 0.368 / 2.866 | 4/5 | 4/5 |
| 000057 | 0.045 / 0.363 | 0.019 / 0.425 | 5/5 | 5/5 |
| 000051 | 0.145 / 1.023 | 0.204 / 2.386 | 5/5 | 5/5 |
| **合并（25 对）** | **0.182 / 1.970** | **0.141 / 1.404** | 25 | 25 |
| **场景中位** | 0.168 / 1.023 | 0.187 / 1.495 | — | — |

诚实结论：

- 合并位置上中位误差下降（0.182→0.141 m），尺寸误差中位下降（1.970→1.404），
  但单场景不一致：000050/000055/000057 位置误差下降，000049/000051 上升；
  尺寸误差仅 000050/000049 改善，其余因 SAM-HQ 整裁剪框提示 + 颜色种子在真实
  纹理桌面上仍会把背景/阴影并入、且 MoGe 深度无绝对尺度锚点（真实桌面场景无
  P1 自由物锚点）而偏大；
- 先验截断只能限制最大边长，不能修正中心深度尺度；因此本 P2 评估只作为机制
  基线，F2 仍须由 P3 端到端复评按双口径（记录 + C4/C5 门禁）判定，不将上述
  数字包装为达标。
