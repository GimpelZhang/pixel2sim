# NeoWorld-10K Phase 1 语料分析

样本数：80。所有数字均由 `p2s analyze corpus` 生成，可在 `docs/phase1/corpus_stats.json` 中按同名键找到。

## 1. 关节与结构

| 指标 | 值 |
| :--- | :--- |
| 关节类型计数 | `{"prismatic": 393, "revolute": 360}` |
| 关节数量直方图 | `{"0": 1, "1": 16, "2": 16, "3": 12, "4": 8, "5": 2, "6": 7, "8": 2, "9": 1, "14": 1, "18": 1, "25": 2, "27": 1, "32": 1, "33": 2, "34": 1, "35": 1, "45": 1, "55": 1, "56": 1, "61": 1, "67": 1}` |
| q0 非零的资产 | 0 |
| 含 mimic 的资产 | 23 |
| 坐标约定 | `{"front_axis=-x": 2, "front_axis=-y": 76, "front_axis=none": 2, "handedness=right": 80, "units=m": 80, "up_axis=+z": 80}` |

## 2. 网格

| 分位 | 三角面数/Link |
| :--- | ---: |
| p5 | 204 |
| p25 | 300 |
| p50 | 648 |
| p75 | 2,184 |
| p95 | 26,365 |
| max | 376,980 |
| 缺失 part 网格 | 0 |

## 3. 物理先验

| 材质 | 密度 kg/m³（中位数） | n |
| :--- | ---: | ---: |
| fabric | 740.855 | 61 |
| glass | 1170.44 | 103 |
| leather | 1005.37 | 30 |
| metal | 956.668 | 624 |
| paper | 1009.76 | 8 |
| plastic | 965.677 | 567 |
| rubber | 930.605 | 711 |
| wood | 703.33 | 206 |

| 关节类型 | damping 中位数 | frictionloss 中位数 |
| :--- | ---: | ---: |
| prismatic | 12.8355 | 0.0477554 |
| revolute | 0.0882255 | 0.0120151 |

behavior.mode 分布：`{"center_return": 6, "friction_hold": 104, "glide": 158, "hold": 104, "return": 1100}`

凸分解预算：`{"threshold": 0.03, "max_convex_hull": 20, "max_ch_vertex": 64, "threshold_fallback": 0.01, "volume_ratio_min": 0.85, "volume_ratio_max": 1.1}`

## 4. static.py 静态分析（未执行）

顶层常量数量分位：`{"p5": 13.0, "p25": 20.75, "p50": 26.5, "p75": 34.0, "p95": 46.2}`

最常见的构造调用：

| 调用 | 次数 |
| :--- | ---: |
| `new` | 972 |
| `range` | 955 |
| `append` | 663 |
| `create_cylinder_axis` | 504 |
| `create_rounded_box` | 406 |
| `str` | 400 |
| `len` | 355 |
| `sin` | 341 |
| `cos` | 295 |
| `tuple` | 282 |
| `mat` | 235 |
| `build_rich_material` | 217 |
| `white_key` | 184 |
| `modifier_apply` | 146 |
| `plastic` | 145 |
| `abs` | 135 |
| `update` | 134 |
| `remove` | 131 |
| `black_key` | 128 |
| `build_principled_material` | 126 |
| `Vector` | 121 |
| `link` | 114 |
| `from_pydata` | 113 |
| `max` | 112 |
| `reversed` | 99 |

## 5. 对 DSL v0 的建议

1. 原语以 `box`、`cylinder`、`sphere`、`rounded_box` 为主，`extrude` / `revolve` 覆盖弧形与回转体；`loft` / `tube` 作为选做。
2. 每个 Link 的实体允许重叠，不布尔合并（与数据集一致）。
3. mimic 在数据集中真实存在（见上表），T7 必须实现，T8 扫描时要同步驱动从动关节。
4. 密度只能由 URDF 质量 / 碰撞体体积估计，权威级别为 estimated；关节摩擦用 physics.json 的 damping/friction 中位数。
5. q0 非零的资产占相当比例，T7 的 `ref`/q−q0 约定必须严格执行。
