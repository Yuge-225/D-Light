"""Render every OLED face to docs/faces.png (runs on a laptop; needs Pillow)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image, ImageDraw  # noqa: E402

from sunflower import config as C  # noqa: E402
from sunflower.hw.face import FACES, draw_face  # noqa: E402

SCALE, PAD = 4, 4
w, h = C.OLED_WIDTH, C.OLED_HEIGHT
sheet = Image.new("L", ((w + PAD) * len(FACES), h + 14), 40)
d = ImageDraw.Draw(sheet)
for i, face in enumerate(FACES):
    img = Image.new("1", (w, h))
    draw_face(ImageDraw.Draw(img), w, h, face)
    x = i * (w + PAD)
    sheet.paste(img.convert("L"), (x, 0))
    d.text((x + 2, h + 2), face, fill=200)
sheet = sheet.resize((sheet.width * SCALE // 2, sheet.height * SCALE // 2), Image.NEAREST)
out = ROOT / "docs" / "faces.png"
sheet.save(out)
print(out)
