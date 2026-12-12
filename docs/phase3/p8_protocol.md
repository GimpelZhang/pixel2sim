# Phase 3 P8 运行协议与复现命令

## 输入

- 测试物体：`/mnt/E/pixel2sim/testset_p3/`（20 个，`rgb/` + `cameras.json`；
  真值在 `_gt/`）。
- 开发物体：`/mnt/E/pixel2sim/dev_objects_p3/`（5 个，渲染 + perceived 证据）。
- 场景：`/mnt/E/pixel2sim/scenes_p3/`（5 组 RoboCasa365，16 视角；真值 `_gt/`；
  `plan.json` 为确定性 10 实体计划）。
- 检索索引：`/mnt/E/pixel2sim/retrieval/`。

## 运行顺序与命令

```bash
# C3 开发物体
P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_run_object_eval.py \
    --set /mnt/E/pixel2sim/dev_objects_p3 --mode perceived --run-id p8_c3_dev

# C4 + C8 + C5（含测试集感知证据预计算）
P2S_RUN_NETWORK=host tools/run.sh bash tools/phase3_run_p8_all.sh
```

- `phase3_perceive_testset.py`：对 20 个测试物体跑 SAM3 + MoGe，把预测证据写入
  输入目录的 `evidence/`（真值仍在 `_gt/`）。
- `phase3_run_object_eval.py --mode perceived|gt`：真实 Object Author；每个物体
  24 调用 / 30 min 预算；干净目录复跑 `build` + `export` + `validate` 评分。
- `phase3_run_scene_eval.py`：真实 Scene Coordinator + Object Authors；读取
  `scenes_p3/<scene>/plan.json`（10 实体）；导出后跑 `scene_scan`、稳态、关节扫描，
  再跑 `tools/phase3_interaction_test.py`。
- 汇总：`tools/phase3_aggregate_results.py` → `runs_p3/p8_results.json`。

## 预算与超时

- 物体：24 调用、30 min；收尾预留 4 调用 / 5 min。
- 协调器：64 调用、3 h；收尾预留 8 调用。
- 场景子任务各自 24 调用 / 30 min；场景总调用 = 协调器 + Σ 子任务。
- 所有调用写 `traces/tool_receipts.jsonl`（`role` 区分协调器/物体）。

## 评分口径

- C4/C3：`build` + `export` 无错误；C3 另记 `validate` 物理门禁通过数。
- Framed IoU：`fit.json` 的 `framed_iou`；缺失时补跑 30 s 拟合。
- C5：P-Pen（`scene_scan`）、`scene.xml` 加载、交互测试（关节全行程 + 自由小件
  5 N 推力）、导出报告 `passed`（P-Pen <3%、无阻塞稳态失败、关节扫描通过）。
- 每个 run 的 `summary.json` 是机读结果；验收报告见
  `docs/phase3/acceptance_report.md`。
