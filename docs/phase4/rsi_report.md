# Phase 4 P8 · 类 RSI 沉淀（回执聚类与 helper 审核）

回执语料：**2031** 条，来自 14 个运行目录；程序：96 个。

## 回执动词与失败分布

| verb | count |
| :--- | ---: |
| read_observation | 443 |
| write_program | 342 |
| build | 302 |
| fit | 247 |
| look | 212 |
| measure | 178 |
| validate_physics | 110 |
| finish | 95 |
| read_facts | 61 |
| read_program | 38 |
| inspect_program | 1 |
| integrate | 1 |
| export_scene | 1 |

| error kind | count |
| :--- | ---: |
| execution_error | 123 |
| finish_phase_restricted | 55 |
| not_found | 45 |
| ast_violation | 10 |

## 高频程序片段（字面量剥离）

| rank | 片段（截断） | 出现次数 | 跨物体数 | 建议 helper |
| ---: | :--- | ---: | ---: | :--- |
| 1 | `base_top = base_bot + base_h` | 20 | 9 | — |
| 2 | `bw_bot = bw_top - 0.04` | 16 | 9 | — |
| 3 | `btn_z_lower = H / 2 - 0.009` | 14 | 9 | — |
| 4 | `bag_w = W * 0.78` | 17 | 8 | — |
| 5 | `Ri = Rc - t` | 13 | 7 | — |
| 6 | `rocker_z = H / 2` | 10 | 7 | — |
| 7 | `upper_btn.cylinder(radius=btn_r, height=btn_h, center=(0, 0, btn_h / 2))` | 13 | 6 | — |
| 8 | `collar_top = pole_top + 0.002` | 11 | 6 | — |
| 9 | `body.box(size=(W, D, H), center=(0, 0, H / 2))` | 9 | 6 | — |
| 10 | `body.rounded_box(size=(W, D, Hb), radius=0.012, center=(0, 0, Hb / 2))` | 9 | 6 | — |

## 审核决定

设计会话 `p2s_design` 于 2026-12-14 初审，按「只固化有回执证据的片段」执行。
最终固化 8 个纯函数到 `src/p2s/dsl/helpers.py`；单元测试
`tests/unit/dsl/test_helpers.py`；`HELPER_NAMES` 供回执检测使用。

| 采纳 helper | 对应片段与频次 | 签名 | 使用示例 |
| :--- | :--- | :--- | :--- |
| `stack_top` | #1 `base_top = base_bot + base_h`（20 次 / 9 物体）与 #8（11 / 6） | `stack_top(bottom, height) -> float` | `z_top = stack_top(base_bot, base_h)` |
| `inset_dim` | #2 `bw_bot = bw_top - 0.04`（16 / 9） | `inset_dim(dim, margin) -> float` | `bw_bot = inset_dim(bw_top, 0.04)` |
| `center_z` | #3/#6/#9/#10 的半高居中写法（合计 42+ 次 / 9 物体） | `center_z(height, base=0.0, offset=0.0) -> float` | `center=(0, 0, center_z(H))` |
| `ratio_dim` | #4 `bag_w = W * 0.78`（17 / 8） | `ratio_dim(dim, ratio) -> float` | `bag_w = ratio_dim(W, 0.78)` |
| `inner_from_wall` | #5 `Ri = Rc - t`（13 / 7） | `inner_from_wall(outer, thickness) -> float` | `ri = inner_from_wall(rc, t)` |
| `standing_cylinder` | #7 `upper_btn.cylinder(..., center=(0,0,btn_h/2))`（13 / 6） | `standing_cylinder(radius, height, at_z=0.0) -> dict` | `link.cylinder(**standing_cylinder(r, h))` |
| `arc_points` | 补证：`sin/cos/radians/append` 圆弧片段聚合 169 次 / 10 物体（≥5 次且跨 ≥3 物体） | `arc_points(radius, start, end, count, center=(0,0), plane="xy")` | `profile = arc_points(r, 0, 180, 16)` |
| `row_offsets` | 补证：`range` 成排坐标片段聚合 59 次 / 13 物体 | `row_offsets(count, spacing_m, origin=(0,0,0), facing_deg=0.0)` | `for pos in row_offsets(3, 0.25)` |

`row_offsets` 与 P4 的拷贝摆位功能相邻，但用途不同：它服务**程序编写**（在一个程序内
生成成排几何），P4 的搜索服务**场景摆位**（对已建成拷贝做 5° 偏航 + 4 cm 搜索）。

**拒绝项（各一行理由）**：

- `aabb_center_size`：无聚类证据；属于测量/宿主工具，不是 Agent 反复手写的片段。
- `lerp`：不在高频片段中，且过于通用，不符合「反复手写且易错」的门槛。
- `mirror_x`：同上，语料中没有达到频次门槛的镜像片段。

**约束核对**：8 个 helper 均为纯函数、无外部状态、不与 `p2s.dsl`（`Program`、`link`、
`param`、`build` 等）现有命名冲突；`from p2s.dsl.helpers import ...` 通过静态白名单
（根 `p2s.dsl` 允许）。`docs/phase3/authoring_guide.md` §7 已加入使用说明，使后续 Agent
用 helper 替代手写片段，否则 `helper_used` 不会触发。

**CP3**：最终清单交用户终审后再视为上线（D1 回归全绿为前置）。

## 复杂度约束

- 只做一次「聚类 → 审核 → 上线」迭代；
- helper 限纯函数、无外部状态、不覆盖现有命名；
- D1 回归全绿后才算上线；回执通过 `helper_used` 记录使用。

## 上线后真实回执证据

最终混合复评运行 `runs_p4/hybrid/hybrid_20261215_1050` 的 `traces/tool_receipts.jsonl` 中
有 9 条回执的 `helper_used` 非空（`center_z`、`standing_cylinder`），证明宿主回退程序与
工具面检测链路在真实运行中生效。
