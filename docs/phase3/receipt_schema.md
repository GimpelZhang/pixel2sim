# Phase 3 工具调用回执 schema

每次工具调用产生且仅产生一条回执，由宿主（工具面/编排层）写入
`/mnt/E/pixel2sim/runs_p3/<run_id>/traces/tool_receipts.jsonl`（每行一条 JSON）。
实现：`src/p2s/mcp_server/receipts.py`（`Receipt`），单元测试
`tests/unit/mcp_server/test_receipts.py`。

## 字段

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `ordinal` | int ≥0 | 该角色（`role`）内的调用序号，从 0 或 1 起连续递增；预算计数以它为准 |
| `verb` | str | 动词名（注册表中的名字，如 `build`、`fit`、`scene_scan`） |
| `args_digest` | str | 参数摘要（`digest_args`，sha256 前 16 位）；不存原始参数值 |
| `elapsed_ms` | float ≥0 | 本次调用墙钟耗时（毫秒） |
| `record_bytes` | int ≥0 | 返回记录（工具结果）的字节数 |
| `images` | int ≥0 | 本次调用随结果返回的图像数量（无图像为 0） |
| `error` | object \| null | 类型化失败：`{"kind": "...", "message": "...", ...}`；成功为 `null` |
| `budget_left` | int ≥0 | 该角色本任务剩余调用次数（熔断依据） |
| `role` | `coordinator` \| `object_author` | 回执归属；场景与子任务分别记账 |

## 类型化错误的 `kind`（P1 使用的稳定取值）

- `unknown_verb`：动词未注册
- `schema_violation`：输入不符合严格模式
- `unimplemented`：动词已注册但实现尚未落地
- `budget_exhausted`：剩余预算不足，调用被熔断
- `execution_error`：实现内部错误（不抛异常，转为回执）

## 不变式

1. 成功与失败都写回执；实现异常不逃逸为 Python 异常。
2. `budget_left` 在**每次**调用后更新；低于收尾预留时只允许 `finish` 与导出类动词。
3. 回执不含环境变量、凭证、原始图像内容或完整参数值。
4. 同一 `run_id` 内，`(role, ordinal)` 唯一；回放按 `ordinal` 排序。
