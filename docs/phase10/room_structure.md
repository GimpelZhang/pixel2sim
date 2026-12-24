# Phase 10 P2 · 结构几何/房间重建（F2）

- 运行根：`/mnt/E/pixel2sim/runs_p10/p2/`（由 Phase 9 清洁外观终值 `runs_p9/p4`
  复制 + 参数化房间结构注入，零模型调用）；工具：
  `tools/phase10/run_room_structure.py`、`tools/phase10/room_structure_eval.py`；
  模块：`src/p2s/scene/room_structure.py`。
- 汇总：`runs_p10/p2/room_structure_summary.json`、
  `runs_p10/p2/room_structure_run_summary.json`。

## 1. 参数化结构几何（GT-free，清洁纪律）

1. **多视图运行期深度平面拟合**（`fit_planes_with_inliers`）：16 视角 runtime depth
   经估计相机反投影，RANSAC + SVD 精化；orbit 相机中心平面给出 up 轴。
2. **结构语义分类**：
   - **地板**：最低水平结构平面（相机下距 0.5–3.2 m、support_views≥2、内点≥400）；
   - **墙面**：垂直平面（|n·up|≤0.25、法向指向室内、support_views≥2、内点≥500），
     去重后最多 4 面主墙；
   - **台面**：地板上方 0.55–1.15 m 的水平平面（内点≥1200、support_views≥2，
     高度去重后最多 3 块）。
3. **参数化实体**：每个平面由内点 1–99 百分位范围拉伸为薄盒（地板/台面厚 0.04 m，
   墙厚 0.04 m，右手正交框），写入 `scene.xml` 为 `room__floor / room__wall_i /
   room__counter_i`：视觉 box（group=2、contype=0/conaffinity=0、平坦参数化 rgba）
   + 碰撞 box（group=3、contype=1/conaffinity=1、margin=0，地板/台面/墙接触语义）。
   **零回贴**：无 backdrop 面片、无观测纹理（`observation_textures=[]`）；结构件为
   box 类型，不进入 P-Pen mesh link 对。
4. **对象 RSI 语义部件**：Phase 9 对象程序已使用 RSI helpers（`src/p2s/dsl/helpers.py`）；
   Phase 10 未新增对象程序补件（避免无证据改动对象几何；P6 护栏复跑无对象几何变化），
   如实记录为该子项未扩展。

## 2. 结构存在性与清洁审计

| 场景 | floor | walls | counters | 结构面积 m² | 通过 |
| :--- | :---: | ---: | ---: | ---: | :---: |
| layout02 | ✓ | 1 | 3 | 112.32 | ✓ |
| layout03 | ✓ | 0 | 0 | 27.11 | ✗ |
| layout04 | ✓ | 1 | 3 | 70.13 | ✓ |
| layout05 | ✓ | 4 | 1 | 38.78 | ✓ |
| layout06 | ✓ | 2 | 2 | 68.27 | ✓ |
| layout07 | ✓ | 1 | 3 | 74.46 | ✓ |
| layout08 | ✓ | 3 | 2 | 66.70 | ✓ |
| layout09 | ✓ | 2 | 2 | 93.51 | ✓ |
| layout10 | ✓ | 3 | 1 | 54.89 | ✓ |
| **合计** | **9/9** | — | — | — | **8/9** |

- 结构几何场景 **8/9 ≥8（硬过）**（layout03 未检出垂直/台面平面，如实未过）。
- 清洁审计（`tools/phase9/clean_render_audit.py`）：9/9 场景 geometry_clean=true、
  texture_clean=true（**硬过**）。
- 结构面积占比（结构件表面/对象件表面）：**1.336**（全场景均值，披露）。

## 3. 固定分母覆盖率（防灌水口径）

- 定义（冻结于 `configs/gate_p10.yaml`）：
  `fixed_coverage = 100 * [Σ_GTobj min(matched closed delivered area, GT bbox area) +
  min(delivered structure area, GT structure demand)] / [Σ_GTobj GT bbox area +
  GT structure demand]`；GT structure demand = GT 地板顶面 + 墙体内表面（GT
  scene.xml `floor_room*` / `wall_*_room_g*`，排除 backing/_vis 重复）+ 台面投影并集
  （GT fixture boxes，2 cm 栅格）；禁止 delivered 面积加权口径进入门槛。
- 基线（`runs_p9/p4` 清洁外观几何，无结构）：对象覆盖 29.85%（固定分母，对象项）；
  P2 后（含结构）固定分母平均 **46.52%**（对象 29.85% + 结构项贡献）；
  delivered 加权参考 61.34%（仅参考，不进门槛）。
- 逐场景固定分母覆盖率：layout02 90.6、layout03 22.6、layout04 51.8、layout05 33.7、
  layout06 41.9、layout07 31.2、layout08 48.8、layout09 54.6、layout10 43.3%。

## 4. F2 判定（两态，不改门槛）

| 判据 | 阈值 | Phase 10 | 判定 |
| :--- | :--- | ---: | :---: |
| ① 清洁 Scene DINOv3 | 硬 ≥0.6508（=max(0.65,0.5808+0.07)）且相对基线 +≥0.07 | **0.5813**（基线 0.5808，+0.0005） | **未达（硬）** |
| ② 固定分母覆盖率 | 硬 ≥65% | **46.52%** | **未达（硬）** |
| ③ 结构几何场景 | 硬 ≥8/9 | **8/9** | **过（硬）** |
| ③ 清洁双检 + 结构面积占比披露 | 硬 | 9/9 过；ratio=1.336 | **过（硬）** |

**F2 整体（硬）判定：未达**（① DINOv3 0.5813 < 0.6508 且增益 +0.0005 < 0.07；② 固定分母
覆盖率 46.52% < 65%；③ 结构几何 8/9、清洁双检、面积占比披露过）。机制结论：参数化
房间结构（地板/墙/台面盒体）对 Scene DINOv3 仅 +0.0005——结构存在但外观材质仍为平坦
参数化色块（无纹理/无细节部件），视觉相似度几乎无增益；结构几何覆盖了部分 GT 需求
（固定分母覆盖率 29.85%→46.52%，+16.67pp）但对象覆盖仍低且 layout03 无结构。F2 未达
如实。逐场景 DINOv3：layout02 0.5643、03 0.5939、04 0.5831、05 0.5942、06 0.5828、
07 0.5892、08 0.5518、09 0.5679、10 0.6046。单测
`tests/unit/scene/test_phase10_p1_p2.py`。
