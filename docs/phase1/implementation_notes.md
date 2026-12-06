# Phase 1 实现记录与工程约束

本文件记录执行计划过程中遇到的、计划未覆盖但影响实现的工程事实，供验收报告引用。

## 1. Blender / 网格

- Blender 4.2.9 的 OBJ 导出会按面复制顶点（法线/UV 分离），直接做拓扑检查会把一个完好的
  立方体看成 12 个孤立三角形。宿主侧加载 OBJ 后必须先 `merge_vertices()`（精确合并）再检查
  闭合；几何不动，只恢复边的共享关系。`mesh_integrity.load_mesh` 统一处理。
- 一个 Link 的多个实体在 Blender 内 join（不做布尔），导出的 OBJ 是多个壳。闭合检查按壳；
  两个实体在同一个顶点/边相触会产生非流形顶点（E.7 不允许），fixture 里用 1 mm 间隙避免。
- CoACD 对「多个盒子相交」的整块网格会做昂贵的重网格化（100k+ 三角形、每轮 16 s）。
  改为**按连通壳分解**：凸壳直接取凸包，凹壳才调 CoACD；这与计划 T6「其余实体逐个
  调用 CoACD」一致，也让柜体（5 块板）这类常见组合从分钟级降到毫秒级。
- `coacd` 进程池必须用 `multiprocessing` 的 **spawn** 上下文：父进程一旦创建过 OpenMP
  线程池，fork 出来的 worker 会死锁。worker 内把 `OMP_NUM_THREADS=1`。
- trimesh 的 `split(repair=True)` 默认会补洞，破坏「先检查再修复」的顺序；必须显式
  `split(only_watertight=False, repair=False)`。
- trimesh 的纹理/材质深拷贝需要 Pillow；已加入依赖（否则多实体网格的 `split` 在
  `deepcopy` 处报 `No module named PIL`）。

## 2. MuJoCo

- `mj_geomDistance` 的负值语义、忽略过滤、需先 `mj_forward` 三点见 `spikes.md`。
- 父子 body 的接触过滤只在**父 body 可动**时生效（默认导出的根带 freejoint，因此所有
  父子对都被过滤；`--anchored` 的根—子对才参与接触）。T8 因此对全部跨 Link 几何对
  直查，并用 `geom_rbound` + `geom_xpos` 做球包围剪枝。
- 关节 qpos 语义：MJCF 的 `qpos` 是绝对关节位置，`ref` 只影响参考构型/弹簧；URDF 的零位
  对应 `q − q0`。两者在 FK 比对里都显式设置，比对前用根 Link 的位姿做相对化，消除
  1 mm 根悬浮/自由关节初值的影响。
- MuJoCo 的 `mjtJoint` 是枚举而非 int；`np.int32 in (枚举, 枚举)` 会得到 False。
  比较时统一 `int(...)`。

## 3. 环境与命令

- `mamba run -n p2s p2s ... --n 80` 会被 mamba 的 argparse 当成自己的 `--name` 缩写而报
  ambiguous；脚本/看守器一律调用 `/home/junchuan/miniconda3/envs/p2s/bin/p2s`。
- HuggingFace 匿名并发下载在 ~900/1324 资产处触发 429；之后由启动器从凭证文件读 token
  注入 `HF_TOKEN`（只看得到命令字符串，看不到值；不落盘、不入库）。
- 数据集只有 revolute / prismatic（continuous / fixed 为 0 个资产）；`fixed` 由 weld 后的
  Link 表达，`continuous` 由 DSL 测试程序覆盖，检查器本身支持四种类型。
- 依赖额外增加：`networkx`（trimesh 的 `fix_winding`/`split`）、`pillow`（trimesh 材质）。
  `requirements/phase1.lock.txt` 已更新。

## 4. 数据规模

- 80 个样本共 14,738 个文件（parts/collisions/renders/object.glb 等），约 9.7 GB；
  `p2s data verify` → 80/80。
- 轻量元数据（1324 资产）约 748 MB；`articulation.json` 约 1.2 MB/个。
