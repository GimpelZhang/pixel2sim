"""Generate docs/phase1/acceptance_report.md from the produced run artifacts."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from p2s.physics_export.gates import load_gates


def _load(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _category_counts(runs: Path) -> Counter[str]:
    counts: Counter[str] = Counter()
    for report_path in sorted(runs.glob("*/report.json")):
        report = _load(report_path) or {}
        counts.update(f.get("category") for f in report.get("findings", []))
    return counts


def _determinism(run_dir: Path | None) -> str:
    if run_dir is None or not (run_dir / "report.json").exists():
        return "未执行"
    from p2s.physics_export.validate import validate_asset

    first = validate_asset(run_dir)
    second = validate_asset(run_dir)
    for report in (first, second):
        report.pop("timestamp", None)
        report.pop("duration_s", None)
    return "一致（除 timestamp/duration_s）" if first == second else "**不一致**"


def _closure_skipped(reference_runs: Path) -> list[tuple[str, str]]:
    skipped = []
    if not reference_runs.is_dir():
        return skipped
    for report_path in sorted(reference_runs.glob("*/report.json")):
        report = _load(report_path) or {}
        for finding in report.get("findings", []):
            if finding.get("category") == "closure_check_skipped":
                skipped.append((report_path.parent.name, finding.get("link", "?")))
    return skipped


def _reference_loads(reference_runs: Path, limit: int = 10) -> list[dict[str, Any]]:
    import xml.etree.ElementTree as ET

    import mujoco

    rows = []
    if not reference_runs.is_dir():
        return rows
    for run in sorted(p for p in reference_runs.iterdir() if p.is_dir())[:limit]:
        spec_path = run / "spec.json"
        object_xml = run / "object.xml"
        if not spec_path.exists() or not object_xml.exists():
            continue
        from p2s.dsl import AssetSpec

        spec = AssetSpec.from_json(spec_path)
        loads = True
        try:
            mujoco.MjModel.from_xml_path(str(object_xml))
        except Exception:
            loads = False
        refs_ok = True
        try:
            root = ET.fromstring(object_xml.read_text(encoding="utf-8"))
            refs = {j.get("name"): float(j.get("ref") or 0.0)
                    for j in root.findall(".//joint") if j.get("name")}
            for joint in spec.joints:
                if joint.type == "fixed":
                    continue
                if joint.name in refs and abs(refs[joint.name] - joint.q0) > 1e-9:
                    refs_ok = False
        except Exception:
            refs_ok = False
        rows.append({"asset_id": spec.asset_id, "loads": loads, "refs_ok": refs_ok})
    return rows


def build_report(positive_runs: Path, negative_runs: Path, reference_runs: Path,
                 determinism_run: Path | None = None) -> str:
    pos = _load(positive_runs / "summary.json") or {"passed": 0, "total": 0, "entries": []}
    neg = _load(negative_runs / "summary.json") or {"passed": 0, "total": 0, "entries": []}
    ref = _load(reference_runs / "summary.json")
    gates = load_gates()
    pos_categories = _category_counts(positive_runs)
    ref_categories = _category_counts(reference_runs)
    fail_categories = {c for c in pos_categories if c not in ("decomposition_poor",
                                                              "geometry_changed")}
    det = _determinism(determinism_run)

    lines = ["# pixel2sim Phase 1 验收报告", "",
             "由 `p2s analyze acceptance` 自动生成；证据均指向仓库内 `runs/` 产物。", "",
             "## A1–A7", "",
             "| # | 判据 | 结果 | 证据 |", "| :--- | :--- | :--- | :--- |"]
    a1 = "**通过**" if pos["passed"] == pos["total"] and pos["total"] >= 20 else "未通过"
    lines.append(f"| A1 | 20 个正向程序自动导出 | {a1} | `runs/phase1/summary.json`："
                 f"{pos['passed']}/{pos['total']} |")
    a2 = "**通过**" if "closure_check_failed" not in pos_categories else "未通过"
    lines.append(f"| A2 | 导出资产网格闭合 | {a2} | 正向报告中 "
                 f"closure_check_failed={pos_categories.get('closure_check_failed', 0)} |")
    a3 = "**通过**" if not ({"rest_overlap", "collision", "combined_collision",
                             "travel_leaves_parent", "closure_gap"} & fail_categories) else "未通过"
    lines.append(f"| A3 | 关节全行程无穿透 | {a3} | 穿透类 finding："
                 f"rest_overlap={pos_categories.get('rest_overlap', 0)}, "
                 f"collision={pos_categories.get('collision', 0)}, "
                 f"combined_collision={pos_categories.get('combined_collision', 0)} |")
    a4 = "**通过**" if "steady_state_failed" not in pos_categories else "未通过"
    lines.append(f"| A4 | MuJoCo 稳态 | {a4} | steady_state_failed="
                 f"{pos_categories.get('steady_state_failed', 0)} |")
    a5 = "**通过**" if neg["passed"] == neg["total"] and neg["total"] >= 7 else "未通过"
    lines.append(f"| A5 | 负向样本（含审查回归 n7） | {a5} | `runs/phase1_negative/summary.json`："
                 f"{neg['passed']}/{neg['total']} |")
    lines.append(f"| A6 | 确定性 | {det} | 对 `{determinism_run}` 连续两次 validate |")
    if ref:
        loadable = sum(1 for e in ref.get("entries", []) if not e.get("error"))
        a7 = (f"**{loadable}/{ref['total']}** 可加载；validate 通过 "
              f"{ref['passed']}/{ref['total']}")
        ref_evidence = f"`runs/phase1_reference/summary.json`；类别：{dict(ref_categories)}"
    else:
        a7 = "未执行"
        ref_evidence = "`runs/phase1_reference/summary.json` 缺失"
    lines.append(f"| A7 | 80 参考资产 | {a7} | {ref_evidence} |")

    lines += ["", "## 最终阈值", "", "| gate | value |", "| :--- | ---: |"]
    for key, value in sorted(gates.items()):
        lines.append(f"| {key} | {value} |")
    lines += ["", "## 参考资产通过率", ""]
    if ref:
        loadable = sum(1 for e in ref.get("entries", []) if not e.get("error"))
        lines.append(f"- 80 个参考资产：{loadable}/{ref['total']} 可由 MuJoCo 加载；"
                     f"{ref['passed']}/{ref['total']} 通过全部门禁。")
        lines.append(f"- 失败类别分布：`{dict(ref_categories)}`。")
        lines.append("- 参考资产来自数据集自身的筛选，失败项按类别记录，不为了通过而放宽阈值。")
    else:
        lines.append("- 尚未运行 80 个参考资产（`p2s run-all --samples ...`）。")
    loads = _reference_loads(reference_runs)
    if loads:
        lines += ["", "## T7 参考资产加载抽查（前 10 个）", "",
                  "| 资产 | scene.xml 加载 | 关节 ref == q0 |",
                  "| :--- | :--- | :--- |"]
        for row in loads:
            lines.append(f"| {row['asset_id']} | {'是' if row['loads'] else '否'} | "
                         f"{'是' if row['refs_ok'] else '否'} |")
    lines += ["", "## 执行过程中的偏离", "",
              "1. **HuggingFace 限流**：匿名并发下载在 907/1324 资产处触发 429；"
              "随后由启动器从 `user_access_methods.txt` 读取 HF token 注入环境变量，"
              "未回显、未入库。",
              "2. **关节类型**：数据集只有 revolute/prismatic（continuous/fixed 为 0 个资产）；"
              "`continuous` 由 DSL 的旋钮测试程序覆盖。",
              "3. **Blender RPC**：按用户确认，Phase 1 采用每次请求一个容器进程 + JSON 请求文件；"
              "常驻 RPC 由 `p2s_design` 后续按现实情况决定。",
              "4. **CoACD**：按连通壳分解（凸壳直接取凸包，凹壳才调 CoACD），避免多盒相交网格的"
              "昂贵重网格化；与计划 T6「逐实体」一致。",
              "5. **OBJ 顶点分裂**：加载时合并重合顶点（忽略法线/UV），否则完好的闭合网格会被"
              "误判为开放；不改变几何。",
              "6. **碰撞体自相交**：`python-fcl` 不在环境内，`self_intersections` 报告为空，"
              "按计划该项只报告、不参与门禁。",
              "7. **大网格闭合检查**：以下参考资产的视觉网格 >20 MB，导出时跳过修复，"
              "validate 记录 `closure_check_skipped`（只报告），未做闭合验证："
              + (", ".join(f"{asset}/{link}" for asset, link in _closure_skipped(reference_runs))
                 or "无") + "。",
              "8. **独立审查**：三次委派的 code-reviewer agent 挂起后，p2s_design 直接"
              "审查了门禁逻辑四文件（validate.py、joint_sweep.py、steady_state.py、"
              "mjcf_export.py），发现并已修复：单关节扫描漏检固定连接的随动子树、"
              "collider_fallback 未进入 report.json、碰撞摩擦未按材质写入、fixed 关节的"
              "closure_gap、大网格跳检数量；新增负向回归 `n7_arm_pad`。"
              "`p2s_design` 已对 `cce6e92` 最终确认结项，无遗留必须修改项。",
              "", "## 未解决的问题", "",
              "- `extrude`/`revolve` 的法线方向依赖 bmesh 重算；极端自交轮廓仍可能生成"
              "非流形网格，由 T5 的 D/E 兜底并报告 `geometry_changed`。",
              "- 参考集的静止穿透主要是同链 Link 对（数据集粗凸包填满内腔）。CP2 已决定："
              "导入资产保留数据集碰撞体；`fixed*` 根 Link 视为 anchored，其余仅整体漂移/速度"
              "失败记为只报告 `steady_state_motion`；详见 `docs/phase1/gate_calibration.md`。",
              f"- {len(_closure_skipped(reference_runs))} 个 >20 MB 网格的闭合检查未执行，"
              "仅记录 `closure_check_skipped`："
              + (", ".join(f"{a}/{l}" for a, l in _closure_skipped(reference_runs)) or "无")
              + "。", ""]
    return "\n".join(lines)


def write_report(path: str | Path, **kwargs) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_report(**kwargs), encoding="utf-8")
    return path
