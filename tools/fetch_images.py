"""Fetch Sydney landmark photos from Wikimedia Commons.

Usage: python tools/fetch_images.py

Picks two landscape photos per landmark, downloads 1600px-wide JPEGs into
assets/photos/, and writes attribution metadata to tools/image_meta.json.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PHOTO_DIR = ROOT / "assets" / "photos"
META_PATH = ROOT / "tools" / "image_meta.json"
API = "https://commons.wikimedia.org/w/api.php"
UA = "SydneySpotTheDifference/1.0 (personal game project)"

LANDMARKS = [
    ("opera-house", "Sydney Opera House", "Sydney Opera House exterior"),
    ("harbour-bridge", "Sydney Harbour Bridge", "Sydney Harbour Bridge"),
    ("bondi-beach", "Bondi Beach", "Bondi Beach Sydney"),
    ("circular-quay", "Circular Quay", "Circular Quay Sydney"),
    ("the-rocks", "The Rocks", "The Rocks Sydney street"),
    ("darling-harbour", "Darling Harbour", "Darling Harbour Sydney"),
    ("luna-park", "Luna Park", "Luna Park Sydney entrance"),
    ("qvb", "Queen Victoria Building", "Queen Victoria Building Sydney"),
    ("st-marys", "St Mary's Cathedral", "St Mary's Cathedral Sydney"),
    ("botanic-garden", "Royal Botanic Garden", "Royal Botanic Garden Sydney"),
    ("sydney-tower", "Sydney Tower", "Sydney Tower Eye"),
    ("manly-beach", "Manly Beach", "Manly Beach Sydney"),
]

OK_LICENSE = re.compile(
    r"^(cc0|public domain|cc by(?:-sa)? \d\.\d|cc by(?:-sa)? \d\.\d \w+)$", re.I
)


def clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def search(query: str, limit: int = 30) -> list[dict]:
    params = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrsearch": f"filetype:bitmap {query}",
        "gsrnamespace": "6",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata",
        "iiurlwidth": "1600",
    }
    r = requests.get(API, params=params, headers={"User-Agent": UA}, timeout=60)
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", [])
    out = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        if not info.get("thumburl"):
            continue
        meta = info.get("extmetadata", {})
        lic = clean_html(meta.get("LicenseShortName", {}).get("value", ""))
        w, h = info.get("width", 0), info.get("height", 0)
        out.append(
            {
                "title": p.get("title"),
                "page": info.get("descriptionurl"),
                "thumb": info.get("thumburl"),
                "width": w,
                "height": h,
                "license": lic,
                "artist": clean_html(meta.get("Artist", {}).get("value", "Unknown")),
                "credit": clean_html(meta.get("Credit", {}).get("value", "")),
                "index": p.get("index", 999),
            }
        )
    return out


def pick(cands: list[dict], count: int) -> list[dict]:
    good = []
    for c in cands:
        if c["width"] < 1400 or not c["height"]:
            continue
        ratio = c["width"] / c["height"]
        if not (1.25 <= ratio <= 2.3):
            continue
        if not OK_LICENSE.match(c["license"]):
            continue
        good.append(c)
    # Prefer 3:2-ish framing, then search rank.
    good.sort(key=lambda c: (abs(c["width"] / c["height"] - 1.5), c["index"]))
    picked: list[dict] = []
    for c in good:
        if c["title"] in {p["title"] for p in picked}:
            continue
        picked.append(c)
        if len(picked) == count:
            break
    return picked


def download(url: str) -> Image.Image:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=120)
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def main() -> int:
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    existing = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    meta: dict[str, list[dict]] = existing
    for slug, name, query in LANDMARKS:
        print(f"[{slug}] searching: {query}")
        try:
            cands = search(query)
        except Exception as exc:  # noqa: BLE001
            print(f"  search failed: {exc}")
            continue
        chosen = pick(cands, 2)
        if len(chosen) < 2:
            print(f"  only {len(chosen)} usable candidates")
        entries = []
        for i, c in enumerate(chosen, start=1):
            dest = PHOTO_DIR / f"{slug}-{i}.jpg"
            if dest.exists() and slug in meta and len(meta[slug]) >= i:
                entries.append(meta[slug][i - 1])
                print(f"  keep {dest.name}")
                continue
            try:
                img = download(c["thumb"])
            except Exception as exc:  # noqa: BLE001
                print(f"  download failed: {exc}")
                continue
            if img.width > 1600:
                img = img.resize((1600, round(img.height * 1600 / img.width)), Image.LANCZOS)
            img.save(dest, "JPEG", quality=86, optimize=True)
            entry = {
                "file": dest.name,
                "landmark": name,
                "title": c["title"],
                "page": c["page"],
                "artist": c["artist"] or "Unknown",
                "license": c["license"],
                "width": img.width,
                "height": img.height,
            }
            entries.append(entry)
            print(f"  saved {dest.name} ({img.width}x{img.height}, {c['license']})")
            time.sleep(0.3)
        meta[slug] = entries

    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nmetadata -> {META_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
