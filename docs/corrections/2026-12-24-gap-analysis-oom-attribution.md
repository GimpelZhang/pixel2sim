# 更正：Phase 8「SAM3 多视图关联失败致 57–80% fallback」的归因（CUDA OOM 根因）

- 日期：2026-12-24
- 触发：Phase 9 P1 测量闭环对 Phase 8 `measure` 回执错误的逐条核查（见
  `docs/phase9/measure_loop.md` §1）。Phase 8 差距分析把 57–80% 对象降级
  depth-region fallback 归因为「SAM3 多视图关联失败」；实际回执显示 SAM3 worker
  在调用前即因 `torch.OutOfMemoryError` 退出，关联从未执行。
- 性质：不改代码、不改阈值、不改任何 Phase 8 运行产物与判定；只更正机制归因。
  本阶段在 `src/p2s/gpu_lock.py` 增加 CUDA 缓存释放（Phase 9 代码改动，独立于
  Phase 8 只读证据）。
- 涉及既有文档：`docs/phase8/gap_analysis.md` §2.1（仅追加只读回链注记，正文不改）、
  `docs/phase8/acceptance_report.md` §3 第 1 项叙事引用。

## 1. 被更正的表述

| 原表述（`docs/phase8/gap_analysis.md` §2.1） | 更正后 |
| :--- | :--- |
| 「57–80% 对象为 `depth_region_cluster`（`confidence.kind=low`，**SAM3 多视图关联失败后**由主机深度区域 fallback 兜底）」 | 直接原因是**并发场景进程持有 PyTorch CUDA 缓存导致 SAM3 worker 启动时 CUDA OOM 退出**（`torch.OutOfMemoryError: ... GPU 0 ... free 30.44 MiB`），`measure` 工具因此失败，协调器转 `measure_region`（depth-region）兜底；「多视图关联失败」是错误后的表象标签，非根因。 |

## 2. 证据

- Phase 8 P3 回执（`runs_p8/p3/<scene>/traces/tool_receipts.jsonl`，`verb=measure`
  且 `error.kind=execution_error`）错误消息完整堆栈：
  `PerceptionError: p2s.perception.sam3_worker failed (exit 1)` →
  `sam3/model_builder.py: build_sam3_image_model → model.cuda()` →
  `torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 20.00 MiB. GPU 0
  has a total capacity of 23.56 GiB of which 30.44 MiB is free. Process ... has
  11.84 GiB memory in use. Process ... 4.94 GiB ... 4.40 GiB ... 1.85 GiB`。
- Phase 8 `run_p3_all.py` 并发 4 场景进程；`gpu_lock` 仅串行化调用时间，不释放
  PyTorch caching allocator 保留的显存（fit/look/twin 渲染后各进程保留数 GB），
  后续 SAM3 worker 无可用显存而失败。
- Phase 9 P1 修复（`gpu_lock.py::_release_cuda_cache()` 每段串行 GPU 结束
  `torch.cuda.empty_cache()` + `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`）
  后 9 场景重跑：depth-region fallback **0/90 = 0.0%**（另 low/untrusted 4/90
  = 4.44%），measure 失败仅零星介入，`runs_p9/p1/measure_loop_summary.json`。

## 3. 影响范围

- Phase 8 全部数字与判定（F1–F8、`final_gate.json`、验收报告）**不回改**：
  fallback 率与指标是真实运行结果，与本次机制归因更正不冲突。
- 「测量算法失败」的机制叙事勘正为「GPU 争用致 SAM3 worker 失败」；Phase 9 的
  测量改进（关联升级、回炉、OOM 修复）据此设计并在 F1 中重新测量。
- 后续文档引用此归因时以本文为准；`docs/phase8/gap_analysis.md` 仅在 §2.1 末尾
  追加一行回链注记。
