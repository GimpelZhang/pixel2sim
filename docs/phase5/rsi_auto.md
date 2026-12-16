# Phase 5 P7/E8 · 完整 RSI 一轮自动迭代

## 流程与机制

- **自动候选生成**（`tools/phase5/rsi_auto.py generate`）：扫描 96 个 Phase 3/4 程序，按结构模式匹配
  （变量/常量剥离）与跨程序复现门槛（≥3 物体且 ≥3 次）生成纯函数候选（签名 + 实现草稿 + 证据 + 合成/真实输入），
  输出到 `<out>/candidates/`；已存在 helper 名称跳过。
- **双端等价性门禁**（`gate`）：先做 AST 纯净性/安全静态检查（仅算术、无 import/call/attribute/赋值/循环），
  再在合成用例 + 真实程序输入（从命中片段所在程序的数值环境提取实参）上比较 native Python scalar 与 torch tensor
  重放（值容差 1e-6、输入不变、输出 Tensor dtype、自动微分梯度与有限差分一致）；任一项不一致即拒绝。
- **自动回归准入**（`admit`）：门禁通过的候选进入 gate-and-hold（`pending_cp3.json`），需 D1 回归 `ok=true` 才
  进入「待合入」；**CP3 人工终审通过前不写入 `src/p2s/dsl/helpers.py`**。
- 配置 `configs/rsi_auto.yaml`；单测 `tests/unit/metrics/test_rsi_auto.py`（含故意不等价候选被拒用例：float 转换 /
  bool 张量运算 / 非纯函数含调用或 import）。

## 本轮候选台账

| 模板 | 命中对象 | 命中次数 | 达阈值 | 门禁 |
| :--- | ---: | ---: | :---: | :---: |
| `centered_below` | 4 | 5 | True | 接受 |
| `midpoint` | 2 | 3 | False | 未达阈值未生成 |

候选 `centered_below(top, height, divisor=2.0)`：`return top - height / divisor`；证据 4 程序/5 处
（`collar_zc = collar_top - collar_H / 2.0`、`z_deck = Ht - tw / 2`、`yf = bag_cy - bag_d / 2`、`Rm = Rw - Tw / 2`、
`r_out = Rm - Tw / 4`）。门禁结果：

- accepted = ['centered_below']；rejected = []；检查用例数 8（合成 3 + 真实 5，全部 value_diff ≤ 2.4e-9、grad_ok=True）。
- 候选文件：`/mnt/E/pixel2sim/runs_p5/rsi_auto/candidates/centered_below.json`；门禁报告：`gate_report.json`。

## 准入与上线

- CP3：设计会话 `p2s_design` 初审通过（2026-12-15），用户终审批准上线 `centered_below`（2026-12-16）。
  已写入 `src/p2s/dsl/helpers.py`（`HELPER_NAMES` 更新、docstring/单位说明/使用示例）、单测 `tests/unit/dsl/test_helpers.py`、
  `docs/phase3/authoring_guide.md` §7 helper 表补行。
- 自动回归准入：最终 D1 回归 run1（det 配置，commit e73c1a0）`ok=true`（unit 454 passed / 30 skipped、benchmark 30/30、scenes 5/5、objects 20/20）；`admission_report.json` 记录 gate-and-hold 决策 **admitted_pending_cp3**、`pending_cp3`=['centered_below']；
CP3 终审批准后已写入 `helpers.py`（commit e73c1a0），最终 D1 回归 run1/run2 均 `ok=true`、compare `ok=true`（1e-4），
E8 闭环；run2 同配置重放结果见 `docs/phase5/regression.md`。
