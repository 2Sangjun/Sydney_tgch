"""Review Commons candidates by eye before they become levels.

    python tools/candidates.py list <slug> ["extra query" ...]
        searches (catalog queries + extra ones), downloads small previews and
        writes tools/candidates/<slug>.jpg with numbered tiles.
    python tools/candidates.py pick <slug> <n> [<n2>]
        downloads the chosen candidates in full and makes them photo 1 (and 2).
        Use `keep1` as <n> to leave the current photo 1 untouched.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import SUBJECT_BY_SLUG  # noqa: E402
import fetch_images as fi  # noqa: E402

ROOT = fi.ROOT
CAND_DIR = ROOT / "tools" / "candidates"


def preview(url: str) -> Image.Image:
    # thumbnails are served at fixed widths; 640 is cheap and legible
    small = url.replace("/1600px-", "/640px-")
    try:
        return fi.download(small)
    except Exception:  # noqa: BLE001
        return fi.download(url)


def cmd_list(slug: str, extra: list[str]) -> None:
    subj = SUBJECT_BY_SLUG[slug]
    CAND_DIR.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    pool: list[dict] = []
    for q in list(subj["queries"]) + extra:
        for c in fi.search(q, limit=40):
            if c["title"] in seen:
                continue
            seen.add(c["title"])
            if fi.usable(c, subj["category"]):
                pool.append(c)
    pool = pool[:12]
    (CAND_DIR / f"{slug}.json").write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
    tiles = []
    for i, c in enumerate(pool, 1):
        try:
            im = preview(c["thumb"])
        except Exception as exc:  # noqa: BLE001
            print("preview failed", c["title"], exc)
            continue
        im.thumbnail((440, 300))
        tiles.append((i, im, c))
        print(f"{i:2d}. {c['title'][:80]}  [{c['license']}] {c['width']}x{c['height']}")
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 450, rows * 330), "black")
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("arial.ttf", 22) if Path("C:/Windows/Fonts/arial.ttf").exists() else ImageFont.load_default()
    for k, (i, im, c) in enumerate(tiles):
        x, y = (k % cols) * 450 + 5, (k // cols) * 330 + 5
        sheet.paste(im, (x, y))
        d.rectangle([x, y, x + 34, y + 30], fill=(255, 209, 102))
        d.text((x + 6, y + 2), str(i), fill="black", font=font)
    out = CAND_DIR / f"{slug}.jpg"
    sheet.save(out, quality=80)
    print("sheet ->", out)


def cmd_pick(slug: str, picks: list[str]) -> None:
    subj = SUBJECT_BY_SLUG[slug]
    pool = json.loads((CAND_DIR / f"{slug}.json").read_text(encoding="utf-8"))
    meta = json.loads(fi.META_PATH.read_text(encoding="utf-8")) if fi.META_PATH.exists() else {}
    old = meta.get(slug, [])
    new_entries = []
    for slot, token in enumerate(picks, 1):
        dest = fi.PHOTO_DIR / f"{slug}-{slot}.jpg"
        if token == "keep1":
            new_entries.append(old[0])
            continue
        c = pool[int(token) - 1]
        img = fi.download(c["thumb"])
        if img.width > 1600:
            img = img.resize((1600, round(img.height * 1600 / img.width)), Image.LANCZOS)
        img.save(dest, "JPEG", quality=86, optimize=True)
        new_entries.append({
            "file": dest.name, "landmark": subj["en"], "title": c["title"], "page": c["page"],
            "artist": c["artist"] or "Unknown", "license": c["license"],
            "width": img.width, "height": img.height,
        })
        print("saved", dest.name, c["title"][:70])
    # drop leftover slots that no longer exist
    for stale in range(len(picks) + 1, 4):
        p = fi.PHOTO_DIR / f"{slug}-{stale}.jpg"
        if p.exists():
            p.unlink()
    meta[slug] = new_entries
    fi.META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "list":
        cmd_list(sys.argv[2], sys.argv[3:])
    else:
        cmd_pick(sys.argv[2], sys.argv[3:])
