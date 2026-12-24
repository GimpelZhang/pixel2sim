# Phase 10 长程 runner 规范（EGL / resume / receipts 去重 / watchdog 分段）

本文件固化 Phase 9 暴露并在 Phase 10 强制执行的 runner 规范（计划 v2 P0 步骤 5）。

## 1. 原生渲染与崩溃恢复

1. **`MUJOCO_GL=egl` 外部预置**：所有进入容器/进程的长程 runner 必须设置
   `MUJOCO_GL=egl`（`tools/run.sh` 已默认；python runner 内部 `os.environ.setdefault`
   不足以覆盖进程内二次初始化崩溃的历史根因）。多轮 MuJoCo renderer 二次初始化会触发
   `libc++abi recursive static init` 崩溃；`MUJOCO_GL` 在进程启动前预置可规避。
2. **`--resume` 续跑**：长程场景/对象 runner 必须支持 `--resume`，按已落盘对象
   （`objects/<id>/facts.json` + `program.py` + `fit.json`、`scene/accepted.json`）
   复用已完成成果，不重复调用模型。
3. **GPU 缓存释放**：并发场景进程经 `p2s.gpu_lock` 串行化 GPU 段，每段结束调用
   `torch.cuda.empty_cache()`（`PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`）。

## 2. receipts 去重键（防超时续跑重复计数）

- 调用计数唯一来源：`traces/tool_receipts.jsonl`。
- 续跑/重启可能重复写同一逻辑调用；计数与预算熔断必须按去重键
  `(object_id, round, role, call_seq)` 去重后再聚合（`call_seq` 为对象/轮次内
  单调序号，角色与轮次来自 receipt 字段 `role/round/object_id/call_seq`；
  缺失字段时回退为 receipt 文件内 `(timestamp, role, model)` 的稳定哈希）。
- 实现：`tools/phase10/receipts_dedup.py::count_receipts(run_dir)`；runner 汇总
  调用数必须使用其输出（`unique_calls`），并同时报告 `raw_lines` 与
  `duplicate_lines` 以便审计。

## 3. watchdog 分段

- 任何预计 >60s 的命令必须经 `tools/watchdog/watchdog.py run --name ... --timeout ...
  --stall-timeout ...` 包装（`docs/phase1/watchdog.md` 协议），长程任务设总超时
  ≤ 6h 并对超时任务分段续跑（`--resume` + receipts 去重），避免单任务被 6h watchdog
  总超时截断后重跑导致重复计数。
- runner 自身每 ≤30s 打印心跳/进度行（stdout 或 `--heartbeat-file`），确保 stall
  timeout 不误杀且本会话可观测进度。
- 会话状态用 `watchdog.py state --set working|decision_point|done`；非决策点不得停止。
