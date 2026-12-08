# 工作单元任务书 · DSL 批量评估（拓扑 trace + 顶点批量重算）

> 状态：待启动（新会话）。验收标准由 p2s_design 定，见 §4。

## 1. 背景与现状

4 个重型基准程序（bottle_warmer、lantern、eyelash_comb、back_scrubber）在 frozen
配置下的完整流程（辨识 → CEM → 300 步 Adam）用时：

| 物体 | 改前 | 当前 |
| :--- | ---: | ---: |
| bottle_warmer | 47.3 s | **45.3 s** |
| lantern | 45.9 s | **32.1 s** |
| eyelash_comb | 30.2 s | **29.3 s** |
| back_scrubber | 30.1 s | **30.8 s** |

3/4 仍超过 30 s 硬上限。bottle_warmer 的辨识（16 常量 × 2 扰动）+ CEM（128 次评估）
就占 ~36 s，Adam 被截止跳过（`adam_s = 0.001`）——拟合从未进入梯度精修。

## 2. 归因（本会话已完成）

bottle_warmer 单次 `_make_scene`（拟合同路径）实测：

| 条件 | 耗时 |
| :--- | ---: |
| requires_grad=False | 238.8 ms |
| requires_grad=True（图构建） | 298.5 ms |
| 图 + backward（一步 Adam 的量级） | 357.0 ms |

- 自动求导图构建只占 ~25%（60 ms）；**~75% 是 Python 逐实体循环 + 逐点小张量**。
- 光栅化与场景构建的确定性已探针验证：同一场景三次光栅化差异 0.0，两次建场景
  顶点差异 0.0。B8 的非确定性不来自光栅化。
- 结论：批量收益来自跨实体批量建网格与消除逐点列表重建，不是关梯度；拓扑 trace
  可进一步省掉每次评估的程序顶层重执行（当前仅 ~3 ms，次要）。

## 3. 目标设计

1. **拓扑 trace**：对每个程序执行一次，记录实体/操作序列与非随动参数；拟合循环
   只注入常量并重算顶点（顶点位置全部为批量张量运算）。
2. **跨实体批量**：`build_primitive` 增加批量入口（同一图元类型的 N 个实体一次
   建网格；不同图元分桶），loft 的逐截面与 cap 批量。
3. **profile 批量传递**：程序的张量路径直接产出 `(xs, ys)` 批量张量（程序侧由
   p2s_design 负责），kernel 接受批量 profile，不再逐点重建列表。
4. 不改任何验收口径、不改 benchmark 程序语义。

## 4. 验收标准（p2s_design 定）

1. 4 个超时物体的完整流程（frozen，含 Adam）**≤30 s**。
2. 所有程序 IoU 与现版本**完全一致**：先用 1 个真实程序做 trace 等价性验证，
   再全量 30 个核对。
3. 现有 **95 个单测全过**，并新增「批量路径 vs 逐点路径」等价性测试。
4. 不改任何验收口径。

## 5. 验证流程

1. 单程序 trace 等价：同一参数下批量路径与现路径的顶点/面片逐元素一致（容差
   1e-6），IoU 完全一致。
2. 4 物体完整流程计时（`p2s fit <obj_dir> --evidence <obj_dir> --max-seconds 30
   --seed 0 --config configs/optimizer.frozen.yaml`）。
3. 30 个基准程序的 IoU 全量核对（`tools/phase2_verify_benchmark.py` 与 B5/B6 报告
   工具）。
4. 完成后才重跑 B5（20×5）与 B6（30×5）——避免第四次重跑。

## 6. 相关文件与现状

- 执行路径：`src/p2s/dsl/twin/scene.py`（`run_program`、`evaluate`、`TwinProgram`）、
  `src/p2s/dsl/twin/kernels.py`（`build_primitive`、`build_loft`、`_points2/_points3`、
  `_cap_triangles`、`_ring_area`）。
- 已做的优化（本会话，均已提交）：编译缓存、程序命名空间复用、列堆叠、标量张量
  缓存、`_ring_area` 单次回读、loft 顶盖缓存。
- 基准程序：`/mnt/E/pixel2sim/benchmark_p2/*/program.py`（归 p2s_design，不在此
  工作单元内改动；program 侧批量 profile 由设计侧配合）。
- 测试：95 个单测（`tests/unit`）。
