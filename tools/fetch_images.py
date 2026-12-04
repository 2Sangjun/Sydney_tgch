"""Fetch scene photos from Wikimedia Commons for every subject in catalog.py.

Usage:
    python tools/fetch_images.py              # only subjects that have no photos yet
    python tools/fetch_images.py slug [slug]  # (re)fetch the given subjects

Picks up to two landscape photos per subject, downloads 1600px-wide JPEGs into
assets/photos/ and records attribution in tools/image_meta.json.
Commons rate-limits aggressively, so requests are throttled and retried.
"""

from __future__ import annotations

import io
import json
import re
import sys
import time
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import SUBJECTS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PHOTO_DIR = ROOT / "assets" / "photos"
META_PATH = ROOT / "tools" / "image_meta.json"
API = "https://commons.wikimedia.org/w/api.php"
UA = "SydneySpotTheDifference/1.0 (personal hobby game project)"

OK_LICENSE = re.compile(
    r"^(cc0|public domain|pd[- ].*|cc by(?:-sa)? \d\.\d(?: \w+)?|cc[- ]zero)$", re.I
)
BAD_TITLE = re.compile(
    r"(map|logo|diagram|icon|flag|poster|stamp|coat of arms|plan|drawing|painting|"
    r"engraving|screenshot|\.svg|panoramio|sign\b|menu\b)", re.I
)
MIN_W = {"landmark": 1400, "eat": 1200, "menu": 1000, "souvenir": 1000}
GAP = 2.2  # seconds between requests


def clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def get(url: str, **kw) -> requests.Response:
    for attempt in range(6):
        time.sleep(GAP)
        r = requests.get(url, headers={"User-Agent": UA}, timeout=120, **kw)
        if r.status_code == 429 or r.status_code >= 500:
            wait = int(r.headers.get("Retry-After", "0") or 0) or 8 * (attempt + 1)
            print(f"    HTTP {r.status_code}, waiting {wait}s")
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}")


def search(query: str, limit: int = 30) -> list[dict]:
    params = {
        "action": "query", "format": "json", "formatversion": "2",
        "generator": "search", "gsrsearch": f"filetype:bitmap {query}",
        "gsrnamespace": "6", "gsrlimit": str(limit),
        "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": "1600",
    }
    pages = get(API, params=params).json().get("query", {}).get("pages", [])
    out = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        if not info.get("thumburl"):
            continue
        meta = info.get("extmetadata", {})
        out.append({
            "title": p.get("title"),
            "page": info.get("descriptionurl"),
            "thumb": info.get("thumburl"),
            "width": info.get("width", 0),
            "height": info.get("height", 0),
            "license": clean_html(meta.get("LicenseShortName", {}).get("value", "")),
            "artist": clean_html(meta.get("Artist", {}).get("value", "Unknown")),
            "index": p.get("index", 999),
        })
    return out


def usable(c: dict, category: str) -> bool:
    if not c["height"] or c["width"] < MIN_W.get(category, 1200):
        return False
    if BAD_TITLE.search(c["title"] or ""):
        return False
    if not (1.2 <= c["width"] / c["height"] <= 2.1):
        return False
    return bool(OK_LICENSE.match(c["license"]))


def download(url: str) -> Image.Image:
    return Image.open(io.BytesIO(get(url).content)).convert("RGB")


def main(argv: list[str]) -> int:
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    meta: dict[str, list[dict]] = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    wanted = set(argv)

    for subj in SUBJECTS:
        slug = subj["slug"]
        if wanted and slug not in wanted:
            continue
        if not wanted and len(meta.get(slug, [])) >= 1 and (PHOTO_DIR / f"{slug}-1.jpg").exists():
            continue
        print(f"[{slug}] {subj['en']}")
        pool: list[dict] = []
        seen: set[str] = set()
        for q in subj["queries"]:
            try:
                found = search(q)
            except Exception as exc:  # noqa: BLE001
                print(f"  search failed ({q}): {exc}")
                continue
            for c in found:
                if c["title"] in seen:
                    continue
                seen.add(c["title"])
                if usable(c, subj["category"]):
                    pool.append(c)
            if len(pool) >= 4:
                break
        # prefer search rank, lightly favour 3:2 framing
        pool.sort(key=lambda c: (c["index"] + 6 * abs(c["width"] / c["height"] - 1.5)))
        entries = []
        for c in pool[:2]:
            i = len(entries) + 1
            dest = PHOTO_DIR / f"{slug}-{i}.jpg"
            try:
                img = download(c["thumb"])
            except Exception as exc:  # noqa: BLE001
                print(f"  download failed: {exc}")
                continue
            if img.width > 1600:
                img = img.resize((1600, round(img.height * 1600 / img.width)), Image.LANCZOS)
            img.save(dest, "JPEG", quality=86, optimize=True)
            entries.append({
                "file": dest.name, "landmark": subj["en"], "title": c["title"],
                "page": c["page"], "artist": c["artist"] or "Unknown",
                "license": c["license"], "width": img.width, "height": img.height,
            })
            print(f"  saved {dest.name} ({img.width}x{img.height}, {c['license']}) <- {c['title'][:70]}")
        if not entries:
            print("  !! nothing usable")
            continue
        meta[slug] = entries
        META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nmetadata -> {META_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
