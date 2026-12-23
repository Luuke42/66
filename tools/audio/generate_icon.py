"""Generate a crisp 512x512 AAA-style Order 66 Jedi Temple emblem icon (assets/icon.png).

Uses Pillow inside Blender's Python 3.13 environment. No external downloads.
"""

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

OUT_PATH = Path(r"C:\Users\roese\Documents\Modding\order66\assets\icon.png")
SIZE = 512
CX, CY = SIZE // 2, SIZE // 2


def main() -> None:
    # Supersample 2x for razor-sharp anti-aliasing
    s = SIZE * 2
    cx, cy = s // 2, s // 2
    base = Image.new("RGBA", (s, s), (10, 13, 24, 255))

    # Radial midnight/ember background gradient
    bg_px = base.load()
    for y in range(s):
        dy = (y - cy) / (s * 0.5)
        for x in range(s):
            dx = (x - cx) / (s * 0.5)
            d = math.sqrt(dx * dx + dy * dy)
            vignette = max(0.0, 1.0 - d * 0.92)
            # Subtle warm amber horizon glow at bottom
            ember = max(0.0, (dy - 0.15)) * max(0.0, 1.0 - abs(dx) * 0.9) * 0.45
            r = int(min(255, 10 + 28 * vignette + 165 * ember))
            g = int(min(255, 14 + 34 * vignette + 70 * ember))
            b = int(min(255, 28 + 68 * vignette + 18 * ember))
            bg_px[x, y] = (r, g, b, 255)

    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)

    # Outer cyan/gold Temple ring
    gd.ellipse((78, 78, s - 78, s - 78), outline=(72, 168, 255, 190), width=18)
    gd.ellipse((116, 116, s - 116, s - 116), outline=(228, 178, 86, 210), width=8)

    # Stylized Jedi wing arcs (left & right symmetrical swept wings)
    for side in (-1, 1):
        pts = [
            (cx + side * 46, cy + 250),
            (cx + side * 128, cy + 178),
            (cx + side * 240, cy + 80),
            (cx + side * 316, cy - 30),
            (cx + side * 338, cy - 122),
            (cx + side * 270, cy - 42),
            (cx + side * 238, cy - 118),
            (cx + side * 182, cy - 14),
            (cx + side * 150, cy - 92),
            (cx + side * 112, cy + 32),
            (cx + side * 60, cy + 140),
        ]
        gd.polygon(pts, fill=(214, 170, 88, 235))

    # Central Jedi vertical lightsaber spire (blinding white core + blue halo)
    gd.rectangle((cx - 18, 130, cx + 18, 690), fill=(52, 152, 255, 240))
    gd.polygon([(cx - 18, 130), (cx, 84), (cx + 18, 130)], fill=(52, 152, 255, 240))

    # Soft bloom copy of glowing emblem
    bloom = glow.filter(ImageFilter.GaussianBlur(radius=24))
    comp = Image.alpha_composite(base, bloom)

    # Crisp foreground layer
    fg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)
    fd.ellipse((78, 78, s - 78, s - 78), outline=(105, 192, 255, 255), width=12)
    fd.ellipse((116, 116, s - 116, s - 116), outline=(238, 192, 102, 255), width=6)

    for side in (-1, 1):
        pts = [
            (cx + side * 46, cy + 250),
            (cx + side * 128, cy + 178),
            (cx + side * 240, cy + 80),
            (cx + side * 316, cy - 30),
            (cx + side * 338, cy - 122),
            (cx + side * 270, cy - 42),
            (cx + side * 238, cy - 118),
            (cx + side * 182, cy - 14),
            (cx + side * 150, cy - 92),
            (cx + side * 112, cy + 32),
            (cx + side * 60, cy + 140),
        ]
        fd.polygon(pts, fill=(228, 184, 96, 255))

    # White-hot blade core & ornate brushed-steel hilt crossguard
    fd.rectangle((cx - 9, 132, cx + 9, 686), fill=(242, 250, 255, 255))
    fd.polygon([(cx - 9, 132), (cx, 92), (cx + 9, 132)], fill=(242, 250, 255, 255))
    fd.rectangle((cx - 64, 678, cx + 64, 706), fill=(42, 48, 60, 255), outline=(228, 184, 96, 255), width=4)
    fd.rectangle((cx - 24, 706, cx + 24, 838), fill=(32, 36, 46, 255), outline=(180, 146, 82, 255), width=3)
    for gy in range(724, 828, 22):
        fd.rectangle((cx - 24, gy, cx + 24, gy + 9), fill=(16, 18, 24, 255))

    # subtle bevelled "66" cornerless framing ticks at top
    fd.polygon([(cx - 56, 62), (cx + 56, 62), (cx + 38, 86), (cx - 38, 86)], fill=(228, 184, 96, 255))

    comp = Image.alpha_composite(comp, fg)
    comp = Image.alpha_composite(comp, glow.filter(ImageFilter.GaussianBlur(radius=8)))
    final = comp.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    final.save(OUT_PATH, "PNG")
    print(f"[ICON] Saved {OUT_PATH} ({final.size[0]}x{final.size[1]})")


if __name__ == "__main__":
    main()
