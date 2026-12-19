# Phase 7 P3 · 真实域穿透与重叠治理（F3）

## 1. 治理机制

1. **重复实例去重/分摆**（`src/p2s/scene/penetration_repair.py::deduplicate_instances`）：
   按 `facts.json` 测量中心聚类（阈值 0.05 m），读取物体观测掩码+深度反投影点云
   证据（`evidence/mask` + `evidence/depth` + `cameras.json`），在跨视图证据
   上寻找空间峰（cell = 0.08 m）：多峰且非同一物体 → **分摆**到峰位；同一实例
   （AABB IoU ≥ 0.5）→ **合并**（保留最高证据支撑实例，其余 `object.xml.merged`）；
   否则标 **unmeasured**（`object.xml.unmeasured` + issue ledger）。无掩码证据的
   盒体运行中同尺寸重合盒按同一实例合并。
2. **场景级穿透修复**（`repair_penetrations`）：对 `scene_scan` 检出的每个穿透
   checked 对，计算世界 AABB 最小分离轴；按信任区间
   `|Δ| ≤ min(max(0.25·|v|, 0.025), 0.5·half_size)`（`v` 为待调分量中心坐标或
   半尺寸，world 系按轴独立，米）平移物体，或对纯盒体程序沿分离轴收缩半尺寸。
   支撑/贴墙/贴台面约束优先（贴地物体不做破坏支撑的 z 向移动）；区间内无法解决
   的物体对降级 untrusted 并入 issue ledger（不做区间外漂移）。
3. 修复判定一律走 `scene_scan` + 唯一 C5 谓词（`p2s/metrics/c5.py`）；配置
   `configs/penetration_repair.yaml`。
4. 接入：`tools/phase5/run_real_photos.py` 在协调器完成后、评分前调用
   `repair_scene`（P5 管线消费）；`repair_hybrid_placements.py` 复用唯一 C5 谓词。

## 2. 故障注入验证（F3 硬门禁）

`tools/phase7/penetration_fault_inject.py`：确定性合成场景，18 个故障例
（重复/重叠 6、穿透 6、尺度失真 6，均覆盖 6–8 cm 小件）+ 15 个非穿透负样本。

| 指标 | 结果 | 门禁 | 判定 |
| :--- | ---: | ---: | :---: |
| 故障例数 | 18 | ≥15 | 通过 |
| 负样本数 | 15 | ≥15 | 通过 |
| 检出率 | 18/18 = 100% | ≥95% | 通过 |
| 修复后无穿透率 | 18/18 = 100% | ≥90% | 通过 |
| 负样本误修数 | 0 | =0（硬） | 通过 |

证据：`/mnt/E/pixel2sim/runs_p7/p3/fault_injection/summary.json`（逐例 before/after
P-Pen、穿透对数、动作与 issue 记录）。

## 3. Phase 6 v2 确定性回放前后对照（无模型调用）

`tools/phase7/penetration_replay.py` 将封存的 YCB v2 运行复制到
`runs_p7/p3/ycb_v2_replay` 后应用 `repair_scene`（零 Agent 模型调用），同一
`scene_scan` + 统一 C5 谓词输出前后数字：

| scene | 前 P-Pen% | 后 P-Pen% | 前最大穿透 m | 后最大穿透 m | 修复调整数 | 区间内不可解（untrusted 物体） |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 000050 | 10.714 | 10.714 | -0.0723 | -0.0723 | 0 | 3 |
| 000055 | 52.381 | 52.381 | -0.1327 | -0.1327 | 0 | 6 |
| 000049 | 100.000 | 100.000 | -0.0611 | -0.0611 | 0 | 5 |
| 000057 | 19.444 | **13.889** | -0.0333 | -0.0333 | **2** | 5 |
| 000051 | 6.667 | 6.667 | -0.0072 | -0.0072 | 0 | 2 |

- **pose-z 缺陷根因补充（Phase 7 修复发现）**：`src/p2s/optimizer/params.py`
  `pose_from_unit` 原先把位姿 z 固定为 0，真实照片 adapted 世界系为第一帧相机系
  （物体在桌面上的位置 z≈0.8–1.0 m 为相机前向深度），故所有真实域交付物体被放
  在相机原点平面附近、互相重叠（000049 五物体中心均挤在原点附近即此因，非仅测量
  尺度失真）。修复为外部放置偏移（`initial_pose.xyz[2]` 进入优化场景与输出位姿，
  5D 搜索空间与 D1 基线不变），修复后三批 v4 复评结果见
  `docs/phase7/real_photos_v3.md` v4 对照；本页 v2 回放数字保留为
  「pose-z 缺陷代际」证据，不覆盖。
- 000057 在信任区间内完成 2 次平移调整，穿透对 7→5（P-Pen 19.44→13.89%）。
- 其余场景的穿透主要来自**位置/尺度测量误差超出信任区间**（如 000049 物体中心
  均挤在原点附近、跨距需 >2.5 cm 而允许量仅约 2.5 cm；最大穿透 6–13 cm 属尺度
  失真），按规则不得做区间外移动，全部对象对降级 untrusted 并写入 issue ledger
  （000050 4 条、000055 13 条、000049 12 条、000051 2 条）。该回放如实说明：
  治理机制在区间内有效（注入 100%/100%），Phase 6 v2 的残余穿透需依赖 P2 尺度
  锚点与 P5 复评测量改进，而非区间外强行摆位。
- 统一谓词判定：5 场景修复后 C5 仍均为 false（P-Pen 未达），不掩盖。

证据：`/mnt/E/pixel2sim/runs_p7/p3/ycb_v2_replay/replay_report.json`。
