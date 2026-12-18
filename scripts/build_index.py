"""Build the local manual index: per-page text (JSON) + rendered page PNGs.

Run:  python scripts/build_index.py
Reads only files/*.pdf. Writes data/pages.json and data/pages/<doc>-<n>.png.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parent.parent
FILES = ROOT / "files"
DATA = ROOT / "data"
DOCS = {
    "owner-manual": "Owner's Manual",
    "quick-start-guide": "Quick Start Guide",
    "selection-chart": "Welding Process Selection Chart",
}


def main() -> int:
    out_dir = DATA / "pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = []
    for doc_id, title in DOCS.items():
        pdf = FILES / f"{doc_id}.pdf"
        if not pdf.exists():
            print(f"missing {pdf}", file=sys.stderr)
            return 1
        with fitz.open(pdf) as doc:
            for i, page in enumerate(doc, start=1):
                text = page.get_text("text").strip()
                pix = page.get_pixmap(dpi=110)
                name = f"{doc_id}-{i:02d}.png"
                pix.save(out_dir / name)
                pages.append({
                    "doc": doc_id, "doc_title": title, "page": i,
                    "image": name, "width": pix.width, "height": pix.height,
                    "text": text,
                })
    (DATA / "pages.json").write_text(json.dumps(pages, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"indexed {len(pages)} pages -> {DATA / 'pages.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
