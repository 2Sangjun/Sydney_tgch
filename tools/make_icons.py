"""Draw the PWA icon set (no external assets required)."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icons"

NAVY_TOP = (14, 38, 57)
NAVY_BOTTOM = (6, 17, 27)
SAND = (232, 199, 154)
CREAM = (246, 239, 228)
CORAL = (255, 122, 104)
TEAL = (111, 195, 216)


def gradient(size: int, top: tuple, bottom: tuple) -> Image.Image:
    img = Image.new("RGB", (1, size))
    px = img.load()
    for y in range(size):
        t = y / max(1, size - 1)
        px[0, y] = tuple(round(a + (b - a) * t) for a, b in zip(top, bottom))
    return img.resize((size, size), Image.BILINEAR)


def load_font(size: int):
    for name in ("georgia.ttf", "times.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    s = 4
    big = size * s
    img = gradient(big, NAVY_TOP, NAVY_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(img)

    # subtle glow behind the ring
    glow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([big * 0.14, big * 0.14, big * 0.86, big * 0.86], fill=(43, 127, 155, 70))
    glow = glow.filter(ImageFilter.GaussianBlur(big * 0.06))
    img.alpha_composite(glow)

    pad = 0.13 if maskable else 0.075
    cx = cy = big / 2
    r = big * (0.5 - pad)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=SAND, width=max(2, int(big * 0.012)))

    # bridge arc inside the ring
    arc_r = r * 0.74
    d.arc([cx - arc_r, cy - arc_r * 0.15, cx + arc_r, cy + arc_r * 1.35],
          start=180, end=360, fill=SAND, width=max(2, int(big * 0.013)))
    deck_y = cy + r * 0.52
    d.line([cx - arc_r * 1.05, deck_y, cx + arc_r * 1.05, deck_y], fill=SAND, width=max(2, int(big * 0.012)))
    for i in (-3, -1.5, 0, 1.5, 3):
        x = cx + arc_r * 0.32 * i
        top = cy - abs(i) * 0.06 * arc_r - r * 0.02
        d.line([x, deck_y, x, cy + r * 0.52 - r * (0.12 - abs(i) * 0.02)], fill=SAND, width=max(1, int(big * 0.006)))

    # opera-house sails (three cream shells)
    sail_base = cy + r * 0.5
    for dx, h, w in ((-0.35, 0.62, 0.38), (0.02, 0.86, 0.44), (0.42, 0.56, 0.34)):
        bx = cx + r * dx
        d.pieslice(
            [bx - r * w / 2, sail_base - r * h, bx + r * w / 2, sail_base + r * h * 0.08],
            start=180, end=360, fill=CREAM,
        )

    # coral accent dot
    dot = big * 0.016
    d.ellipse([cx + r * 0.62 - dot, cy - r * 0.78 - dot, cx + r * 0.62 + dot, cy - r * 0.78 + dot], fill=CORAL)

    # soft corner rounding for non-maskable icons
    if not maskable:
        mask = Image.new("L", (big, big), 0)
        md = ImageDraw.Draw(mask)
        md.rounded_rectangle([0, 0, big, big], radius=int(big * 0.22), fill=255)
        img.putalpha(mask)

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    draw_icon(512).save(OUT / "icon-512.png")
    draw_icon(192).save(OUT / "icon-192.png")
    draw_icon(512, maskable=True).save(OUT / "maskable-512.png")
    draw_icon(192, maskable=True).save(OUT / "maskable-192.png")
    draw_icon(180).save(OUT / "apple-touch-icon.png")
    draw_icon(32).save(OUT / "favicon-32.png")
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
