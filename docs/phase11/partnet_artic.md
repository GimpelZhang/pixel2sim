# Phase 11 P5 · PartNet-Mobility-77 与铰接补齐（F5）

- 数据落位（CP0 下载许可，2026-12-24 用户批准）：
  `/mnt/E/pixel2sim/datasets/partnet_mobility/`
  * 归档 `partnet_mobility_pilot_500.tar.gz`（440,660,164 bytes）；解压
    `partnet_mobility_pilot_500/`（500 个不同 PartNet-Mobility 对象，含
    `mobility.urdf`/`mobility_v2.json`/OBJ/MTL；来源为 HuggingFace 社区镜像
    `va1bhavagrawa1/partnet-mobility-pilot-500`，SAPIEN PartNet-Mobility 派生）。
  * **来源差异披露（必读）**：归档实测 SHA-256
    `284f0fe3382328a1f5e1ded68c6b795a8367ccdfe945e0464b8f33496f494815`
    与镜像 README 声明的 `940b218cae37b62ab07ed15f7395f8b022e14e32f543e2284a91048e9e3cd31c`
    **不一致**（镜像 README 可能过期/更新）；仅用于内部评测，12/12 对象 URDF/OBJ 解析
    与 E.6 实测通过作为内容佐证；任何引用 PartNet 数字的对外结论必须脚注此来源差异。
    官方 `sapien-sim/PartNetMobility` HF 数据集为 manual gated，未在无凭证下获取。
- 评测工具：`tools/phase11/partnet_sample_eval.py`（URDF→MJCF 转换 + 冻结 Phase 8
  E.6 实现 `p2s.metrics.ppen_paper.evaluate_scene`：manifold3d 双精度，
  `d=2V/(AD)>0.005`，0.005 阈值不变；rest + E.6 状态集）；汇总
  `tools/phase11/partnet_artic_run.py`。
- 抽样清单与解析日志：`runs_p11/p5/partnet_parsing_log.json`、
  `runs_p11/p5/partnet_sample_eval.json`、转换 MJCF
  `runs_p11/p5/partnet_mjcf/*.xml`。

## 1. F5① PartNet-Mobility-77 抽样测算（硬，≥10 对象）

抽样规则：确定性（上游 manifest 排序）+ hinge/slider 交替 + 类目多样；过滤可测
links≥2 的对象，取 12 个（≥10 硬门槛）。结果（`partnet_sample_eval.json`）：

| 对象 | 类目 | 运动 | 可测 links | 关节 | rest 穿透对/检查对 | rest P-Pen% | any-state 穿透对象 | 评估状态数 |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: |
| 100031 | Kettle | slider | 2 | 1 | 0/1 | 0.0 | — | 138 |
| 100055 | KitchenPot | slider | 2 | 1 | 0/1 | 0.0 | — | 138 |
| 100056 | KitchenPot | slider | 2 | 1 | 0/1 | 0.0 | — | 138 |
| 101786 | Pen | slider | 2 | 1 | 0/1 | 0.0 | — | 138 |
| 102714 | Kettle | slider | 2 | 2 | 0/1 | 0.0 | — | 273 |
| 100221 | Box | hinge | 2 | 1 | 0/1 | 0.0 | — | 138 |
| 100224 | Box | hinge | 5 | 4 | 0/10 | 0.0 | — | 420（cap） |
| 102802 | Window | slider | 3 | 2 | 0/3 | 0.0 | — | 273 |
| 100243 | Box | hinge | 2 | 1 | 0/1 | 0.0 | 100243 | 138 |
| 102803 | Window | slider | 3 | 2 | 0/3 | 0.0 | — | 273 |
| 100249 | Suitcase | hinge | 2 | 1 | 0/1 | 0.0 | — | 138 |
| 102903 | Window | slider | 3 | 3 | 0/3 | 0.0 | — | 420（cap） |

- **12/12 对象解析+实测成功**（硬 ≥10 → **过**）；rest `P-Pen%` 均值 **0.0%**；
  rest 有穿透对象 **0/12**；any-state（sweeps+combinations+protocol）有穿透对象
  **1/12**（100243 Box：hinge 扫掠时移动 link 与其余 link 交叠，最大 d≈0.0068
  >0.005，状态 `sweeps:100243`）。2 个对象达状态上限 420（100224 4 关节 sweeps
  419+rest；102903 3 关节 420）；其余未触发上限。
- 诚实披露：PartNet visual 网格含大量非闭合/非流形组件（E.6 预处理器按原文不补洞，
  仅闭合流形组件参与实体求交；`unmeasured_components` 计入各对象结果），因此这是
  **GT 资产自身**的 E.6 口径实体穿透统计，不等同论文 Table E.6 对重建资产的评测；
  不对外与论文方法列并排比较。

## 2. F5② range IoU 扩展到全部 range 收窄对象（硬）

- 扫描冻结运行全部 `joint_repair_ledger.json`（`runs_p9/p2` + `runs_p9/p3`；
  排除调试根 `p2_dbg`）：narrowed 记录 **7 对象 / 11 关节**，全部已评估（missing=[]）。
- 结果（`partnet_artic_summary.json`）：

| 场景 | 对象 | 源 | range IoU | 运动能力 | sweep 前→后 |
| :--- | :--- | :--- | ---: | :--- | ---: |
| layout03 | range_oven | p2 | 0.107 | severely_narrowed | 1→0 |
| layout04 | oven_microwave_stack | p2 | 0.723 | narrowed | 1→0 |
| layout06 | p3_microwave | p2 | 0.031 | severely_narrowed | 1→0 |
| layout06 | p3_range | p2 | 0.016 | severely_narrowed | 1→0 |
| layout08 | microwave | p2 | 0.050 | severely_narrowed | 2→0 |
| layout03 | dishwasher | p3 | 0.011 | severely_narrowed | 1→0 |
| layout08 | range_oven | p3 | 0.453 | severely_narrowed | 1→7 |

- 全量 7 对象均值 **0.1987**（Phase 10 的 5 对象 gate 子集均值 0.1854 保留对照）；
  11 关节。异常披露：layout08 range_oven（p3 ledger）修复后 sweep 对 1→7（修复未减反增，
  如实记录，不掩盖）。**F5② 判定：过（硬）**（评测已扩展到全部 range 收窄对象）。

## 3. F5③ Astra 软探索

沿用 Phase 9/10 调查（仅 gpt-6-luna 端点可用、无公开官方实现）：
`astra_obtained=false`，软探索项不扣分。

## 4. F5 判定

| 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| ① PartNet-Mobility-77 落位+抽样 ≥10 对象（E.6 口径） | 硬 ≥10 | 数据落位；**12/12 实测**（rest P-Pen 0%，any-state 1/12） | **过（硬）** |
| ② range IoU 全 range 收窄对象扩展 | 硬 | **7 对象 11 关节**（p2+p3），均值 0.1987 | **过（硬）** |
| ③ Astra 软探索 | 软 | 未获得（记录） | — |

**F5 整体（硬）判定：过**（① ② 过硬；来源 sha256 差异已显著披露）。
