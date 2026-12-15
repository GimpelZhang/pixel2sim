# Phase 4 P0 · 回归基线（D1）

## 一条命令

```bash
tools/run.sh python tests/regression/run_all.py run \
    --out /mnt/E/pixel2sim/regression_p4/runs/<id> \
    --quality configs/quality.baseline.yaml     # 基线（Phase 2/3 拟合语义）
```

四层（全部在 p2s 容器内、无 Agent 模型调用）：

| 层 | 内容 | 实现 |
| :--- | :--- | :--- |
| `unit` | `pytest tests/unit` 全部单测 | `tests/regression/run_all.py::layer_unit` |
| `benchmark` | 30 个 Phase 2 基准程序 `build + export + parity` | `layer_benchmark` |
| `scenes` | 5 个交付场景 `scene.xml` 加载 + `scene_scan` + 交互测试 | `layer_scenes` |
| `objects` | 20 个 Phase 3 测试物体的已存程序重放：`build + fit + validate` | `layer_objects` |

输出：`<out>/summary.json` 与各层 `records.json`。非拟合输出（单测集合、构建/导出状态、
`spec.json` 摘要、parity 数字、场景扫描与交互、校验状态）逐项比较；拟合输出按 B8 容差比较
（常量差 ≤ 搜索区间宽度 ×10⁻³，Framed IoU 差 ≤10⁻³）。

两次运行比较：

```bash
tools/run.sh python tests/regression/run_all.py compare RUN_A RUN_B --out comparison.json
```

实现：`tests/regression/compare.py`；单测 `tests/unit/regression/test_compare.py`。

## 基线（`main` @ `6e6fd7a`，2026-12-14/15）

数据：`/mnt/E/pixel2sim/regression_p4/baseline/run1`（`summary.json`）。

| 层 | 结果 |
| :--- | :--- |
| unit | **368 passed, 30 skipped**, 0 failed（收集 398 项；skip 为无 extrude/loft 的参数化用例） |
| benchmark | 30/30 build、30/30 export、30/30 parity |
| scenes | 5/5 加载、5/5 扫描（P-Pen 0%）、5/5 交互通过 |
| objects | 20/20 build、20/20 export、20/20 validate；physics passed 10/20 |

## 回执扩展（P0 步骤 3）

见 `docs/phase4/receipts.md`：新增 `artifact_digest`、`helper_used`、`context_tokens`；
旧回执可读（缺失字段取默认）。

## 故障注入框架（P0 步骤 4）

`tools/phase4/inject_fault.py`：symlink overlay + `fit.json` / `object.xml` 修改 + 重新
`export_scene`，输出 `injection.json`（含期望检测项）。三类缺陷自测用例在
`/mnt/E/pixel2sim/regression_p4/inject_cases/<scene>/{translate,delete,swap}`。
单测：`tests/unit/scene_loop/test_inject_fault.py`。

## 已知限制

- `oe_adhesive_transfer_applicator` 的 CoACD 碰撞分解极慢（单物体约 25 分钟），使
  objects 层总耗时远高于其余三层；属于既有的几何分解成本，不影响判定结果。
- 基线 run1（398 个单测）与 run2 之间新增了 Phase 4 机制的单测；两次运行的 unit 收集集合
  不同，比较时按「两侧 0 失败」记录，非拟合输出比较以 benchmark/scenes/objects 为准。
