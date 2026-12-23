# Phase 9 P1 · 测量闭环（F1）

- 运行根：`/mnt/E/pixel2sim/runs_p9/p1/`（9 场景单遍+会话内重测，watchdog
  `p9-p1-loop-all`，rc0 9/9；墙钟 5921.7 s ≈ 98.7 min，4 场景并发、GPU 锁串行）。
- 评测：`tools/phase9/measure_loop_eval.py` → `runs_p9/p1/measure_loop_summary.json`；
  故障注入 `tools/phase9/measure_loop_injection.py` → `measure_loop_injection.json`。
- 判据来源：`configs/gate_p9.yaml`（`configs/gate_p9.yaml:F1`）。

## 1. 根因发现（首要因子被直接定位）

Phase 8 差距分析的首因子「57–80% 对象降级 depth-region fallback（SAM3 多视图关联
失败）」经 P1 日志核查，**直接根因是并发场景进程的 CUDA 显存 OOM**：

- Phase 8 `run_p3_all.py` 并发 4 个场景进程，每个进程在 `fit`/`look`/`twin` 渲染后
  PyTorch caching allocator 保留数 GB 显存；`gpu_lock` 只串行化时间、不释放缓存，
  后续 SAM3 worker 报 `torch.OutOfMemoryError: ... total 23.56 GiB ... free 30 MiB`
  （见 `runs_p8/p3/<scene>/traces/tool_receipts.jsonl` 中 `measure` 回执错误），
  `measure` 工具因此失败，协调器转入主机 `depth_region_cluster` 兜底（标 low）。
- 修复：`src/p2s/gpu_lock.py::_release_cuda_cache()` 在每次串行 GPU 段结束调用
  `torch.cuda.empty_cache()`；运行器设 `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`。

## 2. P1 机制实现

1. **多视图关联升级**（`src/p2s/measurement/association.py`，向后兼容）：
   - 多候选参考视图（按 score/点数排序最多 4 个）逐一代入并择优，而非只押最高分视图；
   - 几何一致性 = 2D 掩码-投影盒 IoU **或** 反投影点落入参考盒比例 ≥0.25；
   - 可选跨视图外观特征门（逐视图掩码区域颜色直方图余弦相似度 ≥0.70）；
   - 分级降级：多视图 → 单视图高置信（`mode=single_view`，标 `low`+`remeasure_queued`）
     → depth-region fallback（最后手段，标 `low`）。
2. **会话内重测/回炉**（`src/p2s/measurement/recheck.py`）：
   - 低置信/兜底对象定稿前强制入队 `remeasure_queued`；
   - 多视图掩码并集（无掩码视图用深度区域掩码并记录）+ MoGe 反投影点云
     + 可选 visualization-hull 视图尺度对齐（`visual_hull_scales`）+ 空间支撑过滤；
   - 无 GT 尺度约束：`configs/fixture_priors.yaml` 类目区间命中即 `constrain_box`；
     未覆盖类目走 `point_cloud_scale_estimate` 并记录覆盖率与降级路径；
   - 协调器 `_ensure_exported` 钩子：低置信对象在最终装配前自动回炉，回炉成功后同步
     更新 fallback 初始位姿；回炉失败标 `recheck_exhausted` + 错误（不静默定稿）。
3. **故障注入 + 负样本**（`tools/phase9/measure_loop_injection.py`）：15 例
   （关联失败 5 / 深度缺口 5 / 遮挡 5）全部追溯恢复 **15/15**；5 个健康高置信负样本
   零误触发（`negative_false_recheck=0`）。单测 19 条
   （`tests/unit/measurement/test_phase9_remeasure.py`）。

## 3. 9 场景结果（单遍+会话内重测）

| 场景 | 规划对象 | depth-region fallback | low/untrusted | 回炉对象 | Obj@25% | Pair@10cm | OCD cm | P-Pen(rest)% | Closed 主% |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| layout02 | 10 | 0 | 0 | 3 | 0.300 | 0.0909 | 43.28 | 20.00 | 100.0 |
| layout03 | 10 | 0 | 0 | 0 | 0.200 | 0.0000 | 85.89 | 7.35 | 100.0 |
| layout04 | 10 | 0 | 0 | 5 | 0.200 | 0.0000 | 98.87 | 4.55 | 100.0 |
| layout05 | 10 | 0 | 0 | 3 | 0.200 | 0.0000 | 13.29 | 11.11 | 100.0 |
| layout06 | 10 | 0 | 0 | 1 | 0.400 | 0.0909 | 65.14 | 7.58 | 100.0 |
| layout07 | 10 | 0 | 1 | 4 | 0.400 | 0.0345 | 92.17 | 3.03 | 100.0 |
| layout08 | 10 | 0 | 0 | 3 | 0.100 | 0.0000 | 134.24 | 3.03 | 100.0 |
| layout09 | 10 | 0 | 3 | 3 | 0.000 | 0.0000 | 185.40 | 16.67 | 100.0 |
| layout10 | 10 | 0 | 0 | 2 | 0.300 | 0.1000 | 42.83 | 5.45 | 100.0 |
| **9 场景等权** | **90** | **0 (0%)** | **4 (4.44%)** | 24 | **0.2333** | **0.03514** | **84.57** | 中位 7.35 | 100.0 |

- 调用：合计 **672 calls**（64–78/场景，均值 74.7；较 Phase 8 739/82.1 略降，
  预算沿用 Phase 8 CP2 上限 1665）。所有 90 计划对象均有 facts 并交付
  （Phase 8 为 88/90，layout05/09 `p3_free_box` unresolved 已消除）。
- 回炉 24 对象；其中先验命中（类别覆盖）与未命中降级（点云尺度估计）分别记录在
  `facts.json:confidence.prior_matched/degraded_path`（如 `kitchen_island`、
  `range_hood` 等类目不在 `fixture_priors.yaml` 覆盖内 → 点云尺度降级，已披露）。
- 残余 low/untrusted 4 对象：layout07 `p3_dishwasher`（回炉后约束仍 untrusted）；
  layout09 `countertop_microwave`/`refrigerator`（回炉后 untrusted）与
  `p3_free_cylinder`（回炉失败 `no view produced enough points`，`recheck_exhausted`，
  小型自由件；仍保留于场景，不删除）。
- 相对 Phase 8 清洁基线：Obj@25% 0.144 → **0.233**（+62%）；Pair@10cm 0.0038 →
  **0.0351**（×9.2）；OCD 84.78 → **84.57 cm**（−0.21 cm，几乎不变）；P-Pen(rest)
  中位 25.0 → **7.35%**；Closed 主维持 100%。

## 4. F1 判定（两态，不改门槛）

| 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :--- |
| ① depth-region fallback 占比 | 硬 ≤20%（软 ≤10%） | **0.0%**（另：low/untrusted 4.44%） | **过（硬+软）** |
| ② Obj@25% | 硬 ≥0.30（软 ≥0.42） | **0.2333** | **未达（硬）** |
| ③ Pair@10cm | 硬 ≥0.05（软 ≥0.15） | **0.0351** | **未达（硬）** |
| ④ OCD | 硬 ≤50 cm | **84.57 cm** | **未达（硬）** |
| 重测机制单测+故障注入 | 过 | 单测 19 passed；注入 15/15 + 负样本 0 误改 | **过** |

**F1 整体（硬）判定：未达**（①与机制门通过；②③④未达，如实记录）。相对基线的
收益显著（Obj +62%、Pair ×9.2、fallback 0%、P-Pen 中位 25→7.35%），但测量盒精度
之外，**摆位/拟合残差成为 Obj/Pair/OCD 的主要限制**（e.g. layout08/09 OCD
134/185 cm 而测量 fallback 已为 0）→ 由 P2 联合修复与 P3 深化编排继续处理。
