# Phase 8 P0：论文口径溯源结论（F1①）

- 溯源对象：kick_off 引述的「NeoWorld-3 框架 + BlenderMCP 臂 DINOv3 **0.7644** / P-Pen **45.41%**；
  加 NeoSDK 后 P-Pen **0.67%**」。
- 论文：NeoWorld-3: From Pixels to Code-Defined Physical Worlds，`arXiv:2610.27690`。
- 取证工具：`tools/phase8/arxiv_provenance.py`；机读证据
  `/mnt/E/pixel2sim/runs_p8/p0/arxiv_provenance.json`；PDF/文本缓存
  `/mnt/E/pixel2sim/cache/arxiv_2610.27690/`。
- 下载日期：2026-12-22（CP0② 已许可网络下载）。
- 本地既有 PDF：`~/Documents/NeoWorld-3.pdf`（45,846,952 bytes，SHA-256
  `26629304cb23e0c0c059147e47ed33a3409ae70a4805c9cd4a3a21ae2c041527`）与 **v2 逐字节一致**。

## 1. arXiv 版本清单

| 版本 | 提交时间（UTC） | arXiv 标称大小 | 下载 PDF 大小 | PDF SHA-256 | 本地匹配 |
| :--- | :--- | ---: | ---: | :--- | :--- |
| v1 | 2026-10-20 06:05:06 | 11,936 KB | 12,625,862 B | `22eb490c9c3ecf36df17b53e9bba3f78a235de01c6922f4520864f5070416a9a` | 否 |
| v2 | 2026-11-26 10:59:15 | 44,148 KB | 45,846,952 B | `26629304cb23e0c0c059147e47ed33a3409ae70a4805c9cd4a3a21ae2c041527` | **是** |

## 2. 逐版本检索结果

检索词：`0.7644`、`45.41`、`0.67%`（及 `76.44`、`45.41%`、`0.67 %`）。

| 版本 | 命中 | 结论 |
| :--- | :--- | :--- |
| v1 | `0.7644` 2 处（L404 表行、L426 正文）；`45.41` 2 处（L404 表行、L428 正文）；`0.67%` 2 处（L356 正文、L428 正文）；`45.41%` 1 处（L428） | **三数全部找到** |
| v2 | **0 处**（全文 43 页/3,773 行无任何引述数字） | 证伪（限已检索版本）：v2 不报告这组数字 |

v1 原文（Table 5，`NeoWorld-3` agent/tooling 消融）：

```
Configuration                      DINOv3 ↑  Complete ↑  Layout ↑  Function ↑  P-Pen (%) ↓  OCD (cm) ↓
Direct GPT                           0.6817     3.4583     3.5000     3.4583      45.68      107.8875
Codex                                0.7513     4.2333     4.1333     4.2667      11.61       47.6677
NeoWorld-3 w/ BlenderMCP             0.7644     4.4667     4.2333     4.6333      45.41       47.4549
NeoWorld-3 (full)                    0.8142     4.3667     4.9333     4.8667       0.67       25.9445
```

正文 L417–428：“Replacing BlenderMCP with NEO SDK and NEO MCP further improves DINOv3
from 0.7644 to 0.8142 and substantially reduces P-Pen from 45.41% to 0.67%.”

## 3. 定义 / 分母 / 场景集（v1 钉死范围）

| 项 | v1 原文事实 | 明确程度 |
| :--- | :--- | :--- |
| **P-Pen** | “the proportion of reconstructed articulated objects whose constituent parts intersect”（§4.1 Scene metrics）；Table 4/5 表题称 “part-level penetration rate (P-Pen)”；VIGA 不适用（“does not support articulation”） | **分母语义=重建出的铰接物体中「组成部分相交」的比例**；v1 未给 link 对求交算法、`d=2V/(AD)` 阈值、状态集或逐对/逐物体分母公式 |
| **DINOv3** | “Visual correspondence is measured by DINOv3 similarity between reference observations and matched-view renderings”（§4.1） | 按参考观测与匹配视图渲染的 DINOv3 相似度；v1 未写 16 固定 view-ID 对（v2 E.3.3 才写明） |
| **OCD** | “distances between reconstructed and ground-truth object centers”（§4.1），单位 cm | 明确为重建/真值物体中心距离；匹配细节未在 v1 展开 |
| **场景集** | §4.1：“scene reconstruction, we use 10 target scenes from RoboCasa365” | v1 写 **10 target scenes**（未列 ID/未说明 scene 01 开发用）；v2 E.1 明确 9 个 held-out 场景 02–10（scene 01 开发用） |
| **输入协议** | v1 Appendix A.6：“The RoboCasa inputs carry RGB and known cameras but no sensor depth”；“16 RGB views with known cameras and no sensor depth” | **v1 使用已知相机**；v2 A.2.1 才改为 VGGT-Ω 从 RGB 估相机（“No ground-truth camera, depth, or layout enters a run”） |
| **MLLM 评分** | v1 Table 4/5 Complete/Layout/Function 为 1–7 分制风格数值；v1 未给提示词/分辨率/视图配对细节 | v2 E.3.3 给全文提示词、640 px、32 图、16 固定对、GPT-6 Astra |

## 4. 结论（F1①）

1. **溯源成功**：引述三数（0.7644 / 45.41% / 0.67%）**确证出自 arXiv:2610.27690 v1 Table 5**
   （2026-10-20 版本），非 v2（2026-11-26，本地 PDF）。
   **归因（CP1 用户确认口径）**：v1 Table 5 表注明确 “replaces NeoMCP and NeoSDK with BlenderMCP”
   （NeoWorld-3 w/ BlenderMCP 行），因此 **45.41% → 0.67% 的消融是整套替换 NeoMCP+NeoSDK
   为 BlenderMCP 的对比**（不是单独某一个工具）；DINOv3 0.7644 → 0.8142 同属该行对比。
   本文档与后续对照表按此归因措辞。
2. **口径钉死**（v1 原文可核对部分）：P-Pen = 重建铰接物体中组成部分相交的物体比例；
   DINOv3 = 参考观测 vs 匹配视图渲染的 DINOv3 相似度；OCD = 重建/真值物体中心距离；
   场景集 = RoboCasa365 10 个 target scenes；输入 = 16 RGB 视图 + **已知相机** + 无传感器深度。
   **v1 未定义的部分**（求交算法/阈值、精确分母、视图配对）按「v1 原文未载」永久披露，不补猜。
3. **与 v2/本项目协议不同设定**：
   - v1 用已知相机 → v2 A.2.1 用 VGGT-Ω 估相机、RGB-only；
   - v1 的 P-Pen 是旧物体级比例口径 → v2 E.6 改为 manifold3d 实体求交 `d=2V/(AD)>0.005`、
     129 采样 sweeps 等；
   - v1 场景集写 10 target scenes → v2 明确 9 held-out（02–10）。
   因此三数**不构成 v2 同设定数字**，跨论文对照表须以 v2 **Table 4 + E.5 消融块**同设定行
   （Obj@25% / Pair@10cm / OCD / DINOv3 / MLLM / Closed；Table 5 为真机机器人对比，属范围外，
   不作同设定对照）为主列；kick_off 引述三数在对照表中永久脚注
   「出处=v1 Table 5，旧协议（已知相机）/旧定义，非 v2 同设定」。
   **v1 口径 P-Pen 附加对照（CP1 新增决定）**：四臂上另算 v1 口径 P-Pen
   =「reconstructed articulated objects whose constituent parts intersect」的对象级部件自交
   占比（v1 未给阈值；实现用 manifold3d 任一正体积求交 `V>1e-12 m³` 并披露），仅以
   w/o both→full 的 **delta 方向/幅度**对照 v1 Table 5 的 45.41→0.67 故事；因相机协议
   （v1 known cameras vs v2 VGGT-Ω）不同源，**绝对值不并排**。
4. **替代同设定口径**：v2 E.3.3 / E.6 / E.7（Obj@25%、Pair@10cm、OCD、Scene DINOv3 16 固定对、
   MLLM 三分、Closed 面积加权、E.6 穿透）由 P1 逐字实现并在 `docs/phase8/metrics_vs_paper.md`
   逐条对照；运行协议按 CP0④ 严格对齐 v2 A.2.1。
5. **F1① 判据**：已「找到 → 钉死定义/分母/场景集（到 v1 原文所载精度）」，硬门禁通过；
   对 v2 检索证伪（限已检索版本 v1/v2）。
