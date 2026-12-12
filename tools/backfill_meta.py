"""Record attribution for photos that landed on disk before a fetch run died.

Wikimedia's upload CDN throttles hard (HTTP 429 with a 10 minute Retry-After),
so a long download run can save several files and still be killed before it
writes tools/image_meta.json. This helper batches the metadata lookup in one
API request per chunk instead of one request per file, then records every photo
that is already present.

Usage:
    python tools/backfill_meta.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image

from fetch_season2 import API, META_PATH, OK_LICENSE, PHOTO_DIR, PICKS, get

CHUNK = 10


def info_batch(titles: list[str]) -> dict[str, dict]:
    for attempt in range(6):
        try:
            pages = get(API, params={
                "action": "query", "format": "json", "formatversion": "2",
                "titles": "|".join(titles), "prop": "imageinfo",
                "iiprop": "url|size|extmetadata",
            }).json().get("query", {}).get("pages", [])
        except Exception as exc:  # rate limited or a non-JSON body
            print(f"  batch failed ({exc}), retrying", flush=True)
            time.sleep(15 * (attempt + 1))
            continue
        out = {}
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata", {})
            out[page["title"]] = {
                "license": meta.get("LicenseShortName", {}).get("value", "") or "",
                "artist": meta.get("Artist", {}).get("value", "") or "",
                "page": info.get("descriptionurl", ""),
            }
        return out
    return {}


def main() -> int:
    meta: dict[str, list[dict]] = (
        json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    )
    todo = [(slug, rnd, title) for slug, rnd, title in PICKS
            if (PHOTO_DIR / f"{slug}-{rnd}.jpg").exists()
            and not any(e.get("file") == f"{slug}-{rnd}.jpg" for e in meta.get(slug, []))]
    if not todo:
        print("nothing to backfill")
        return 0

    titles = sorted({title for _, _, title in todo})
    info: dict[str, dict] = {}
    for i in range(0, len(titles), CHUNK):
        info.update(info_batch(titles[i:i + CHUNK]))
        time.sleep(2)

    added = 0
    for slug, rnd, title in todo:
        data = info.get(title)
        if not data:
            print(f"  ?? no metadata for {title}")
            continue
        import re
        license_ = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", data["license"])).strip()
        artist = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", data["artist"])).strip() or "Unknown"
        if not OK_LICENSE.match(license_):
            print(f"  !! license not allowed for {title}: {license_}")
            continue
        path = PHOTO_DIR / f"{slug}-{rnd}.jpg"
        with Image.open(path) as im:
            w, h = im.size
        meta.setdefault(slug, []).append({
            "file": path.name, "landmark": slug, "title": title,
            "page": data["page"], "artist": artist,
            "license": license_, "width": w, "height": h,
        })
        meta[slug].sort(key=lambda e: e["file"])
        added += 1
        print(f"  recorded {path.name} ({w}x{h}, {license_})")

    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{added} entries written to tools/image_meta.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
