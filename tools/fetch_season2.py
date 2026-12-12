"""Fetch hand-picked Commons photos for the Daejeon / KAIST season.

`fetch_images.py` searches by keyword, which is great for Sydney landmarks but
useless for small Daejeon cafes (they have no free photos) and risks picking a
wrong or low-quality file. Season 2 therefore uses an explicit list: every file
below was opened, checked and licensed by hand.

Usage:
    python tools/fetch_season2.py [slug ...]

Downloads 1600px-wide JPEGs into assets/photos/ and merges attribution into
tools/image_meta.json. Files whose title is already recorded are skipped.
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

ROOT = Path(__file__).resolve().parent.parent
PHOTO_DIR = ROOT / "assets" / "photos"
META_PATH = ROOT / "tools" / "image_meta.json"
API = "https://commons.wikimedia.org/w/api.php"
UA = "SydneySpotTheDifference/1.0 (personal hobby game project)"

OK_LICENSE = re.compile(
    r"^(cc0|public domain|pd[- ].*|cc by(?:-sa)? \d\.\d(?: \w+)?|cc[- ]zero|kogl type ?1)$", re.I
)

# slug, round, Commons file title
PICKS: list[tuple[str, int, str]] = [
    # 성심당 본점 — 외관 / 진열대
    ("sungsimdang", 1, "File:Sungsimdang 2019.jpg"),
    ("sungsimdang", 2, "File:Sungsimdang display stand.jpg"),
    # KAIST 오리연못 — 거위 떼 / 거위 횡단 표지
    ("kaist-geese", 1, "File:A flock of geese at KAIST university.jpg"),
    ("kaist-geese", 2, "File:Geese walking sign, KAIST.jpg"),
    # KAIST 캠퍼스 — 캠퍼스 길 / 분수
    ("kaist-campus", 1, "File:KAIST's campus road.jpg"),
    ("kaist-campus", 2, "File:KAIST fountains view.jpg"),
    # 한빛탑 · 엑스포과학공원 — 주간 광장 / 야경
    ("hanbit-tower", 1, "File:Expo Science Park southern plaza to north.jpg"),
    ("hanbit-tower", 2, "File:Night in Daejeon 05.jpg"),
    # 갑천 — 산책로 / 강변 광장
    ("gapcheon", 1, "File:대전광역시 서구 갑천 2025년 겨울 풍경 02.jpg"),
    ("gapcheon", 2, "File:대전광역시 서구 갑천 2025년 겨울 풍경 01.jpg"),
    # 한밭수목원 — 정자와 연못 / 갈대 연못
    ("hanbat-arboretum", 1, "File:Lydon daejeon-arboretum-lake.jpg"),
    ("hanbat-arboretum", 2, "File:Lydon daejeon-arboretum-lake-2.jpg"),
    # 계족산성 — 성곽길 / 산성 문
    ("gyejoksan", 1, "File:Gyejoksan Fortress.jpg"),
    ("gyejoksan", 2, "File:Main gate of Gyejok mountain fortress.jpg"),
    # 으능정이 스카이로드 — 두 구도
    ("skyroad", 1, "File:Daejeon Skyroad 1.jpg"),
    ("skyroad", 2, "File:Daejeon Skyroad 2.jpg"),
    # 대전 중앙시장 — 중앙종합시장 / 역전시장
    ("jungang-market", 1, "File:Daejeon Jungang Market, Dong-gu 01.jpg"),
    ("jungang-market", 2, "File:Daejeon Central Railway Market, Daejeon Jungang Market.jpg"),
    # 대전역 — 가락국수집 / 역 광장
    ("daejeon-station", 1, "File:Daejeon stn GarakGuksu.jpg"),
    ("daejeon-station", 2, "File:Daejeon Station.jpg"),
    # 한 장짜리 장면
    ("bomunsan", 1, "File:Two people viewing sunset from Bomunsan (mountain) Fortress in Daejeon, Korea.jpg"),
    ("jangtaesan", 1, "File:장태산 메타세콰이어길.png"),
    ("yuseong-oncheon", 1, "File:People take a foot bath at an outdoor public hot spring in Yuseong-gu, Daejeon, Korea.jpg"),
    ("yurim-park", 1, "File:유림공원의 튤립.jpg"),
]

TARGET_AR = 3 / 2  # the app's board looks best around 3:2


def get(url: str, **kw) -> requests.Response:
    for attempt in range(8):
        time.sleep(3 + attempt * 2)
        r = requests.get(url, headers={"User-Agent": UA}, timeout=120, **kw)
        if r.status_code == 429 or r.status_code >= 500:
            wait = int(r.headers.get("Retry-After", "0") or 0) or min(45, 10 * (attempt + 1))
            print(f"    HTTP {r.status_code}, waiting {wait}s", flush=True)
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}")


def fetch_image(url: str, title: str) -> bytes:
    """Download the file, falling back to Special:FilePath when the CDN throttles us."""
    try:
        data = get(url).content
        if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
            return data
        print("    not an image, retrying via Special:FilePath")
    except RuntimeError as exc:
        print(f"    {exc}")
    from urllib.parse import quote
    name = title.replace("File:", "")
    return get(f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(name)}?width=1600").content


def clean_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def info_for(title: str) -> dict:
    params = {
        "action": "query", "format": "json", "formatversion": "2",
        "titles": title, "prop": "imageinfo",
        "iiprop": "url|size|extmetadata", "iiurlwidth": "1600",
    }
    pages = get(API, params=params).json().get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        raise RuntimeError(f"missing on Commons: {title}")
    info = (pages[0].get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata", {})
    return {
        "thumb": info.get("thumburl"),
        "page": info.get("descriptionurl"),
        "width": info.get("width", 0),
        "height": info.get("height", 0),
        "license": clean_html(meta.get("LicenseShortName", {}).get("value", "")),
        "artist": clean_html(meta.get("Artist", {}).get("value", "Unknown")) or "Unknown",
    }


def crop_to_ar(img: Image.Image) -> Image.Image:
    """Centre-crop towards TARGET_AR without ever widening the frame."""
    ar = img.width / img.height
    if ar > TARGET_AR * 1.06:
        new_w = round(img.height * TARGET_AR)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, img.height))
    elif ar < TARGET_AR / 1.06:
        new_h = round(img.width / TARGET_AR)
        # keep a little more of the bottom half: subjects sit slightly low
        top = round((img.height - new_h) * 0.42)
        img = img.crop((0, top, img.width, top + new_h))
    return img


def main(argv: list[str]) -> int:
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    meta: dict[str, list[dict]] = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    wanted = set(argv)

    for slug, rnd, title in PICKS:
        if wanted and slug not in wanted:
            continue
        dest = PHOTO_DIR / f"{slug}-{rnd}.jpg"
        entries = meta.setdefault(slug, [])
        forced = "--force" in argv
        if dest.exists() and not forced:
            if not any(e.get("title") == title for e in entries):
                # photo landed in an earlier run that died before writing meta
                info = info_for(title)
                if not OK_LICENSE.match(info["license"]):
                    print(f"  !! license not allowed: {info['license']}")
                    continue
                with Image.open(dest) as im:
                    w, h = im.size
                entries.append({
                    "file": dest.name, "landmark": slug, "title": title,
                    "page": info["page"], "artist": info["artist"],
                    "license": info["license"], "width": w, "height": h,
                })
                entries.sort(key=lambda e: e["file"])
                meta[slug] = entries
                META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"[{slug}-{rnd}] recorded existing file ({w}x{h}, {info['license']})", flush=True)
            else:
                print(f"[{slug}-{rnd}] already present", flush=True)
            continue
        print(f"[{slug}-{rnd}] {title}", flush=True)
        info = info_for(title)
        if not OK_LICENSE.match(info["license"]):
            print(f"  !! license not allowed: {info['license']}")
            continue
        img = Image.open(io.BytesIO(fetch_image(info["thumb"], title))).convert("RGB")
        img = crop_to_ar(img)
        if img.width > 1600:
            img = img.resize((1600, round(img.height * 1600 / img.width)), Image.LANCZOS)
        img.save(dest, "JPEG", quality=88, optimize=True)
        entry = {
            "file": dest.name, "landmark": slug, "title": title,
            "page": info["page"], "artist": info["artist"],
            "license": info["license"], "width": img.width, "height": img.height,
        }
        entries = [e for e in entries if e.get("file") != dest.name]
        entries.append(entry)
        entries.sort(key=lambda e: e["file"])
        meta[slug] = entries
        # write after every file: Wikimedia throttling can kill a long run
        META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  saved {dest.name} ({img.width}x{img.height}, {info['license']})", flush=True)

    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nmetadata -> {META_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
