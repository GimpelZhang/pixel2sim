# Phase 7 P6 · Sim-to-Real 边界量化与端到端门禁（F5）

一句话结论：四维边界在 **P5 v4 真实交付运行**上可重复量化，门禁脚本/schema/负例测试
均通过；但正向门禁如实 **exit 1**——光照（中位亮度相对差 49.2% > 35%、直方图交
0.279 < 0.60）与材质（CIELAB ΔE76 中位 53.18 > 10）两维未过，尺度（2.81% ≤ 5%）
与域迁移（DINOv3 0.392、SigLIP-2 0.361 ≤ 0.60）两维通过。阈值未改，未为使门禁
变绿做任何放宽；光照/材质判为「需干预」边界（输入渲染缺材质/贴图与灯光标定）。

## 1. 命令、输入版本与口径

- 正向门禁（F5 指定命令，默认 run roots 已指向 v4 真实交付运行）：

```bash
tools/run.sh python tools/phase7/sim2real_boundary_eval.py \
    --scenes ycbv:000050,000055,000049,000057,000051 --homebrewed \
    --out /mnt/E/pixel2sim/runs_p7/p6/sim2real_gate.json
```

- 输入版本：commit `5291d71`；同一条命令同时评估
  - 观测输入：`/mnt/E/pixel2sim/datasets/ycbv_adapted/{000050,000055,000049,000057,000051}`、
    `/mnt/E/pixel2sim/datasets/homebrewed_adapted/{000001,000003,000004,000007,000008}`
    （同一套 adapted 输入、BOP 相机、`sensor_depth/` + `sensor_depth_meta.json` 与
    MoGe `depth/`；逐场景 SHA256 指纹写入 `input_version.fingerprint`）；
  - 渲染/交付几何：`/mnt/E/pixel2sim/runs_p7/p5/ycb/ycb_v4` 与
    `/mnt/E/pixel2sim/runs_p7/p5/hb/hb_v4`（P5 v4 真实交付运行，逐场景
    `scene/scene.xml` 为真实物体几何；`objects/<id>/program.py` 完整性由
    `_delivery_is_genuine` 校验，box-proxy/replay 几何会被标为不可计算且永不通过）。
- 校准自检：运行前 `render_calibration.json` 目标 `ok=true`（5 场景 + YCB 5 组
  roundtrip）；证据 `/mnt/E/pixel2sim/runs_p7/p6/render_calibration.json`。
- 尺度维使用 P2 传感器深度留一视角锚点（`leave_one_view_out_sensor`）；材质维 DINOv3
  参考上界取自 P1 新代际 RoboCasa 交付运行
  `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/d6.json`
  （5 场景 DINOv3 均值 0.4935–0.5834，平均 **0.5471**，由
  `_sim_reference_ceiling` 读取）。所有维度无 replay 不可计算项（10/10
  `genuine_delivery.genuine=true`）。

## 2. 四维门禁结果

证据：`/mnt/E/pixel2sim/runs_p7/p6/sim2real_gate.json`（exit 1）。

| 维度 | value | threshold | passed | computable | 规则 |
| :--- | ---: | ---: | :---: | :---: | :--- |
| 尺度 scale | 0.028132 (2.81%) | 0.05 | 是 | 是 | 场景级中位 LOO `|s_est/s_ref−1| <= 5%` |
| 光照 lighting | 0.492266 (49.2%) | 0.35（直方图交阈 0.60） | 否 | 是 | 逐场景相对亮度中位差 ≤35% **或** 直方图交 ≥0.60；本值是 10 场景中位 49.2%、直方图交中位 0.279 |
| 材质 material | 53.1795 (ΔE76) | 10.0（DINO 降幅 ≤0.02） | 否 | 是 | CIELAB ΔE76 中位 ≤10 且 DINOv3 相似度相对参考 0.5471 降幅 ≤0.02；实测 DINO 相似度中位 0.5705、降幅 0.0（高于参考，截断为 0） |
| 域迁移 domain | 0.392038 | 0.60（SigLIP-2 阈 0.60） | 是 | 是 | 场景级平均嵌入余弦距离 ≤0.60（DINOv3 0.392、SigLIP-2 0.361） |

结论：`passed=false`，正向门禁 **exit 1**（存在未过维：lighting、material）。

## 3. 逐场景数值（v4 真实交付）

| 数据集/scene | scale | lighting rel | hist inter | ΔE76 | DINOv3 sim | domain DINOv3 | domain SigLIP-2 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ycbv/000051 | 0.0358 | 0.7946 | 0.0805 | 75.58 | 0.5221 | 0.4519 | 0.4182 |
| ycbv/000057 | 0.0166 | 0.4079 | 0.3110 | 35.80 | 0.5560 | 0.4124 | 0.3637 |
| ycbv/000049 | 0.0416 | 0.0718 | 0.2810 | 46.46 | 0.5747 | 0.3811 | 0.3503 |
| ycbv/000055 | 0.0194 | 0.1675 | 0.3759 | 55.62 | 0.5563 | 0.4228 | 0.3579 |
| ycbv/000050 | 0.0167 | 0.2386 | 0.3035 | 52.41 | 0.5975 | 0.3795 | 0.4398 |
| hb/000001 | 0.0328 | 0.7228 | 0.0700 | 75.35 | 0.5860 | 0.3790 | 0.3535 |
| hb/000003 | 0.0562 | 0.6794 | 0.0696 | 59.83 | 0.5993 | 0.3656 | 0.3784 |
| hb/000004 | 0.1083 | 0.3137 | 0.3326 | 53.94 | 0.6130 | 0.3491 | 0.3230 |
| hb/000007 | 0.0234 | 0.5789 | 0.2776 | 32.25 | 0.5664 | 0.4030 | 0.3517 |
| hb/000008 | 0.0175 | 0.5766 | 0.2421 | 23.23 | 0.5413 | 0.4298 | 0.3661 |

逐场景说明：光照规则逐场景通过 4/10（000049、000055、000050、000004 ≤35%），
其余 6 场景未过，直方图交最高 0.376 < 0.60；材质 ΔE76 全部 10 场景 >10；
域迁移 10/10 通过；尺度 8/10 逐场景 ≤5%（000003 5.62%、000004 10.83% 超出，
场景中位仍 2.81% 通过）。000051 的 `lying_food_can` 因 `mesh_sanitize.py`
移除退化视觉网格（`mesh surface area is too small`）无视觉几何渲染，其材质/域
读数不含该物体（见 P5 报告披露）。

## 4. 每维边界条件（可接受 / 需干预）

| 维度 | 可接受 | 需干预 | 当前判定与补救条件 |
| :--- | :--- | :--- | :--- |
| 尺度 | 场景中位 LOO 相对误差 ≤5% | >5%，或单场景回退锚点 >10% | 通过（2.81%）；HB 000003/000004 单场景超 5%（10.83% 为无传感器回退/平面先验场景）→ 需 BOP 传感器深度标定或桌面先验精度提升 |
| 光照 | 逐场景相对亮度中位差 ≤35% **或** 直方图交 ≥0.60 | 两条件均不满足 | 未过（中位 49.2%、直方图交 0.279）；补救：导出真实灯光/环境（或相机-灯光标定）与背景/桌面材质、拟合场景光照；当前渲染无显式灯光（仅 MuJoCo 默认 headlight）且无纹理 |
| 材质 | ΔE76 中位 ≤10 且 DINOv3 相似度相对域内参考上界降幅 ≤2% | ΔE76 >10 或降幅 >2% | 未过（ΔE 53.18；DINO 降幅 0）；补救：为交付网格导出材质/贴图/UV（当前 OBJ 无 MTL/UV，渲染为默认灰材质），接入 P4 材质采纳与灯光拟合流程后重算 |
| 域迁移 | 场景级平均嵌入余弦距离 DINOv3 ≤0.60 且 SigLIP-2 ≤0.60 | 任一 >0.60 | 通过（0.392 / 0.361）；超阈时需先完成材质/光照补救并复算 |

## 5. 外观软目标（亮度/色差）差距归因

- 真实照片为带纹理、带环境光的 RGB；P5 v4 交付 `scene.xml` 只含几何网格与默认灰
  材质，无 `<light>`（MuJoCo 默认 headlight 随相机）且 OBJ 无 UV/MTL 贴图。因此
  渲染亮度与真实照片亮度分布不一致（逐场景 rel 0.07–0.79），CIELAB 色差主要由
  纹理缺失与单色灰材质贡献（ΔE 23–76），并非相机/姿态或多视几何误差（尺度维
  2.81%、域迁移 0.39 均通过）。
- 与 Phase 6 外观软目标对照：`docs/phase6/appearance_v3.md` 在 RoboCasa 新输入 +
  P1 fixed replay 场景上材质采纳 5/5 场景，但亮度 ≥50% 降幅 0/5、色差 5/5 未维持
  （layout07 恶化 4.3%）；真实域在本门禁上表现为「材质/灯光缺失」边界未闭环，
  需干预（材质/贴图/灯光导出与拟合），而非放宽四维阈值。软目标未达如实记录。

## 6. 可重复性与负例测试

- 正向重复运行：`/mnt/E/pixel2sim/runs_p7/p6/sim2real_gate_repeat.json` 与
  `sim2real_gate.json` 的 `dimensions` 及 10 场景逐项数值**完全相等**（逐字段
  equality=true），两次均 exit 1（未过维相同）。
- 负例测试（`--negative-test`：对观测注入确定性劣化，真实图像 ×0.35 暗化与尺度
  因子 ×8）：`/mnt/E/pixel2sim/runs_p7/p6/sim2real_gate_negative.json`，
  `negative_test_rejected=true`，命令 exit 0（拒绝成立）；劣化后维度：scale 7.225
  失败、lighting 1.282 失败、material ΔE 19.13 失败、domain 0.386 通过（整体门禁
  仍拒绝）。日志：`runs/watchdog/p7-p6-verify/log.txt`。
- 单元测试：`tests/unit/metrics/test_sim2real_boundary.py` 覆盖健康通过、劣化拒绝、
  replay 几何不可计算且不报通过、交付真实性校验。

## 7. 诚实判定与限制

- **F5 硬门禁未达（如实）**：门禁命令/输出 schema（每维 `value`/`threshold`/
  `passed`/`computable`）/可重复性/负例拒绝均满足，但正向门禁 exit 1（lighting、
  material 两维未过）。按「不得放宽阈值换取通过」原则，不修改 35%/0.60、10/0.02、
  0.60、5% 数值；记录为需干预边界。
- 全部维度消费 P2 真实交付渲染与同一输入版本；没有任何维度在 replay/box-proxy
  几何下被报通过（`_delivery_is_genuine` 校验，单测覆盖）。
- 渲染输出 `_boundary_eval_renders/` 作为逐场景证据保存在 P5 v4 场景目录；
  真实场景 000051 的 `lying_food_can` 无视觉网格（消毒产物，碰撞体保留）。
