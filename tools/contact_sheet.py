from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

files = sorted(Path("assets/photos").glob("*.jpg"))
cols, tw, th = 6, 340, 226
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
sheet.save("tools/contact_sheet.jpg", quality=85)
print(len(files), sheet.size)
