"""Last-resort single-file fetcher for the Daejeon season.

The bulk fetcher walks PICKS and can be killed halfway by Wikimedia's throttling.
This one takes only the photos that are still missing and pulls them from
whichever CDN host the API hands out (thumb.wikimedia.org is usually far less
congested than upload.wikimedia.org).

Usage:
    python tools/fetch_missing.py [slug ...]
"""

from __future__ import annotations

import io
import sys
import time

import requests
from PIL import Image

from fetch_season2 import API, PHOTO_DIR, PICKS, UA, crop_to_ar

HDR = {"User-Agent": UA}


def main(argv: list[str]) -> int:
    missing = [(slug, rnd, title) for slug, rnd, title in PICKS
               if not (PHOTO_DIR / f"{slug}-{rnd}.jpg").exists()
               and (not argv or slug in argv)]
    if not missing:
        print("nothing missing")
        return 0
    print("missing:", ", ".join(f"{s}-{r}" for s, r, _ in missing))

    titles = "|".join(title for _, _, title in missing)
    pages = {}
    for attempt in range(6):
        r = requests.get(API, params={
            "action": "query", "format": "json", "formatversion": "2",
            "titles": titles, "prop": "imageinfo", "iiprop": "url|size",
            "iiurlwidth": "1600",
        }, headers=HDR, timeout=60)
        if r.text.strip().startswith("{"):
            pages = {p["title"]: p for p in r.json()["query"]["pages"]}
            break
        print(f"  api throttled (HTTP {r.status_code}), retrying")
        time.sleep(10 * (attempt + 1))
    if not pages:
        print("api unavailable")
        return 1

    saved = 0
    for slug, rnd, title in missing:
        page = pages.get(title) or {}
        info = (page.get("imageinfo") or [{}])[0]
        url = info.get("thumburl")
        if not url:
            print(f"  ?? no url for {title}")
            continue
        print(f"[{slug}-{rnd}] {title}")
        urls = [url]
        from urllib.parse import quote
        urls.append("https://commons.wikimedia.org/wiki/Special:FilePath/"
                    + quote(title.replace("File:", "")) + "?width=1600")
        data = None
        for candidate in urls:
            for attempt in range(4):
                rr = requests.get(candidate, headers=HDR, timeout=120, allow_redirects=True)
                head = rr.content[:8]
                if rr.status_code == 200 and (head[:3] == b"\xff\xd8\xff" or head == b"\x89PNG\r\n\x1a\n"):
                    data = rr.content
                    break
                print(f"    HTTP {rr.status_code} ({candidate.split('/')[2]}), retrying")
                time.sleep(15)
            if data:
                break
        if not data:
            print("    gave up")
            continue
        img = Image.open(io.BytesIO(data)).convert("RGB")
        img = crop_to_ar(img)
        if img.width > 1600:
            img = img.resize((1600, round(img.height * 1600 / img.width)), Image.LANCZOS)
        dest = PHOTO_DIR / f"{slug}-{rnd}.jpg"
        img.save(dest, "JPEG", quality=88, optimize=True)
        saved += 1
        print(f"    saved {dest.name} ({img.width}x{img.height})")
        time.sleep(3)
    print(f"{saved} photo(s) saved")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
