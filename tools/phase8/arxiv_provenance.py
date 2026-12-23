#!/usr/bin/env python3
"""Phase 8 P0: arXiv provenance for the three cited paper numbers.

The kick-off note quotes DINOv3 0.7644, P-Pen 45.41% and P-Pen 0.67% from
"NeoWorld-3 w/ BlenderMCP" vs the full model.  This tool retrieves the arXiv
record and every listed version, records download date / PDF SHA-256 / text
hashes, and searches each version's full text for those numbers plus the
metric and input-protocol markers.  Evidence is written to a JSON file under
the Phase 8 run root; downloaded PDFs/texts stay in the /mnt/E cache.

    python3 tools/phase8/arxiv_provenance.py \
        --out /mnt/E/pixel2sim/runs_p8/p0/arxiv_provenance.json

Network is allowed for this step by CP0 (2026-12-20).  No credentials are
read or written.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ARXIV_ID = "2610.27690"
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p8/p0/arxiv_provenance.json")
DEFAULT_CACHE = Path("/mnt/E/pixel2sim/cache/arxiv_2610.27690")
LOCAL_PDF = Path.home() / "Documents" / "NeoWorld-3.pdf"

CITED_TERMS = ["0.7644", "45.41", "0.67%", "76.44", "45.41%", "0.67 %"]
CONTEXT_TERMS = [
    "P-Pen", "Obj@25", "Pair@10cm", "DINOv3", "Closed",
    "VGGT", "MoGe-3", "known cameras", "RGB views", "held-out scenes",
    "10 target scenes", "nine held-out",
]


def _fetch(url: str, dest: Path, timeout: float = 120.0) -> bytes:
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={
        "User-Agent": "p2s-phase8-provenance/0.1 (+research retrieval)",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read()
    dest.write_bytes(data)
    return data


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pdftotext(pdf: Path, txt: Path) -> str:
    txt.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["pdftotext", "-layout", str(pdf), str(txt)], check=True)
    return txt.read_text(encoding="utf-8", errors="replace")


def _parse_versions(html: str) -> list[dict[str, Any]]:
    """Parse the Submission history block from the arXiv abs page."""
    versions: list[dict[str, Any]] = []
    match = re.search(r"Submission history(.{0,6000})", html, re.S)
    scope = match.group(1) if match else html
    text = re.sub(r"<[^>]+>", " ", scope)
    text = re.sub(r"\s+", " ", text)
    pattern = re.compile(
        r"\[v(?P<v>\d+)\]\s*(?:</strong>)?\s*"
        r"(?P<date>(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\s+\d{1,2}\s+\w+\s+\d{4}"
        r"\s+\d{1,2}:\d{2}:\d{2}\s+\w+)\s*\((?P<size>[^)]+)\)")
    for item in pattern.finditer(text):
        versions.append({
            "version": int(item.group("v")),
            "submitted": item.group("date"),
            "size": item.group("size"),
            "abs_url": f"https://arxiv.org/abs/{ARXIV_ID}v{item.group('v')}",
            "pdf_url": f"https://arxiv.org/pdf/{ARXIV_ID}v{item.group('v')}",
        })
    if not versions:
        # Fallback: at least record the version links visible on the page.
        for v in sorted({int(x) for x in re.findall(rf"{re.escape(ARXIV_ID)}v(\d+)", html)}):
            versions.append({"version": v,
                             "abs_url": f"https://arxiv.org/abs/{ARXIV_ID}v{v}",
                             "pdf_url": f"https://arxiv.org/pdf/{ARXIV_ID}v{v}"})
    return sorted(versions, key=lambda item: item["version"])


def _hits(text: str, term: str, limit: int = 12) -> list[dict[str, Any]]:
    lines = text.splitlines()
    out: list[dict[str, Any]] = []
    needle = term.lower()
    for index, line in enumerate(lines, 1):
        if needle in line.lower():
            snippet = re.sub(r"\s+", " ", line).strip()
            out.append({"line": index, "text": snippet[:300]})
            if len(out) >= limit:
                break
    return out


def _local_record(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = path.read_bytes()
    return {"path": str(path), "bytes": len(data), "sha256": _sha256(data)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arxiv-id", default=ARXIV_ID)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--cache", default=str(DEFAULT_CACHE))
    parser.add_argument("--local-pdf", default=str(LOCAL_PDF))
    parser.add_argument("--refresh", action="store_true",
                        help="re-download abs/PDFs even if cached")
    args = parser.parse_args(argv)

    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    abs_html = cache / f"{args.arxiv_id}_abs.html"
    abs_url = f"https://arxiv.org/abs/{args.arxiv_id}"
    if args.refresh or not abs_html.exists():
        _fetch(abs_url, abs_html)
    html = abs_html.read_text(encoding="utf-8", errors="replace")
    title_match = re.search(r"<title>(.*?)</title>", html, re.S)
    versions = _parse_versions(html)
    retrieved_at = _dt.datetime.now().astimezone().isoformat(timespec="seconds")

    for version in versions:
        number = version["version"]
        pdf_path = cache / f"{args.arxiv_id}v{number}.pdf"
        txt_path = cache / f"{args.arxiv_id}v{number}.txt"
        if args.refresh or not pdf_path.exists():
            _fetch(version["pdf_url"], pdf_path, timeout=300.0)
        data = pdf_path.read_bytes()
        version["pdf_path"] = str(pdf_path)
        version["pdf_bytes"] = len(data)
        version["pdf_sha256"] = _sha256(data)
        version["downloaded_at"] = _dt.datetime.now().astimezone().isoformat(
            timespec="seconds")
        text = _pdftotext(pdf_path, txt_path)
        version["text_path"] = str(txt_path)
        version["text_chars"] = len(text)
        version["text_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        version["cited_number_hits"] = {
            term: _hits(text, term) for term in CITED_TERMS}
        version["protocol_marker_present"] = {
            term: (term.lower() in text.lower()) for term in CONTEXT_TERMS}

    local = _local_record(Path(args.local_pdf))
    if local:
        local["matches_version"] = [
            item["version"] for item in versions
            if item.get("pdf_sha256") == local["sha256"]]

    result = {
        "arxiv_id": args.arxiv_id,
        "abs_url": abs_url,
        "abs_retrieved_at": retrieved_at,
        "title": (re.sub(r"\s+", " ", title_match.group(1)).strip()
                  if title_match else None),
        "versions": versions,
        "local_pdf": local,
        "cited_terms": CITED_TERMS,
        "tool": "tools/phase8/arxiv_provenance.py",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({
        "out": str(out),
        "versions": [{
            "version": v["version"], "submitted": v.get("submitted"),
            "pdf_sha256": v["pdf_sha256"],
            "found": {t: len(h) for t, h in v["cited_number_hits"].items() if h},
        } for v in versions],
        "local_matches": local.get("matches_version") if local else None,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
