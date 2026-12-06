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


# --------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------

def cmd_export(args: argparse.Namespace) -> int:
    from p2s.physics_export.export import ExportError, export_asset

    try:
        result = export_asset(args.run_dir, anchored=args.anchored,
                              repair=not args.no_repair, priors_path=args.priors,
                              workers=args.workers)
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
# parser / dispatch
# --------------------------------------------------------------------------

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

    exp = sub.add_parser("export", help="repair meshes, build colliders, write MJCF/URDF")
    exp.add_argument("run_dir")
    exp.add_argument("--anchored", action="store_true",
                     help="root link has no free joint (fixed furniture)")
    exp.add_argument("--no-repair", action="store_true")
    exp.add_argument("--priors", default=None)
    exp.add_argument("--workers", type=int, default=None)
    exp.set_defaults(func=cmd_export)

    bld = sub.add_parser("build", help="run a DSL program in headless Blender")
    bld.add_argument("program")
    bld.add_argument("--out", required=True)
    bld.add_argument("--timeout", type=float, default=120.0)
    bld.add_argument("--image", default="p2s-blender:4.2.9")
    bld.add_argument("--render", action="store_true")
    bld.set_defaults(func=cmd_build)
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
