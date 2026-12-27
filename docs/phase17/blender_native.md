# Phase 17 P3b · Blender 原生物化 + 几何丰富度（F3，辅）

- 任务：F3 `p3b_blender_native`；预注册：parity bbox ≤5 mm / silhouette IoU ≥0.97
  （通过率 ≥60%，分母=本阶段重新物化对象数）；覆盖 +10~25pp、DINO +0.05~0.10、
  Obj +0~+0.03；逐对象 ≤15 receipts、目标 12–25 对象、共 100–250。
- 实现：
  - `src/p2s/dsl/blender_native_impl.py` + `src/p2s/blender_worker/native_entry.py`：
    在 Blender 内由 `AssetSpec` 直接构建几何（bmesh cube/cone/uvsphere/bevel +
    tube/extrude 原生 Python 网格；不读取宿主 twin npz）；导出 visual OBJ。
  - `src/p2s/physics_export/blender_native.py`（默认关 `P2S_BLENDER_NATIVE`）：
    - `materialize_native_object`：清 stale visual 文件 → 原生构建 → `export_asset`
      → parity（bbox ≤5 mm 且 `_silhouette_iou` ≥0.97，P16 canonical 视图方法）
      → 防灌水断言；失败则回滚 visual/object.xml（臂构建器再回滚 program/facts/fit
      并重建标准物化）。
    - 防灌水：`geometry_richness_no_hidden_shell`（AABB 严格包含 + 面积比 <0.5，
      与参考同文件比较不允许新增）、mesh integrity（每壳水密/绕向/零面积/重复面，
      不允许相对参考退化）、表面积增幅 ≤2.0×、观测轮廓一致率 `native ≥ ref − 0.02`
      （参考统计在 Author 修改前采集）；任一失败 → 回滚该对象并总体
      `anti_inflation_passed=false`。
    - GT-free 选择 `select_richness_objects`：仅用运行期证据掩码覆盖
      （非空视图数/像素数）与当前 solid 数确定性排序（score=log1p(pixels)/(1+solids)），
      每场景 ≤2、目标 15 对象；GT 缺失清单不入选择器（scan 验证）。
  - `tools/phase17/blender_native_arm.py`：独立物化拷贝（无 symlink）、ObjectAuthor
    （mimo-v2.6-pro，`P2S_RUN_NETWORK=host`，逐对象预算 ≤15）→ 原生+parity+防灌水
    → integrate + 外观层重注入（`reapply_appearance`）；构建前后源 digest 不变断言。
- 臂构建（watchdog `p17-p3b-arm-build` rc=0，1662.6 s，`runs_p17/p3b/arms/p3b_blender_native`）：
  - 选择 15 对象（9 场景，持续性 GT-free 排序；selection scan verified）；
  - **receipts = 124**（15 对象；逐对象 6–13，max=13 ≤15；总 124 ∈ 100–250）；
  - **parity 通过 10/15 = 66.67% ≥60%**；失败 5：layout03 microwave（bbox 0.172 m）、
    layout05 dishwasher（native 构建错误，未出 parity）、layout06 p3_dishwasher（bbox
    0.260 m）、layout07 p3_oven_microwave_stack（bbox 0.672 m/IoU 0.891）、layout10
    island_counter（bbox 0.860 m）；
  - **anti-inflation 仅 3/15 通过**（island_dishwasher@layout02、dishwasher@layout03、
    p3_range_hood@layout07）；其余 12 因隐藏壳新增/表面积比>2/观测一致率下降被回滚；
    臂内最终仅 3 对象保留富化，其余恢复基臂几何；
  - 无 symlink/源未变/gt_free scan 9/9 通过；外观层 9/9 重注入。
- 两态结果（off=`runs_p17/p0/off_arm_repaired`；on=上述臂；
  `arm_eval_p3b_blender_native.json`）：

| 指标 | off（P16 冻结） | on | Δ |
| :--- | ---: | ---: | ---: |
| 全量 Obj@25% | 0.344444 | 0.344444 | 0.0 |
| 同集 Obj@25% | 0.526316 | 0.526316 | 0.0 |
| 全量 Pair@10cm | 0.057591 | 0.057591 | 0.0 |
| OCD full (cm) | 79.292509 | 79.885761 | **+0.593252** |
| 测量残差份额 | 0.819270 | 0.821544 | +0.002274 |
| 固定分母覆盖 | 47.912415% | 47.223318% | **−0.689098 pp** |
| 邻接中位 (m) | 1.289822 | 1.289822 | ~0 |
| Scene DINOv3 | 0.6613692 | 0.6609941 | **−0.000375** |

- 护栏：失败 [覆盖, OCD, DINO] → **回退「已实现未采纳」**；`anti_inflation_passed =
  false`（12/15 回滚）→ F3 机制层未达如实。预注册未达：覆盖 −0.69pp（预期
  +10~25pp）、DINO −0.0004（预期 +0.05~0.10）、Obj 0.0（区间内 0~+0.03 下沿）。
- 门禁输入：`runs_p17/p3b/blender_native_summary.json`（含 selection、parity_pass_rate
  0.6667、anti_inflation_passed false、total_receipts 124、max_receipts_per_object 13）。
