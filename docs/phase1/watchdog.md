# 会话进程看门狗（W0）

本文件说明 `tools/watchdog/` 的设计与**当日长程工作必须遵守的会话协议**。目的：在 Phase 1
执行过程中，不允许出现「子进程卡死 / 看守进程死掉 / 子会话没消息，而本会话不知道」的非决策点停止。

## 1. 组成

| 文件 | 作用 |
| :--- | :--- |
| `tools/watchdog/watchdog.py` | 子进程看守器：进程组隔离、状态文件、总超时、静默超时、重试、外部杀掉、状态查询与事件流。 |
| `tools/watchdog/stop_guard.py` | Claude Code **Stop hook**：有任务在跑、看守死掉、或台账仍有未完成项时阻止回合结束。 |
| `tools/watchdog/session_start.py` | Claude Code **SessionStart hook**：resume/compact 后自动把「在跑的任务 + 台账剩余项」注入会话上下文。 |
| `tools/watchdog/tests/test_watchdog.py` | 14 个 stdlib unittest 用例（pytest 可直接收集）。 |

状态目录：`runs/watchdog/<job>/`，内含 `status.json`、`log.txt`、`heartbeat`。`runs/` 不入库。

## 2. 会话协议（每个长命令都必须照做）

1. **长命令一律包在看守器里**（预计超过 ~60 秒的命令）：
   ```bash
   python3 tools/watchdog/watchdog.py run --name <job> --timeout 3600 --stall-timeout 900 \
       -- <command ...>
   ```
   用 Bash 的 `run_in_background: true` 启动。看守器结束时打印
   `WATCHDOG_JOB <job> <state> exit=<code> ...`，后台任务完成通知会把本会话唤醒。
2. **启动后立刻挂一个事件监控**（可选但推荐）：
   用 Monitor 跑 `watchdog.py watch --jobs <job> --exit-when-idle --poll 5`。
   它只在状态变化和终态时输出行，覆盖 `orphaned/hung/dead` 告警。
3. **静默超时是硬约束**：子进程超过 `--stall-timeout` 无任何输出（或子进程自写的
   `--heartbeat-file` 无更新）即被判定 `stalled` 并整组杀掉（SIGTERM → 10 秒 → SIGKILL），
   本会话收到通知后处理，不允许无限等待。
4. **禁止裸 `&`、`nohup`**：看守器是唯一的后台启动方式；它保证不留下孤儿进程组。
5. **并发任务**用不同 `--name`；`watchdog.py status` 一次看全部；返回值：
   `0` 全成功、`3` 有 running、`4` 有 orphaned/hung、`5` 有失败。
6. **回合结束前**：`watchdog.py status` 必须显示没有 running/orphaned；否则 Stop hook 会阻止结束。

## 3. 非决策点与决策点

- 台账（`~/robot/pixel2sim_phase1_Complete.md`）里还有 `- [ ]` 任务，且会话状态为
  `working` 时，Stop hook 会阻止回合结束并给出原因。这是有意为之。
- 真正需要用户拍板的点（CP1、CP2、计划外架构变更）先执行：
  ```bash
  python3 tools/watchdog/watchdog.py state --set decision_point --note "CP1 原语清单确认"
  ```
  然后向用户提问。用户回答后立刻改回：
  ```bash
  python3 tools/watchdog/watchdog.py state --set working
  ```
- 全部验收完成后 `--set done`，Stop hook 放行。
- Hook 的 `stop_hook_active` 为真时一律放行，避免自激循环。
- Hook 只在**新会话**加载；当前会话由上面的协议人工执行同一套规则。

## 4. 故障处理手册

| 症状（status/告警） | 含义 | 处理 |
| :--- | :--- | :--- |
| `state=stalled` | 子进程静默超时，已整组杀掉 | 看 `log.txt` 尾部判断是慢还是死锁；必要时提高 `--stall-timeout` 重跑 |
| `state=timeout` | 总时长超限 | 拆分任务或提高 `--timeout`；检查是否卡在网络代理 |
| `state=orphaned` | 看守进程死了但子进程还活着 | `watchdog.py kill --job <name>` 后重跑 |
| `state=hung` | 看守进程冻结（status.json 超过 120 秒未更新） | `kill --job` 后重跑；查看系统负载 |
| 后台 Bash 无通知 | harness 层丢失 | `watchdog.py status` + `watch --exit-when-idle` 主动补看 |

## 5. 验证

```bash
python3 -m unittest discover -s tools/watchdog/tests -v   # 14 passed
```

覆盖：成功/失败退出码、总超时、静默超时、子进程心跳、孙进程整组清理、失败重试、
状态聚合（running/failed/orphaned）、Stop hook 的 6 种放行/阻止分支。
