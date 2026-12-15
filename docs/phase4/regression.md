# Phase 4 P0 · 回归基线（D1）

## 一条命令

```bash
tools/run.sh python tests/regression/run_all.py run \
    --out /mnt/E/pixel2sim/regression_p4/runs/<id> \
    --quality configs/quality.baseline.yaml     # 基线（Phase 2/3 拟合语义）
```

默认拟合配置为 `configs/optimizer.regression.yaml`：与 `configs/optimizer.yaml`
相同的搜索/准入设置，但关闭 Adam 精修（`gradient.steps=0`）。原因：nvdiffrast 反向
传播的原子累加非确定性会使同一 seed 在平坦 loss 区域漂移远超 B8 容差（Phase 2 B8
残余已记录）；关闭 Adam 后 CEM + identifiability + admission + parsimony 路径逐位确定，
两次重放完全一致。B6 参数找回协议仍用完整的冻结配置。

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

## 基线（`main` @ `6e6fd7a`，2026-12-15）

确定性基线数据：`/mnt/E/pixel2sim/regression_p4/baseline/det1` 与 `det2`
（配置 `configs/optimizer.regression.yaml` + `configs/quality.baseline.yaml`）。
早先两次使用完整 Adam 的基线（`baseline/run1`、`run2`）在 benchmark/scenes 层完全一致，
但 objects 层的参数/IoU 漂移超出 B8 容差（与 Phase 2 B8 残余一致），因此改用确定性 profile
并重新采集两次基线。

| 层 | 结果（det1） |
| :--- | :--- |
| unit | **408 passed, 30 skipped**, 0 failed |
| benchmark | 30/30 build、30/30 export、30/30 parity |
| scenes | 5/5 加载、5/5 扫描（P-Pen 0%）、5/5 交互通过 |
| objects | 20/20 build、20/20 export、20/20 validate；physics passed 10/20 |

两次确定性基线的比较结果见 `baseline/det_comparison.json`（`ok=true`）。

## 回执扩展（P0 步骤 3）

见 `docs/phase4/receipts.md`：新增 `artifact_digest`、`helper_used`、`context_tokens`；
旧回执可读（缺失字段取默认）。

## 故障注入框架（P0 步骤 4）

`tools/phase4/inject_fault.py`：symlink overlay + `fit.json` / `object.xml` 修改 + 重新
`export_scene`，输出 `injection.json`（含期望检测项）。三类缺陷自测用例在
`/mnt/E/pixel2sim/regression_p4/inject_cases/<scene>/{translate,delete,swap}`。
单测：`tests/unit/scene_loop/test_inject_fault.py`。

## 已知限制

- 碰撞分解已加隔离与 60 s 预算（`physics_export/colliders.py`），避免病态薄件
  在 CoACD 中耗时数十分钟；超时退回整件凸包并记录 `collider_fallback`（只报告，不影响门禁）。
- 基线两次采集之间若新增了测试，unit 计数会增长；比较时要求两侧 0 失败，记录计数变化。
  确定性基线的 `det1`/`det2` 运行于同一套 408 个单测。

## 定稿回归（P10）

全部机制上线后以默认配置（`configs/optimizer.regression.yaml` + `configs/quality.yaml`）
运行两次：`/mnt/E/pixel2sim/regression_p4/final/run1` 与 `run2`，比较结果
`final/comparison.json` **`ok=true`**（unit 408 passed/30 skipped、benchmark 30/30、
scenes 5/5、objects 20/20，physics 10/20；两侧逐项一致）。
