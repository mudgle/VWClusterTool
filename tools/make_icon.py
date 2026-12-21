#!/usr/bin/env python3
"""Generate the black/cyan VW Cluster Tool icon (requires Pillow)."""
import os
import sys

from PIL import Image, ImageDraw, ImageFont


SIZE = 256
BG = (10, 10, 11, 255)
CYAN = (76, 201, 240, 255)
WHITE = (232, 232, 234, 255)


def load_font(size):
    fonts = [
        r"C:\Windows\Fonts\bahnschrift.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    ]
    for path in fonts:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(root, "assets")
    os.makedirs(out_dir, exist_ok=True)
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((8, 8, SIZE - 8, SIZE - 8), radius=48,
                           fill=BG, outline=CYAN, width=10)
    font = load_font(124)
    text = "VW"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (SIZE - tw) / 2 - bbox[0]
    y = (SIZE - th) / 2 - bbox[1] - 10
    draw.text((x, y), text, font=font, fill=WHITE)
    draw.rounded_rectangle((86, 194, 170, 202), radius=4, fill=CYAN)
    png = os.path.join(out_dir, "vwcluster.png")
    ico = os.path.join(out_dir, "vwcluster.ico")
    img.save(png)
    img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                         (64, 64), (128, 128), (256, 256)])
    print(f"wrote {png}")
    print(f"wrote {ico}")


if __name__ == "__main__":
    sys.exit(main())
