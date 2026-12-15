# Phase 4 P7 · 工程健壮性（D8）

对应论文 C.2 的 Agent 侧防护。全部用模拟 Agent/子进程测试覆盖，含恶意用例。

## 1. 分级准入（语法 → 白名单 → 编译预检 → 执行 → 回执）

实现：`src/p2s/mcp_server/admission.py`；`write_program` 处理器在写文件前调用。

| 级别 | 失败类型（`error.kind`） | 触发示例 |
| :--- | :--- | :--- |
| syntax | `syntax_error` | 语法错误、超长源码 |
| whitelist | `ast_violation` | 非白名单导入（`import os`）、禁用名字 |
| compile | `compile_error` | AST 通过但 CPython 编译失败 |
| execute | `execution_error` | DSL 执行抛错（`1/0`）、无 Link |
| receipt | 成功返回五级记录 | `admission` 字段逐级列出 |

测试：`tests/unit/mcp_server/test_admission.py`；集成：`tests/integration/test_agent_loop_mock.py`。

## 2. 生成凭证

- 每个 Object Author 运行铸造 `secrets.token_hex(8)`（`generation_id`），写入初始消息与
  compact 后的进度消息。
- `finish` 必须回显 `generation_id`；缺失 → `credential_missing`，错误 → `generation_mismatch`，
  且不写 report、保留现场。
- 测试：`tests/unit/mcp_server/test_robustness.py`、`tests/integration/test_object_author_mock.py`。

## 3. 进程组生命周期

- `src/p2s/agents/process_group.py`：子进程以 `start_new_session=True` 独立进程组启动，
  记录 `/proc/<pid>/stat` 的 starttime 与 pgid；每次生命周期动作前重新校验 pid、starttime、
  pgid（拒绝 pid 复用与僵尸）；`terminate` 先 SIGTERM 组再 SIGKILL。
- 感知 worker 与 Blender/Docker 构建子进程均改为独立进程组。
- 失败类型：`process_identity_mismatch`。
- 测试：`tests/unit/agents/test_process_group.py`。

## 4. 第二消费者

- `src/p2s/mcp_server/consumers.py`：同一注册表投影出 function-calling 规格与 MCP 规格
  （`inputSchema`），校验两者规范化后的 schema 逐 verb 一致；MCP server 由同一
  `ToolRegistry` 构建。
- 测试：`tests/unit/mcp_server/test_consumers.py`（`schema_consistency` 两个角色均通过）。

## 5. 恶意用例与类型化失败清单

| 用例 | 结果 |
| :--- | :--- |
| 不回显凭证 / 错凭证调用 finish | `credential_missing` / `generation_mismatch`，场景保留 |
| 越权动词（object_author 调 integrate 等） | `unknown_verb`（`detail.reason=not_in_role_surface`） |
| 非白名单导入/禁用名字 | `ast_violation`（不落盘） |
| 超大记录（> `max_record_bytes`） | `record_too_large`，回执仍写出 |
| 超预算/收尾预留 | `budget_exhausted` / `finish_phase_restricted` |
| 锚点过期/非数字/提升不等价/重名 | `anchor_stale` / `anchor_not_found` / `anchor_not_numeric` / `hoist_equivalence_failed` / `name_conflict` |

测试总计：`tests/unit/mcp_server`、`tests/unit/agents/test_process_group.py` 与四个模拟集成测试
全部通过（处理器的失败清单也覆盖 `syntax_error`/`compile_error`/`execution_error`）。
