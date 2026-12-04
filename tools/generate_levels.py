"""Generate spot-the-difference pairs from the downloaded landmark photos.

Usage: python tools/generate_levels.py

For every photo two rounds are produced:
  * round 1 -> medium difficulty
  * round 2 -> hard difficulty

Outputs
  assets/levels/<id>-a.jpg / -b.jpg   (1400px wide pair)
  assets/thumbs/<id>.jpg              (level-select thumbnail)
  data/levels.js                      (window.LEVELS = [...])
  data/credits.js                     (window.CREDITS = [...])
"""

from __future__ import annotations

import json
import math
import random
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
PHOTO_DIR = ROOT / "assets" / "photos"
LEVEL_DIR = ROOT / "assets" / "levels"
THUMB_DIR = ROOT / "assets" / "thumbs"
DATA_DIR = ROOT / "data"
META_PATH = ROOT / "tools" / "image_meta.json"

TARGET_W = 1400
DIFFS_PER_ROUND = 6

DIFFICULTY = {
    1: {"label": "보통", "radius": (32, 46), "strength": 1.0, "seed": 11},
    2: {"label": "어려움", "radius": (24, 36), "strength": 0.72, "seed": 29},
}


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def load_rgb(path: Path, width: int = TARGET_W) -> Image.Image:
    img = Image.open(path).convert("RGB")
    if img.width != width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    return img


def ellipse_mask(w: int, h: int, cx: float, cy: float, rx: float, ry: float, feather: float) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    m = np.clip(1.6 - d, 0.0, 1.0)
    if feather > 0:
        m = ndimage.gaussian_filter(m.astype(np.float32), feather)
    return np.clip(m, 0.0, 1.0)


def blend(base: np.ndarray, changed: np.ndarray, mask: np.ndarray) -> np.ndarray:
    m = mask[..., None]
    return np.clip(base * (1 - m) + changed * m, 0, 255)


def local_std(gray: np.ndarray, cx: int, cy: int, r: int) -> float:
    y0, y1 = max(0, cy - r), min(gray.shape[0], cy + r)
    x0, x1 = max(0, cx - r), min(gray.shape[1], cx + r)
    return float(gray[y0:y1, x0:x1].std())


def region_colors(rgb: np.ndarray, cx: int, cy: int, r: int) -> tuple[float, float, float]:
    y0, y1 = max(0, cy - r), min(rgb.shape[0], cy + r)
    x0, x1 = max(0, cx - r), min(rgb.shape[1], cx + r)
    patch = rgb[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    return tuple(patch.mean(axis=0))


def is_sky(rgb: np.ndarray, cx: int, cy: int, r: int, h: int) -> bool:
    mr, mg, mb = region_colors(rgb, cx, cy, r)
    return cy < h * 0.55 and mb > 120 and mb >= mr and mb >= mg - 4


def is_water(rgb: np.ndarray, cx: int, cy: int, r: int, h: int) -> bool:
    mr, mg, mb = region_colors(rgb, cx, cy, r)
    return cy > h * 0.45 and mb > 70 and mb >= mr - 6


# --------------------------------------------------------------------------- #
# difference effects
# --------------------------------------------------------------------------- #
def fx_hue(img: np.ndarray, mask: np.ndarray, rng: random.Random, strength: float) -> np.ndarray:
    pil = Image.fromarray(img.astype(np.uint8)).convert("HSV")
    hsv = np.asarray(pil).astype(np.int16)
    delta = int(rng.choice([-1, 1]) * rng.randint(18, 34) * strength)
    hsv[..., 0] = (hsv[..., 0] + delta) % 256
    hsv[..., 1] = np.clip(hsv[..., 1] * (1 + 0.15 * strength), 0, 255)
    out = np.asarray(Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")).astype(np.float32)
    return blend(img, out, mask)


def fx_saturation(img: np.ndarray, mask: np.ndarray, rng: random.Random, strength: float) -> np.ndarray:
    hsv = np.asarray(Image.fromarray(img.astype(np.uint8)).convert("HSV")).astype(np.float32)
    factor = 0.12 if rng.random() < 0.5 else 1.0 + 0.75 * strength
    hsv[..., 1] = np.clip(hsv[..., 1] * factor, 0, 255)
    out = np.asarray(Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")).astype(np.float32)
    return blend(img, out, mask)


def fx_value(img: np.ndarray, mask: np.ndarray, rng: random.Random, strength: float) -> np.ndarray:
    shift = rng.choice([-1, 1]) * (30 + 16 * strength)
    out = np.clip(img + shift, 0, 255)
    return blend(img, out, mask)


def fx_blur(img: np.ndarray, mask: np.ndarray, rng: random.Random, strength: float) -> np.ndarray:
    radius = 4.0 + 3.0 * strength
    out = np.asarray(Image.fromarray(img.astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))).astype(np.float32)
    return blend(img, out, mask)


def fx_remove(img: np.ndarray, mask: np.ndarray, rng: random.Random, strength: float) -> np.ndarray:
    """Median-filter the area so small objects melt into the background."""
    size = int(rng.choice([15, 19, 23]))
    out = np.asarray(Image.fromarray(img.astype(np.uint8)).filter(ImageFilter.MedianFilter(size))).astype(np.float32)
    # a gentle tone match avoids a visible smudge
    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, 2.2, img.shape).astype(np.float32)
    out = np.clip(out + noise, 0, 255)
    return blend(img, out, mask)


def _draw_birds(size: int, rng: random.Random) -> Image.Image:
    s = 4
    layer = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    n = rng.randint(2, 3)
    for i in range(n):
        bx = size * s * (0.22 + 0.28 * i) + rng.uniform(-4, 4) * s
        by = size * s * (0.55 + rng.uniform(-0.12, 0.12))
        w = size * s * rng.uniform(0.12, 0.17)
        h = w * 0.42
        col = (28, 32, 40, 235)
        d.arc([bx - w, by - h, bx, by + h], 200, 340, fill=col, width=max(2, int(w * 0.18)))
        d.arc([bx, by - h, bx + w, by + h], 200, 340, fill=col, width=max(2, int(w * 0.18)))
    return layer.resize((size, size), Image.LANCZOS)


def _draw_boat(size: int, rng: random.Random) -> Image.Image:
    s = 4
    layer = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx = size * s * 0.5
    base = size * s * 0.78
    w = size * s * 0.30
    h = size * s * 0.34
    white = (248, 248, 244, 240)
    hull = (32, 46, 66, 240)
    # hull
    d.polygon([(cx - w * 0.62, base), (cx + w * 0.62, base), (cx + w * 0.42, base + h * 0.18),
               (cx - w * 0.42, base + h * 0.18)], fill=hull)
    # mainsail
    d.polygon([(cx, base - h), (cx, base - h * 0.08), (cx + w * 0.55, base - h * 0.08)], fill=white)
    d.polygon([(cx - w * 0.06, base - h * 0.9), (cx - w * 0.06, base - h * 0.08),
               (cx - w * 0.5, base - h * 0.08)], fill=(236, 238, 240, 235))
    return layer.resize((size, size), Image.LANCZOS)


def fx_add_object(img: np.ndarray, mask: np.ndarray, cx: int, cy: int, r: int,
                  kind: str, rng: random.Random, strength: float) -> np.ndarray:
    size = max(24, int(r * 1.3))
    sprite = _draw_birds(size, rng) if kind == "bird" else _draw_boat(size, rng)
    canvas = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    canvas.alpha_composite(sprite, (max(0, cx - size // 2), max(0, cy - size // 2)))
    out = np.asarray(canvas.convert("RGB")).astype(np.float32)
    return blend(img, out, mask)


# --------------------------------------------------------------------------- #
# placement
# --------------------------------------------------------------------------- #
def place_regions(w: int, h: int, count: int, radius_range: tuple[int, int],
                  gray: np.ndarray, rng: random.Random) -> list[tuple[int, int, int]]:
    regions: list[tuple[int, int, int]] = []
    min_dist_factor = 3.0
    attempts = 0
    while len(regions) < count and attempts < 4000:
        attempts += 1
        r = rng.randint(*radius_range)
        cx = rng.randint(int(w * 0.08), int(w * 0.92))
        cy = rng.randint(int(h * 0.08), int(h * 0.92))
        if cx - r < 0 or cx + r > w or cy - r < 0 or cy + r > h:
            continue
        if any(math.hypot(cx - x, cy - y) < min_dist_factor * max(r, rr) for x, y, rr in regions):
            continue
        spread = local_std(gray, cx, cy, r)
        luma = float(gray[max(0, cy - r):cy + r, max(0, cx - r):cx + r].mean())
        # avoid the flattest areas (nothing to change), total noise, and near-black spots
        if spread < 6 or spread > 90 or luma < 34 or luma > 244:
            continue
        regions.append((cx, cy, r))
    return regions


# --------------------------------------------------------------------------- #
# round generation
# --------------------------------------------------------------------------- #
def choose_effect(cx: int, cy: int, r: int, rgb: np.ndarray, gray: np.ndarray,
                  rng: random.Random, strength: float) -> tuple[str, str]:
    """Return (effect, sprite_kind)."""
    sky = is_sky(rgb, cx, cy, r, rgb.shape[0])
    water = is_water(rgb, cx, cy, r, rgb.shape[0])
    spread = local_std(gray, cx, cy, r)
    roll = rng.random()

    if sky and spread < 26 and roll < 0.30:
        return "add", "bird"
    if water and spread < 34 and roll < 0.32:
        return "add", "boat"
    if spread < 34 and roll < 0.52:
        return "remove", ""
    if roll < 0.72:
        return "hue", ""
    if roll < 0.82:
        return "saturation", ""
    if roll < 0.92:
        return "blur", ""
    return "value", ""


def build_round(img: Image.Image, rnd: int, rng: random.Random) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    cfg = DIFFICULTY[rnd]
    base = np.asarray(img).astype(np.float32)
    gray = np.asarray(img.convert("L")).astype(np.float32)
    h, w = gray.shape
    regions = place_regions(w, h, DIFFS_PER_ROUND, cfg["radius"], gray, rng)
    target_mean = 34 if rnd == 1 else 27

    out = base.copy()
    diffs: list[dict] = []
    for cx, cy, r in regions:
        effect, kind = choose_effect(cx, cy, r, base.astype(np.uint8), gray, rng, cfg["strength"])
        rx, ry = r, r * rng.uniform(1.05, 1.3)
        feather = r * 0.42
        mask = ellipse_mask(w, h, cx, cy, rx, ry, feather)
        weight = max(mask.sum(), 1.0)

        def apply(src: np.ndarray, strength: float) -> np.ndarray:
            if effect == "add":
                return fx_add_object(src, mask, cx, cy, int(r * 0.9), kind, rng, strength)
            if effect == "remove":
                return fx_remove(src, mask, rng, strength)
            if effect == "hue":
                return fx_hue(src, mask, rng, strength)
            if effect == "saturation":
                return fx_saturation(src, mask, rng, strength)
            if effect == "blur":
                return fx_blur(src, mask, rng, strength)
            return fx_value(src, mask, rng, strength)

        out = apply(out, cfg["strength"])

        # make sure the change is actually visible, then stop
        def region_delta(src: np.ndarray) -> float:
            d = np.abs(src - base).sum(axis=2)
            return float((d * mask).sum() / weight)

        for _ in range(3):
            if region_delta(out) >= target_mean:
                break
            if effect in ("hue", "saturation", "blur", "value"):
                out = apply(out, 1.6)
            else:
                # removal / added sprite ended up too subtle: add a clear tone shift
                shift = float(rng.choice([-1, 1])) * 36
                toned = np.clip(out + shift, 0, 255)
                out = blend(out, toned, mask)

        # hue/saturation edits do nothing on grey areas - guarantee visibility
        if region_delta(out) < target_mean:
            shift = float(rng.choice([-1, 1])) * 34
            toned = np.clip(out + shift, 0, 255)
            out = blend(out, toned, mask)

        diffs.append({
            "x": round(cx / w, 5),
            "y": round(cy / h, 5),
            "r": round(max(rx, ry) * 1.55 / w, 5),
            "kind": effect,
        })
    return base, out, diffs


def verify(a: Image.Image, b: Image.Image, diffs: list[dict], rnd: int) -> list[str]:
    """Cheap sanity checks, reported on the console."""
    problems = []
    aa = np.asarray(a).astype(np.int16)
    bb = np.asarray(b).astype(np.int16)
    delta = np.abs(aa - bb).sum(axis=2)
    ys, xs = np.nonzero(delta > 45)
    h, w = delta.shape
    total = len(xs)
    if total < w * h * 0.0015:
        problems.append(f"too few changed pixels ({total})")
    for d in diffs:
        cx, cy = d["x"] * w, d["y"] * h
        rr = d["r"] * w * 0.75
        y0, y1 = int(max(0, cy - rr)), int(min(h, cy + rr))
        x0, x1 = int(max(0, cx - rr)), int(min(w, cx + rr))
        region = delta[y0:y1, x0:x1]
        if not region.size:
            problems.append("empty region")
            continue
        frac = (region > 45).mean()
        peak = int(region.max())
        if frac < 0.10 and peak < 150:
            problems.append(f"weak diff at ({cx:.0f},{cy:.0f}) frac={frac:.2f} peak={peak}")
    return problems


def main() -> int:
    LEVEL_DIR.mkdir(parents=True, exist_ok=True)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    levels: list[dict] = []
    credits: list[dict] = []

    for photo in sorted(PHOTO_DIR.glob("*.jpg")):
        slug, idx = photo.stem.rsplit("-", 1)
        rnd = int(idx)
        if rnd not in DIFFICULTY:
            continue
        info = None
        for entry in meta.get(slug, []):
            if entry["file"] == photo.name:
                info = entry
                break
        landmark = (info or {}).get("landmark", slug.replace("-", " ").title())

        rng = random.Random(zlib.crc32(f"{slug}-{rnd}-{DIFFICULTY[rnd]['seed']}".encode()))
        img = load_rgb(photo)
        base, altered, diffs = build_round(img, rnd, rng)

        level_id = f"{slug}-{rnd}"
        a_path = LEVEL_DIR / f"{level_id}-a.jpg"
        b_path = LEVEL_DIR / f"{level_id}-b.jpg"
        Image.fromarray(base.astype(np.uint8)).save(a_path, "JPEG", quality=84, optimize=True, progressive=True)
        Image.fromarray(altered.astype(np.uint8)).save(b_path, "JPEG", quality=84, optimize=True, progressive=True)

        # verify against the JPEG round-trip, exactly what players see
        a = Image.open(a_path).convert("RGB")
        b = Image.open(b_path).convert("RGB")
        problems = verify(a, b, diffs, rnd)

        thumb = a.copy()
        thumb.thumbnail((480, 480), Image.LANCZOS)
        thumb.save(THUMB_DIR / f"{level_id}.jpg", "JPEG", quality=82, optimize=True)

        levels.append({
            "id": level_id,
            "slug": slug,
            "landmark": landmark,
            "round": rnd,
            "difficulty": DIFFICULTY[rnd]["label"],
            "photo": f"assets/levels/{level_id}-a.jpg",
            "altered": f"assets/levels/{level_id}-b.jpg",
            "thumb": f"assets/thumbs/{level_id}.jpg",
            "width": a.width,
            "height": a.height,
            "diffs": diffs,
        })
        if info:
            credits.append({
                "id": level_id,
                "landmark": landmark,
                "title": info["title"].replace("File:", ""),
                "artist": info["artist"],
                "license": info["license"],
                "page": info["page"],
            })
        status = "OK" if not problems else "; ".join(problems)
        print(f"{level_id:24s} {a.width}x{a.height} diffs={len(diffs)} -> {status}")

    payload = "window.LEVELS = " + json.dumps(levels, ensure_ascii=False, indent=1) + ";\n"
    (DATA_DIR / "levels.js").write_text(payload, encoding="utf-8")
    credit_payload = "window.CREDITS = " + json.dumps(credits, ensure_ascii=False, indent=1) + ";\n"
    (DATA_DIR / "credits.js").write_text(credit_payload, encoding="utf-8")
    print(f"\n{len(levels)} levels written to {DATA_DIR/'levels.js'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
