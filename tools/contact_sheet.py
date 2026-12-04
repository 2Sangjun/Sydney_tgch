"""Contact sheet of downloaded photos for manual review.

    python tools/contact_sheet.py [out.jpg] [slug ...]
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
out = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "tools" / "contact_sheet.jpg")
only = set(sys.argv[2:])
files = sorted(p for p in (ROOT / "assets" / "photos").glob("*.jpg")
               if not only or p.stem.rsplit("-", 1)[0] in only)
cols, tw, th = 5, 380, 254
rows = (len(files) + cols - 1) // cols
sheet = Image.new("RGB", (cols * tw, rows * (th + 24)), "black")
d = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("arial.ttf", 16)
except OSError:
    font = ImageFont.load_default()
for i, f in enumerate(files):
    im = Image.open(f)
    im.thumbnail((tw - 4, th - 4))
    x, y = (i % cols) * tw, (i // cols) * (th + 24)
    sheet.paste(im, (x + 2, y + 2))
    d.text((x + 4, y + th + 2), f.stem, fill="white", font=font)
sheet.save(out, quality=85)
print(len(files), sheet.size)
