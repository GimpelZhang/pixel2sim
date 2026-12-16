"""Command-line entry point for p2s.

Sub-commands are registered here as their modules land (T1: `data`, T2:
`analyze`, T3: `import-neoworld`, T4: `build`, T7: `export`, T9: `validate`,
`run-all`).
"""

from __future__ import annotations

import argparse
import json
import sys
from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path


def _version() -> str:
    try:
        return pkg_version("p2s")
    except PackageNotFoundError:  # running from a source tree without install
        return "0.0.0+uninstalled"


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------

def _dataset_dir(root: str | None) -> Path:
    from p2s.data.hf import dataset_dir
    if root:
        return Path(root)
    return dataset_dir()


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_data_fetch(args: argparse.Namespace) -> int:
    from p2s.data import hf

    if args.what == "manifest":
        path = hf.fetch_manifest(args.root, force=args.force)
        print(f"manifest: {path} ({sum(1 for _ in path.open(encoding='utf-8'))} lines)")
        return 0
    if args.what == "light":
        dest = hf.fetch_light(args.root, workers=args.workers)
        print(f"light files fetched for all assets under {dest}")
        return 0
    if args.what == "samples":
        if not args.samples:
            print("data fetch samples requires --samples PATH", file=sys.stderr)
            return 2
        samples = hf.load_samples(args.samples)
        result = hf.fetch_samples(args.root, samples, workers=args.workers)
        _print(result)
        return 0 if not result["failures"] else 1
    raise AssertionError(args.what)


def cmd_data_select(args: argparse.Namespace) -> int:
    from p2s.data import hf, select as select_mod

    dataset = _dataset_dir(args.root)
    manifest = hf.load_manifest(dataset)
    records = [select_mod.build_record(entry, dataset) for entry in manifest]
    result = select_mod.select(records, n=args.n, seed=args.seed)
    out = Path(args.out) if args.out else dataset / "phase1_samples.jsonl"
    select_mod.write_samples(result["samples"], out)
    print(f"wrote {result['n']} samples to {out}")
    _print({"coverage": result["coverage"], "type_quota": result["type_quota"]})
    return 0


def cmd_data_verify(args: argparse.Namespace) -> int:
    from p2s.data import hf, verify as verify_mod

    dataset = _dataset_dir(args.root)
    samples = hf.load_samples(args.samples or dataset / "phase1_samples.jsonl")
    result = verify_mod.verify(dataset, samples)
    if args.json:
        _print(result)
    else:
        print(f"assets: {result['assets']}, complete: {result['complete']}, "
              f"ok: {result['ok']}")
        for failure in result["failures"]:
            print(f"  FAIL {failure['object_id']}: missing={len(failure['missing'])} "
                  f"empty={len(failure['empty'])} extra={len(failure['extra'])}")
    return 0 if result["ok"] else 1


# --------------------------------------------------------------------------
# import-neoworld
# --------------------------------------------------------------------------

def cmd_import_neoworld(args: argparse.Namespace) -> int:
    from p2s.data.neoworld_import import import_asset

    spec = import_asset(args.asset_dir, args.out)
    print(f"imported {spec.asset_id}: {len(spec.links)} links, "
          f"{len(spec.joints)} joints -> {Path(args.out) / 'spec.json'}")
    return 0


# --------------------------------------------------------------------------
# analyze
# --------------------------------------------------------------------------

def cmd_analyze_corpus(args: argparse.Namespace) -> int:
    from p2s.data import hf
    from p2s.eval_benchmark import corpus

    dataset = _dataset_dir(args.root)
    samples = hf.load_samples(args.samples or dataset / "phase1_samples.jsonl")
    stats = corpus.analyze_corpus(samples, dataset)
    priors = corpus.write_outputs(
        stats,
        Path(args.out),
        md_path=Path(args.md) if args.md else None,
        priors_path=Path(args.priors) if args.priors else None,
    )
    print(f"analyzed {stats['samples']} samples -> {args.out}")
    print(f"joint types: {stats['joint_type_counts']}")
    print(f"behavior modes: {stats['behavior_mode_counts']}")
    if args.priors:
        print(f"physics priors -> {args.priors} "
              f"({len(priors['material_density_kg_m3'])} materials)")
    return 0


# --------------------------------------------------------------------------
# build (Blender)
# --------------------------------------------------------------------------

def cmd_build(args: argparse.Namespace) -> int:
    from p2s.blender_worker.client import BlenderError, build

    try:
        result = build(args.program, args.out, image=args.image,
                       timeout=args.timeout, render_views=args.render)
    except BlenderError as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        if exc.log:
            print(exc.log[-3000:], file=sys.stderr)
        return 2
    print(f"built {result.asset_id}: {len(result.links)} links -> {result.out_dir}")
    for name, stats in sorted(result.links.items()):
        if name.startswith("_"):
            continue
        print(f"  {name}: {stats.get('triangles')} triangles")
    return 0


def cmd_benchmark_select(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark.p2.select import select_objects, write_manifest

    result = select_objects(data_root=args.data_root, n=args.n, seed=args.seed)
    path = write_manifest(result, args.out)
    if args.json:
        _print(result)
    else:
        cov = result["coverage"]
        print(f"selected {cov['selected']} objects -> {path}")
        print(f"  domains={cov['domains']} prismatic={cov['prismatic_objects']} "
              f"revolute={cov['revolute_objects']} no_joint={cov['no_joint_objects']} "
              f"candidates={cov['candidates']}")
        print(f"  criteria: {result['criteria_met']}")
    return 0 if all(result["criteria_met"].values()) else 1


def cmd_benchmark_perturb(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark.p2.perturb import perturb, write_perturbation

    source = Path(args.object_dir)
    program = source / "program.py" if source.is_dir() else source
    result = perturb(program, args.seed)
    out = Path(args.out) if args.out else (
        (source if source.is_dir() else source.parent)
        / f"perturb_seed{args.seed}.json")
    write_perturbation(result, out)
    print(f"perturbation -> {out}")
    return 0


def cmd_benchmark_run(args: argparse.Namespace) -> int:
    import os
    from p2s.eval_benchmark.p2.run_benchmark import run_set

    root = Path(args.root) if args.root else Path(
        os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim")) / "benchmark_p2"
    config = Path(args.config) if args.config else Path(
        "configs/optimizer.frozen.yaml").resolve()
    if not config.exists():
        config = Path("configs/optimizer.yaml")
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    summary = run_set(root, args.set_name, args.evidence, seeds, args.out,
                      config, max_seconds=args.max_seconds, device=args.device)
    if args.json:
        _print(summary)
    else:
        totals = summary["totals"]
        print(f"{args.set_name}/{args.evidence}: {totals['passed']}/"
              f"{totals['programs']} passed; IoU {totals['iou_passed']}, "
              f"param {totals['param_passed']}; max {totals['max_duration_s']}s")
    return 0 if summary["totals"]["passed"] == summary["totals"]["programs"] else 1


def cmd_benchmark_calibrate(args: argparse.Namespace) -> int:
    import os
    from p2s.eval_benchmark.p2.calibrate import calibrate

    root = Path(args.root) if args.root else Path(
        os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim")) / "benchmark_p2"
    result = calibrate(root, args.config, max_seconds=args.max_seconds,
                       seed=args.seed, device=args.device,
                       threshold=args.threshold, doc=args.doc)
    ok = sum(1 for row in result["rows"] if row["ok"])
    print(f"calibration: {ok}/{len(result['rows'])} at Framed IoU >= "
          f"{args.threshold}; frozen={result['frozen']}")
    return 0 if result["all_ok"] else 1


def cmd_benchmark_render(args: argparse.Namespace) -> int:
    import os
    from p2s.eval_benchmark.p2.render import RenderError, render_benchmark, render_dev

    source = Path(args.source)
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    dev = (source / "program.py").exists() and not (source / "articulation.json").exists()
    out = Path(args.out) if args.out else (
        data_root / "benchmark_p2" / ("dev" / source.name if dev else source.name))
    try:
        if dev:
            result = render_dev(source, out, resolution=args.resolution,
                                timeout=args.timeout)
        else:
            result = render_benchmark(source, out, resolution=args.resolution,
                                      samples=args.samples, timeout=args.timeout)
    except RenderError as exc:
        print(f"render failed: {exc}", file=sys.stderr)
        return 2
    print(f"rendered {result['object_id']} -> {result['out']}")
    return 0


def cmd_perceive(args: argparse.Namespace) -> int:
    from p2s.perception.pipeline import PerceptionError, perceive

    try:
        result = perceive(args.object_dir, out_dir=args.out,
                          sam3_checkpoint=args.sam3_checkpoint,
                          moge_checkpoint=args.moge_checkpoint,
                          device=args.device, confidence=args.confidence,
                          timeout=args.timeout, sam_backend=args.sam_backend,
                          samhq_checkpoint=args.samhq_checkpoint)
    except PerceptionError as exc:
        print(f"perceive failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _print(result)
    else:
        print(f"perceived {result['object_dir']} -> {result['evidence']}")
        print(f"  scales: { {k: round(v, 4) for k, v in result['scales'].items()} }")
        if result["missing_part_masks"]:
            print(f"  missing part masks: {result['missing_part_masks']}")
    return 0


def cmd_fit(args: argparse.Namespace) -> int:
    from p2s.optimizer.fit import FitError, fit_program

    run_dir = Path(args.run_dir)
    program = run_dir / "program.py" if run_dir.is_dir() else run_dir
    try:
        result = fit_program(program, args.evidence, args.out,
                             max_seconds=args.max_seconds, seed=args.seed,
                             config_path=args.config, device=args.device,
                             cameras_path=args.cameras)
    except (FitError, FileNotFoundError, ValueError) as exc:
        print(f"fit failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _print(result)
    else:
        print(f"fit {result['program']}: framed_iou={result['framed_iou']:.4f} "
              f"mean_iou={result['mean_iou']:.4f} "
              f"admitted={result['admitted']} duration={result['duration_s']}s")
        if result["rejection_reasons"]:
            print(f"  rejection: {result['rejection_reasons']}")
        ident = [name for name, info in result["identifiable"].items()
                 if not info["identifiable"]]
        if ident:
            print(f"  unidentifiable: {ident}")
    return 0


def cmd_retrieve(args: argparse.Namespace) -> int:
    from p2s.retrieval.index import Index, query_image, query_text

    try:
        index = Index.load(args.index)
    except (OSError, ValueError) as exc:
        print(f"retrieve failed: {exc}", file=sys.stderr)
        return 2
    if args.text:
        results = query_text(index, args.text, args.k)
    else:
        images = list(args.image or [])
        if args.object_dir:
            root = Path(args.object_dir)
            for sub in ("renders", "rgb", "observations"):
                images.extend(str(p) for p in sorted((root / sub).glob("*.png")))
        if not images:
            print("retrieve needs --text, --image or --object-dir", file=sys.stderr)
            return 2
        results = query_image(index, images, args.k, exclude=args.exclude or [],
                              device=args.device)
    if args.json:
        _print(results)
        return 0
    for entry in results:
        structure = entry.get("structure") or {}
        print(f"{entry['object_id']}  {entry.get('category_name')}  "
              f"score={entry.get('score')}  links={structure.get('n_links')} "
              f"joints={structure.get('n_joints')}")
    return 0


def cmd_parity(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark.p2.parity import run_parity

    try:
        result = run_parity(args.run_dir, cameras_path=args.cameras,
                            resolution=args.resolution)
    except (FileNotFoundError, ValueError) as exc:
        print(f"parity failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _print(result)
    else:
        print(f"{result['asset_id']}: bbox_diff={result['bbox_diff_mm']} mm "
              f"mean_iou={result['mean_iou']:.4f} "
              f"{'PASS' if result['passed'] else 'FAIL'}")
        for name, value in result["iou_per_view"].items():
            print(f"  {name}: {value:.4f}")
    return 0 if result["passed"] else 1


# --------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------

def cmd_export(args: argparse.Namespace) -> int:
    from p2s.physics_export.export import ExportError, export_asset

    try:
        result = export_asset(args.run_dir, anchored=args.anchored,
                              repair=not args.no_repair, priors_path=args.priors,
                              workers=args.workers,
                              regenerate_colliders=args.regenerate_colliders)
    except ExportError as exc:
        print(f"export failed: {exc}", file=sys.stderr)
        return 2
    print(f"exported {result.asset_id}: {', '.join(result.files)}")
    counts: dict[str, int] = {}
    for finding in result.findings:
        counts[finding["category"]] = counts.get(finding["category"], 0) + 1
    print(f"export findings: {counts or 'none'}")
    return 0


# --------------------------------------------------------------------------
# validate / run-all
# --------------------------------------------------------------------------

def cmd_validate(args: argparse.Namespace) -> int:
    from p2s.physics_export.validate import ValidationError, validate_asset

    try:
        report = validate_asset(args.run_dir, gates_path=args.gates,
                                expect_path=args.expect)
    except ValidationError as exc:
        print(f"validate failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _print(report)
    else:
        counts: dict[str, int] = {}
        for finding in report["findings"]:
            counts[finding["category"]] = counts.get(finding["category"], 0) + 1
        print(f"{report['asset_id']}: passed={report['passed']} "
              f"findings={counts or 'none'} duration={report['duration_s']}s")
    return 0 if report["passed"] else 1


def cmd_run_all(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark.run_all import (
        entries_from_directory, entries_from_samples, run_all,
    )

    if args.samples:
        entries = entries_from_samples(args.samples, data_root=args.data_root)
    elif args.target:
        entries = entries_from_directory(args.target)
    else:
        print("run-all needs a directory or --samples", file=sys.stderr)
        return 2
    if not entries:
        print("run-all: no entries found", file=sys.stderr)
        return 2
    summary = run_all(entries, args.out, repair_default=not args.no_repair,
                      workers=args.workers, timeout=args.timeout,
                      data_root=args.data_root,
                      regenerate_colliders=args.regenerate_colliders)
    print(f"[run-all] {summary['passed']}/{summary['total']} passed -> "
          f"{Path(args.out) / 'summary.json'}")
    for entry in summary["entries"]:
        if not entry["passed"]:
            print(f"  FAIL {entry['name']}: {entry.get('error') or entry.get('missing')}")
    return 0 if summary["passed"] == summary["total"] else 1


def cmd_analyze_import_check(args: argparse.Namespace) -> int:
    from p2s.data import hf
    from p2s.eval_benchmark import import_check

    dataset = _dataset_dir(args.root)
    samples = hf.load_samples(args.samples or dataset / "phase1_samples.jsonl")
    ordered = sorted(samples, key=lambda r: r["object_id"])[:args.n]
    asset_dirs = [dataset / "objects" / row["object_id"] for row in ordered]
    result = import_check.check_assets(asset_dirs)
    import_check.write_markdown(args.out, result)
    print(f"import-check {result['assets']} assets: "
          f"{'OK' if result['ok'] else 'MISMATCHES'} -> {args.out}")
    return 0 if result["ok"] else 1


def cmd_analyze_priors(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark import corpus

    stats = json.loads(Path(args.stats).read_text(encoding="utf-8"))
    priors = corpus.build_priors(stats)
    import yaml
    Path(args.out).write_text(
        yaml.safe_dump(priors, sort_keys=True, allow_unicode=True), encoding="utf-8")
    print(f"physics priors -> {args.out} ({len(priors['material_density_kg_m3'])} materials)")
    return 0


def cmd_analyze_colliders(args: argparse.Namespace) -> int:
    from p2s.data import hf
    from p2s.eval_benchmark import collider_check

    dataset = _dataset_dir(args.root)
    samples = hf.load_samples(args.samples or dataset / "phase1_samples.jsonl")
    def visual_triangles(row) -> int:
        art = dataset / "objects" / row["object_id"] / "articulation.json"
        try:
            data = json.loads(art.read_text(encoding="utf-8"))
            return sum(int(link.get("triangle_count") or 0)
                       for link in data.get("links", []))
        except (OSError, ValueError):
            return 10 ** 12

    ordered = sorted(samples, key=lambda r: (visual_triangles(r), r["object_id"]))[:args.n]
    asset_dirs = [dataset / "objects" / row["object_id"] for row in ordered]
    result = collider_check.check_assets(asset_dirs)
    collider_check.write_markdown(args.out, result)
    ratios = [r["ratio"] for r in result["rows"] if r["ratio"] is not None]
    print(f"checked {result['assets']} assets -> {args.out}; "
          f"ratio median {sorted(ratios)[len(ratios)//2] if ratios else 'n/a'}")
    return 0


def cmd_analyze_calibration(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark import calibration

    summary = calibration.summarize(args.runs)
    calibration.write_markdown(args.out, summary)
    if args.json:
        Path(args.json).write_text(json.dumps(summary, indent=2) + "\n",
                                   encoding="utf-8")
    print(f"reference corpus: {summary['passed']}/{summary['assets']} passed; "
          f"failures={summary['category_counts']} -> {args.out}")
    return 0


def cmd_analyze_sweep_reference(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark import sweep_reference

    summary = sweep_reference.summarize(args.runs)
    sweep_reference.write_markdown(args.out, summary)
    print(f"sweep reference: {summary['assets']} assets, "
          f"{summary['finding_counts']} -> {args.out}")
    return 0


def cmd_analyze_acceptance(args: argparse.Namespace) -> int:
    from p2s.eval_benchmark import acceptance

    path = acceptance.write_report(
        args.out,
        positive_runs=Path(args.positive),
        negative_runs=Path(args.negative),
        reference_runs=Path(args.reference),
        determinism_run=Path(args.determinism_run) if args.determinism_run else None,
    )
    print(f"acceptance report -> {path}")
    return 0


# --------------------------------------------------------------------------
# parser / dispatch
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# scene (Phase 5 P5: input package verify + frame check)
# --------------------------------------------------------------------------

def _delivered_scene_runs():
    import os

    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    return {
        "robocasa_layout02_style01": data_root / "runs_p3" / "p8_scene_relax"
        / "robocasa_layout02_style01",
        "robocasa_layout04_style03": data_root / "runs_p3" / "p8_scenes_relax4"
        / "robocasa_layout04_style03",
        "robocasa_layout05_style05": data_root / "runs_p3" / "p8_scenes_relax4"
        / "robocasa_layout05_style05",
        "robocasa_layout07_style07": data_root / "runs_p3" / "p8_scenes_relax79"
        / "robocasa_layout07_style07",
        "robocasa_layout09_style09": data_root / "runs_p3" / "p8_scenes_relax79"
        / "robocasa_layout09_style09",
    }


def cmd_scene_verify_input(args: argparse.Namespace) -> int:
    from p2s.scene.input_package import verify_scene_input

    result = verify_scene_input(args.scene_dir)
    _print(result)
    return 0 if result["ok"] else 1


def cmd_scene_check_frame(args: argparse.Namespace) -> int:
    import os

    from p2s.scene.input_package import check_frame

    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    scene_arg = Path(args.scene_dir)
    run_dir = Path(args.run_dir) if args.run_dir else None
    scene_input = Path(args.scene_input) if args.scene_input else None
    if (scene_arg / "scene" / "scene.xml").exists():
        run_dir = run_dir or scene_arg
        scene_input = scene_input or (data_root / "scenes_p3" / scene_arg.name)
    else:
        scene_input = scene_input or scene_arg
        if run_dir is None:
            run_dir = _delivered_scene_runs().get(scene_arg.name)
    if run_dir is None or not (run_dir / "scene" / "scene.xml").exists():
        print(f"cannot locate reconstructed scene.xml for {scene_arg}; "
              "pass --run-dir", file=sys.stderr)
        return 2
    if scene_input is None or not (scene_input / "cameras.json").exists():
        print(f"cannot locate scene input package for {scene_arg}; "
              "pass --scene-input", file=sys.stderr)
        return 2
    report = check_frame(scene_input, run_dir, out_path=args.out)
    print(json.dumps({
        "scene_id": report["scene_id"],
        "run_dir": report["run_dir"],
        "views_checked": len(report["views_checked"]),
        "median_residual_m": report["median_residual_m"],
        "objects_checked": report["objects_checked"],
        "path": report.get("path"),
    }, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="p2s",
        description="pixel2sim Phase 1: DSL/NeoWorld-10K -> AssetSpec -> MuJoCo",
    )
    parser.add_argument("--version", action="version", version=f"p2s {_version()}")
    sub = parser.add_subparsers(dest="command")

    data = sub.add_parser("data", help="NeoWorld-10K download and sampling")
    dsub = data.add_subparsers(dest="data_cmd", required=True)

    fetch = dsub.add_parser("fetch", help="download manifest / light files / samples")
    fetch.add_argument("what", choices=["manifest", "light", "samples"])
    fetch.add_argument("--root", default=None, help="dataset root (default $P2S_DATA_ROOT)")
    fetch.add_argument("--samples", default=None, help="samples jsonl for `samples`")
    fetch.add_argument("--workers", type=int, default=16)
    fetch.add_argument("--force", action="store_true")
    fetch.set_defaults(func=cmd_data_fetch)

    sel = dsub.add_parser("select", help="stratified 80-asset selection")
    sel.add_argument("--n", type=int, default=80)
    sel.add_argument("--seed", type=int, default=0)
    sel.add_argument("--out", default=None)
    sel.add_argument("--root", default=None)
    sel.set_defaults(func=cmd_data_select)

    ver = dsub.add_parser("verify", help="verify sample files against manifest")
    ver.add_argument("--samples", default=None)
    ver.add_argument("--root", default=None)
    ver.add_argument("--json", action="store_true")
    ver.set_defaults(func=cmd_data_verify)

    imp = sub.add_parser("import-neoworld", help="convert an asset directory to AssetSpec")
    imp.add_argument("asset_dir")
    imp.add_argument("--out", required=True)
    imp.set_defaults(func=cmd_import_neoworld)

    analyze = sub.add_parser("analyze", help="corpus analysis")
    asub = analyze.add_subparsers(dest="analyze_cmd", required=True)
    acorpus = asub.add_parser("corpus", help="statistics for the sample corpus")
    acorpus.add_argument("--samples", default=None)
    acorpus.add_argument("--root", default=None)
    acorpus.add_argument("--out", default="docs/phase1/corpus_stats.json")
    acorpus.add_argument("--md", default=None)
    acorpus.add_argument("--priors", default=None)
    acorpus.set_defaults(func=cmd_analyze_corpus)

    aic = asub.add_parser("import-check", help="verify imports against articulation.json")
    aic.add_argument("--samples", default=None)
    aic.add_argument("--root", default=None)
    aic.add_argument("--n", type=int, default=10)
    aic.add_argument("--out", default="docs/phase1/import_check.md")
    aic.set_defaults(func=cmd_analyze_import_check)

    apr = asub.add_parser("priors", help="regenerate priors from corpus_stats.json")
    apr.add_argument("--stats", default="docs/phase1/corpus_stats.json")
    apr.add_argument("--out", default="configs/physics_priors.yaml")
    apr.set_defaults(func=cmd_analyze_priors)

    acol = asub.add_parser("colliders", help="CoACD vs dataset hull volume check")
    acol.add_argument("--samples", default=None)
    acol.add_argument("--root", default=None)
    acol.add_argument("--n", type=int, default=10)
    acol.add_argument("--out", default="docs/phase1/collider_check.md")
    acol.set_defaults(func=cmd_analyze_colliders)

    acal = asub.add_parser("calibration", help="reference corpus pass/fail summary")
    acal.add_argument("--runs", required=True)
    acal.add_argument("--out", default="docs/phase1/gate_calibration.md")
    acal.add_argument("--json", default=None)
    acal.set_defaults(func=cmd_analyze_calibration)

    asw = asub.add_parser("sweep-reference", help="reference sweep statistics")
    asw.add_argument("--runs", default="runs/phase1_reference")
    asw.add_argument("--out", default="docs/phase1/sweep_reference.md")
    asw.set_defaults(func=cmd_analyze_sweep_reference)

    aacc = asub.add_parser("acceptance", help="A1-A7 acceptance report")
    aacc.add_argument("--positive", default="runs/phase1")
    aacc.add_argument("--negative", default="runs/phase1_negative")
    aacc.add_argument("--reference", default="runs/phase1_reference")
    aacc.add_argument("--determinism-run", default="runs/phase1/rigid_box")
    aacc.add_argument("--out", default="docs/phase1/acceptance_report.md")
    aacc.set_defaults(func=cmd_analyze_acceptance)

    exp = sub.add_parser("export", help="repair meshes, build colliders, write MJCF/URDF")
    exp.add_argument("run_dir")
    exp.add_argument("--anchored", action="store_true",
                     help="root link has no free joint (fixed furniture)")
    exp.add_argument("--no-repair", action="store_true")
    exp.add_argument("--priors", default=None)
    exp.add_argument("--workers", type=int, default=None)
    exp.add_argument("--regenerate-colliders", action="store_true",
                     help="run T6 CoACD even for imported assets")
    exp.set_defaults(func=cmd_export)

    bld = sub.add_parser("build", help="run a DSL program in headless Blender")
    bld.add_argument("program")
    bld.add_argument("--out", required=True)
    bld.add_argument("--timeout", type=float, default=120.0)
    bld.add_argument("--image", default="p2s-blender:4.2.9")
    bld.add_argument("--render", action="store_true")
    bld.set_defaults(func=cmd_build)

    bench = sub.add_parser("benchmark", help="Phase 2 benchmark set operations")
    bsub = bench.add_subparsers(dest="bench_cmd", required=True)
    sel = bsub.add_parser("select", help="select the 30 benchmark objects")
    sel.add_argument("--n", type=int, default=30)
    sel.add_argument("--seed", type=int, default=0)
    sel.add_argument("--out", required=True)
    sel.add_argument("--data-root", default=None)
    sel.add_argument("--json", action="store_true")
    sel.set_defaults(func=cmd_benchmark_select)

    ren = bsub.add_parser("render", help="render 4 views + masks/depth")
    ren.add_argument("source", help="dataset object dir or dev program dir")
    ren.add_argument("--out", default=None)
    ren.add_argument("--resolution", type=int, default=768)
    ren.add_argument("--samples", type=int, default=32)
    ren.add_argument("--timeout", type=float, default=1800.0)
    ren.set_defaults(func=cmd_benchmark_render)

    per2 = bsub.add_parser("perturb", help="write a seeded perturbation")
    per2.add_argument("object_dir")
    per2.add_argument("--seed", type=int, default=0)
    per2.add_argument("--out", default=None)
    per2.set_defaults(func=cmd_benchmark_perturb)

    run = bsub.add_parser("run", help="batch perturb -> fit -> score")
    run.add_argument("--set", dest="set_name", choices=["dev", "test"], required=True)
    run.add_argument("--evidence", choices=["gt", "perceived"], default="gt")
    run.add_argument("--seeds", default="0,1,2,3,4")
    run.add_argument("--out", required=True)
    run.add_argument("--root", default=None)
    run.add_argument("--config", default=None)
    run.add_argument("--max-seconds", type=float, default=30.0)
    run.add_argument("--device", default="cuda")
    run.add_argument("--json", action="store_true")
    run.set_defaults(func=cmd_benchmark_run)

    cal = bsub.add_parser("calibrate", help="P8: fit and write theta_star.json")
    cal.add_argument("--root", default=None)
    cal.add_argument("--config", default="configs/optimizer.yaml")
    cal.add_argument("--max-seconds", type=float, default=300.0)
    cal.add_argument("--seed", type=int, default=0)
    cal.add_argument("--device", default="cuda")
    cal.add_argument("--threshold", type=float, default=0.80)
    cal.add_argument("--doc", default="docs/phase2/calibration.md")
    cal.set_defaults(func=cmd_benchmark_calibrate)

    per = sub.add_parser("perceive",
                         help="SAM 3 masks + MoGe-3 depth + scale alignment")
    per.add_argument("object_dir")
    per.add_argument("--out", default=None)
    per.add_argument("--sam3-checkpoint", default=None)
    per.add_argument("--moge-checkpoint", default=None)
    per.add_argument("--device", default="cuda")
    per.add_argument("--confidence", type=float, default=0.5)
    per.add_argument("--sam-backend", choices=["sam3", "samhq"], default="sam3")
    per.add_argument("--samhq-checkpoint", default=None)
    per.add_argument("--timeout", type=float, default=1800.0)
    per.add_argument("--json", action="store_true")
    per.set_defaults(func=cmd_perceive)

    fit = sub.add_parser("fit", help="fit constants and object pose (P7)")
    fit.add_argument("run_dir", help="directory containing program.py")
    fit.add_argument("--evidence", required=True)
    fit.add_argument("--out", required=True)
    fit.add_argument("--max-seconds", type=float, default=30.0)
    fit.add_argument("--seed", type=int, default=0)
    fit.add_argument("--config", default="configs/optimizer.yaml")
    fit.add_argument("--device", default="cuda")
    fit.add_argument("--cameras", default=None)
    fit.add_argument("--json", action="store_true")
    fit.set_defaults(func=cmd_fit)

    ret = sub.add_parser("retrieve", help="retrieve similar NeoWorld-10K objects (P2)")
    ret.add_argument("--text", default=None)
    ret.add_argument("--image", action="append", default=[])
    ret.add_argument("--object-dir", default=None)
    ret.add_argument("--k", type=int, default=5)
    ret.add_argument("--index", default="/mnt/E/pixel2sim/retrieval")
    ret.add_argument("--device", default="cuda")
    ret.add_argument("--exclude", action="append", default=[])
    ret.add_argument("--json", action="store_true")
    ret.set_defaults(func=cmd_retrieve)

    par = sub.add_parser("parity",
                         help="tensor-side mesh vs Blender OBJ (P2/B3)")
    par.add_argument("run_dir")
    par.add_argument("--cameras", default=None,
                     help="cameras.json; generated from the bbox when omitted")
    par.add_argument("--resolution", type=int, default=256)
    par.add_argument("--json", action="store_true")
    par.set_defaults(func=cmd_parity)

    val = sub.add_parser("validate", help="run all gates and write report.json")
    val.add_argument("run_dir")
    val.add_argument("--gates", default=None)
    val.add_argument("--expect", default=None)
    val.add_argument("--json", action="store_true")
    val.set_defaults(func=cmd_validate)

    run = sub.add_parser("run-all", help="build/import -> export -> validate")
    run.add_argument("target", nargs="?", default=None,
                     help="directory of program folders")
    run.add_argument("--samples", default=None, help="samples jsonl (reference assets)")
    run.add_argument("--out", required=True)
    run.add_argument("--data-root", default=None)
    run.add_argument("--workers", type=int, default=None)
    run.add_argument("--timeout", type=float, default=120.0)
    run.add_argument("--no-repair", action="store_true")
    run.add_argument("--regenerate-colliders", action="store_true")
    run.set_defaults(func=cmd_run_all)

    scene = sub.add_parser("scene", help="scene input package and frame checks")
    ssub = scene.add_subparsers(dest="scene_command")
    sverify = ssub.add_parser("verify-input",
                              help="verify a scene input package (incl. depth)")
    sverify.add_argument("scene_dir")
    sverify.set_defaults(func=cmd_scene_verify_input)
    scheck = ssub.add_parser("check-frame",
                             help="frame check residuals against observed depth")
    scheck.add_argument("scene_dir",
                        help="run dir or scene input dir")
    scheck.add_argument("--run-dir", default=None)
    scheck.add_argument("--scene-input", default=None)
    scheck.add_argument("--out", default=None)
    scheck.set_defaults(func=cmd_scene_check_frame)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 0
    return func(args)


if __name__ == "__main__":
    raise SystemExit(main())
