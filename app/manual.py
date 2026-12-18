"""Read-only access to the supplied manuals: page text, page images, keyword search."""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PAGES_DIR = DATA / "pages"

_BOILER = re.compile(
    r"For technical questions, please call 1-800-444-3353\.|Item 57812|^Page \d+$|"
    r"^(Safety|Welding Tips|MAINTENANCE|TIG / Stick|CONTROLS|Wire|BaSic Welding|Setup)$",
    re.I | re.M)
_WORD = re.compile(r"[a-z0-9][a-z0-9/\-\.]*")
_STOP = set("the a an and or of to in on is are for with what how do i my it this that be at by "
            "from as should can does need which when if me you your get getting".split())


def ensure_index() -> None:
    """Build data/pages.json + page PNGs from files/*.pdf on first run."""
    index = DATA / "pages.json"
    if index.is_file() and PAGES_DIR.is_dir():
        try:
            records = json.loads(index.read_text(encoding="utf-8"))
            if (len(records) == 51 and all((PAGES_DIR / p["image"]).stat().st_size > 0 for p in records)
                    and all(pdf.stat().st_mtime <= index.stat().st_mtime for pdf in (ROOT / "files").glob("*.pdf"))):
                return
        except (OSError, ValueError, KeyError, TypeError):
            pass
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_index.py")], check=True)
    load.cache_clear()


@lru_cache(maxsize=1)
def load() -> list[dict]:
    pages = json.loads((DATA / "pages.json").read_text(encoding="utf-8"))
    for p in pages:
        p["clean"] = re.sub(r"\n\s*\n+", "\n", _BOILER.sub("", p["text"])).strip()
        p["tokens"] = Counter(tokens(p["clean"]))
    return pages


def tokens(text: str) -> list[str]:
    return [t.strip(".-/") for t in _WORD.findall(text.lower()) if t not in _STOP and len(t.strip(".-/")) > 1]


def get(doc: str, page: int) -> dict | None:
    return next((p for p in load() if p["doc"] == doc and p["page"] == page), None)


def page_text(doc: str, page: int) -> str:
    p = get(doc, page)
    return p["text"] if p else ""


def image_path(doc: str, page: int) -> Path | None:
    """Path of a rendered page. Only names present in the index are ever returned."""
    p = get(doc, page)
    return PAGES_DIR / p["image"] if p else None


def summary(p: dict) -> dict:
    return {"doc": p["doc"], "doc_title": p["doc_title"], "page": p["page"],
            "width": p["width"], "height": p["height"], "has_text": bool(p["clean"])}


def search(query: str, k: int = 5) -> list[dict]:
    """BM25-ish keyword ranking over pages. Good enough for 51 pages; no embeddings needed."""
    pages = load()
    q = tokens(query)
    if not q:
        return []
    n = len(pages)
    avg = sum(sum(p["tokens"].values()) for p in pages) / n
    scored = []
    for p in pages:
        length = sum(p["tokens"].values()) or 1
        s = 0.0
        for t in q:
            tf = p["tokens"].get(t, 0)
            if not tf:
                continue
            df = sum(1 for o in pages if t in o["tokens"])
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            s += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / avg))
        if s > 0:
            scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    return [{**summary(p), "score": round(s, 2), "snippet": snippet(p["clean"], q)} for s, p in scored[:k]]


def snippet(text: str, q: list[str], width: int = 260) -> str:
    flat = re.sub(r"\s+", " ", text)
    low = flat.lower()
    pos = min((i for i in (low.find(t) for t in q) if i >= 0), default=0)
    start = max(0, pos - 60)
    return ("…" if start else "") + flat[start:start + width].strip() + ("…" if start + width < len(flat) else "")
