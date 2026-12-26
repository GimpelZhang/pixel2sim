# Phase 4 回执扩展（P0）

Phase 3 的回执 schema 见 `docs/phase3/receipt_schema.md`；本文件只记录 Phase 4 新增的三项字段。
实现：`src/p2s/mcp_server/receipts.py`；单元测试：`tests/unit/mcp_server/test_receipts.py`。

## 新增字段

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `artifact_digest` | str \| null | 本次调用写出/改写的**主产出文件**的 sha256（64 位小写十六进制）；无产出为 null。主产出按动词定义：`write_program`→`program.py`，`build`→`build_status.json`，`measure`→`facts.json`，`fit`/`fit_pose`→`fit.json`，`validate_physics`→`physics_report.json`（`finish`/失败记录分别为 `report.json` / `author_failure_report.json`），`integrate`→`scene/scene.xml`，`export_scene`→`scene/scene_report.json`，`finish`→对应 report。 |
| `helper_used` | list[str] | 本次调用的程序使用的 `p2s.dsl.helpers` 中的纯函数名（AST 检测：导入或调用）。P8 固化的 helper 上线后自动记录；无则为空列表。 |
| `context_tokens` | int \| null | 发起本次调用的最近一次模型回合的 token 数（`usage.input_tokens + usage.output_tokens`）；宿主内部调用（无模型回合）为 null。 |

## 兼容性

- 新回执始终输出这三个字段（无值时为 null / []）。
- **旧回执可读**：`Receipt.from_dict` 只要求 Phase 3 的九个核心字段；三个扩展字段缺失时取默认
  （`None` / `()` / `None`）。
- 严格模式仍拒绝**未知**字段；`strict=False` 时未知字段进入 `extra`，与 Phase 3 行为一致。

## 数据流

1. `ToolResult` 可携带 `artifact_digest` / `helper_used` / `context_tokens`；工具处理器在写出产物后
   用 `p2s.mcp_server.receipts.file_digest` 计算摘要，用
   `p2s.mcp_server.tools_common.program_helpers` 检测 helper。
2. `ToolContext.context_tokens` 由 Agent 循环在每次模型回合后写入（`ObjectAuthor.run`、
   `SceneCoordinator.run`）；注册表把它复制到该回合发出的全部回执。
3. P8 的语料汇总（`regression_p4/receipts_corpus.jsonl`）按 `source_run` 保留原始路径与行号，
   `helper_used` 直接来自回执。
