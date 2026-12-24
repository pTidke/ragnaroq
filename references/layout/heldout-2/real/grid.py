"""Draw one page large with a ruler in points, to set frames by eye: grid.py PDF PAGE OUT [SCALE] [X0 TOP X1 BOTTOM]"""
import sys

import pypdfium2
from PIL import ImageDraw, ImageFont

path, number, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
scale = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
page = pypdfium2.PdfDocument(path)[number - 1]
image = page.render(scale=scale).to_pil().convert("RGB")
pen, font = ImageDraw.Draw(image), ImageFont.load_default(size=11)
w, h = page.get_size()
for x in range(0, int(w) + 1, 10):
    strong = x % 50 == 0
    pen.line((x * scale, 0, x * scale, image.height if strong else 5), fill="#9ec5ff" if strong else "#5a8fd8")
    if strong:
        pen.text((x * scale + 2, 2), str(x), fill="#0b57d0", font=font)
for y in range(0, int(h) + 1, 10):
    strong = y % 50 == 0
    pen.line((0, y * scale, image.width if strong else 5, y * scale), fill="#9ec5ff" if strong else "#5a8fd8")
    if strong:
        pen.text((2, y * scale + 1), str(y), fill="#0b57d0", font=font)
if len(sys.argv) > 8:
    x0, top, x1, bottom = (float(v) * scale for v in sys.argv[5:9])
    image = image.crop((int(x0), int(top), int(x1), int(bottom)))
image.save(out)
print(out, image.size, "page", w, h, "rotation", page.get_rotation())
