# 更正：Phase 15 F1 交付臂 DINOv3 取数错臂与护栏常数钉死假过

- 日期：2026-12-26；设计勘正稿：`p2s_design`（已誊入 `docs/corrections/
  2026-12-26-p15-arm-attribution-dinov3.md`；执行 `p2s_worker16`，补 §2.5 代码路径/行号）。
- 触发：Phase 16 P0 裁定 #1 硬化项「off 臂 fresh 复现校验」失败（仅 DINOv3 一项；
  `runs_p16/p1/off_arm_reproduction.json` + `off_arm_repro_diagnosis.json`，
  watchdog `p16-off-repro` rc=1）。
- 性质：**不改代码、不改阈值、不追溯改判任何 Phase 8–15 封存判定**（F1 本就
  硬未达）；只更正取数归属与护栏记录的真实性，并披露双列重算。P16 的修复措施
  （组合臂材料化 + candidate-arm 实测规则）独立于本勘正。
- 涉及既有文档（仅追加只读回链注记，正文不改）：`docs/phase15/closeout_assessment.md`、
  `docs/phase15/acceptance_report.md`、`configs/gate_p15.yaml`（注释行）。

## 1. 被更正的表述

| 原表述 | 更正后 |
| :--- | :--- |
| `runs_p15/final_gate.json`/`final_gate_inputs.json` F1：`delivered_arm_dinov3 = 0.6584620916108925`（`delivered_arm = p15_combination`） | 该值**不是** `p15_combination` 的实测值，而是 F2 外观臂族/P14 基线常数（0.6584620916108925 = P14 sweep_it3 基线逐位相等）。`p15_combination`（纯几何臂）fresh 实测 = **0.5654023248** |
| F1 五项护栏「delivered_arm_dinov3 不劣于基线 → 过」（p1_fingerprint / p2_center_recovery / p2_recheck_only / p2_support_only / p3_adjacency_guardrail 五臂） | 五臂护栏 `checks.delivered_arm_dinov3` 全部 `candidate = baseline = 0.6584620916108925` **逐位相等**（五个不同几何臂不可能实测出同一常数）——系**常数钉死假过**，非实测；对纯几何臂该维度**结构性不可满足**（几何臂无 room/外观层，渲染停留在天花板③ ≈0.58 水平） |

## 2. 证据

1. **五臂逐位相等**（`runs_p15/final_gate_inputs.json::F1.mechanism_arms.*.guardrail.checks.delivered_arm_dinov3`）：五个机制臂 candidate 与 baseline 均为 0.6584620916108925，`ok: true`。
2. **fresh 实测**（`runs_p16/p1/off_arm_reproduction.json`，P16 off 臂复现校验）：9 项几何/覆盖指标在 `runs_p15/p3/arms/combination_p15` 上**逐项精确复现**（Obj 0.344444 / 同集 0.526316 / Pair 0.057591 / 0.103448 / OCD 79.2925 / 81.7818 / 邻接 1.28982 / 覆盖 47.912415%；residual share 1e-16），唯 DINOv3 fresh = **0.5654023248**（逐场景 0.505–0.616）vs 基线 0.6584620916108925，delta −0.09306。
3. **臂内容归属**（`off_arm_repro_diagnosis.json`）：`combination_p15/scene.xml` 无 room 结构体（无 floor/wall/counter），`appearance_params.json` 仅 `parts/parts_rule`（无 materials/lighting/procedural_textures/photometric_calibration）→ DINO 0.5654 与五天花板③（程序化外观 ≈0.58）一致；而 `runs_p15/p4/delivered_arm`（joint_light_tight_it3）含 room + 完整 P15 appearance 层，P4 探针记录 `joint_light_tight_it3 = 0.6587149024144138`、`p14_sweep_it3_ref/joint_base_repro/joint_light_wide_it3 = 0.6584620916108925`。
4. **两臂非同一几何树**：F2 臂 layout04 无指纹实例（10 对象 vs combo 11）；F2 臂几何指标实测 Obj 0.2667 / OCD 106.32 / Pair 0.0351 / 覆盖 44.65（≠ P15 几何终值 0.3444 / 79.29 / 0.0576 / 47.91）。
5. **根因链**（执行 `p2s_worker16` 补具体路径/行号，P15 产物生成于 pre-debug commit `ef683a2`）：
   a. P15 P5 期 `tools/phase15/assignment_eval.py`（`ef683a2`）把基线常数直灌候选臂 DINO：
      - L119-131 `eval_arm_root()` 只调用 `entity_eval.eval_scene`，**不测量候选臂 DINO**（`metrics` 无 `delivered_arm_dinov3` 键）；
      - L134-139 `_guardrail()` 调 `standardise_metrics(candidate_metrics, dino=baseline["delivered_arm_dinov3"])`，L73-91 `standardise_metrics` 的 `dino` 参数覆盖返回 `"delivered_arm_dinov3": dino` → 五个机制臂/组合臂护栏 check 的 `candidate` 全部等于 `BASELINE_METRICS["delivered_arm_dinov3"]`（L69 = 0.6584620916108925）；
      - L407-408 `assignment_summary.json` 直接写 `"delivered_arm_dinov3": BASELINE_METRICS["delivered_arm_dinov3"]`（L295 同样把 `dino=BASELINE_METRICS[...]` 传入组合臂 standardise）；
      - debug 修复 `d9d48a2` 已在 HEAD 改为：`tools/phase15/assignment_eval.py` L123-160 `measure_arm_dinov3()` 候选臂实测（缓存缺失则 `evaluate_scene_dinov3`，异常/缺失返回 None fail-closed），L163-172 `eval_arm_root` 实际测量，L180-187 `_guardrail` 不再注入基线常数（缺失即 fail）；但已封存的 `runs_p15/p3/assignment_summary.json` 与 p5 产物生成于修复前，未重写。
   b. P16 复核时 `runs_p15/p3/arms/combination_p15` 根下**无** `delivered_arm_dinov3.json` 缓存（仅本次 `delivered_arm_dinov3.p15_off_repro.json`，排除缓存陈旧说）；`tools/phase15/collect_gate_inputs.py`（`ef683a2` L27-38 `F1_KEYS` 含 `delivered_arm_dinov3`，L101-106 `_pick` 自 `runs_p15/p3/assignment_summary.json` 取值，HEAD L27-38/L104 相同）复跑时喂入的是封存 p5 `assignment_summary.json` 中的常数值而非重新实测，故 debug 后 `final_gate.py`（`ef683a2` L182/L239；HEAD L204/L261）仍显示 `delivered_arm_dinov3=0.6584620916108925`、`ok` 恒定。
6. **取数臂标注佐证**：P15 closeout 终表原已把 DINO 标注为 `joint_light_tight_it3`（F2 臂）——「DINO 已过 0.6587」一直只对 F2 臂成立；错的是 F1 侧把它记到 `p15_combination` 名下并据此判护栏通过。

## 3. 影响判定（不追溯改判）

| 项 | 处置 |
| :--- | :--- |
| F1 判定（Obj 0.3444 < 0.42 等 8 条硬未达） | **不变**（未达；不依赖 DINO 维度） |
| 「DINO 已过（0.6587 ≥ 0.65）」 | **维持**，但范围明确=仅 F2 臂 `joint_light_tight_it3`（全量口径）；不外推到几何臂 |
| P1 指纹「已采纳」记录 | DINO 维度**假过**（fresh 0.5654 < 地板 0.6585，本应「已实现未采纳」）；几何四维真实（Obj +1 等）。按不追溯原则不改判，**如实披露为 P15 已知限制** |
| 五项护栏构造 | 纯几何臂缺外观层时 DINO 维度**结构性不可满足**；P16 以组合臂（几何+F2 外观层）材料化修复该维度 |
| 档线公式 / 门槛 | **一字不动**（Obj≥0.42 且 DINO≥0.65；DINO 地板 0.6584620916108925 继续生效） |

**双列重算披露**：几何四指标（Obj/Pair/覆盖/OCD）两列不变；DINO 分臂两值——
`p15_combination` fresh **0.5654023248** / F2 臂 `joint_light_tight_it3`
**0.6587149024144138**（差 2.5e-4 < B8 1e-3，后者与地板同族）。

## 4. 修复措施（P16 执行，非本勘正内容）

1. **组合臂材料化**（P16 裁定 A）：`combination_p15` 几何体 + F2 臂 room/外观层注入
   → 重建 scene.xml；来源清单+sha256 入 `runs_p16/p0/base_arm_manifest.json`；
   清洁五查须过；四几何指标移植后 delta=0。
2. **DINO 复现判据双约束**：① 硬地板 ≥ 0.6584620916108925（不变）；② 与 F2 源值
   0.6587149024144138 偏差披露归因（指纹实例 + 结构注入分列），>B8 1e-3 停下报设计
   会话。① 不过 → 转用户裁定（阈值/基线问题非设计权限）。
3. **candidate-arm 实测规则**（debug H1 沿用）：护栏 DINO 一律候选臂实测、缺失
   fail-closed、禁常数继承；off/on 两态各自实测。
4. 受影响文档追加只读勘正注记（正文不改），回链本文。
