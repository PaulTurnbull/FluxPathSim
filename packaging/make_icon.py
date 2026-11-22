"""Draw the program icon (WP27): a stylised IPM cross-section, 4 poles of V magnets in a slotted stator.

    python packaging/make_icon.py

Writes ``fluxpathsim_gui/resources/fluxpathsim.png`` (256 px, window icon) and ``packaging/fluxpathsim.ico`` (16-256 px,
executable icon). Needs only Pillow (installed with Matplotlib). Re-run only to change the design; both files are
kept in the repository.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 1024                                   # drawn large, then downsampled (anti-aliasing)
STEEL, STEEL_DARK, AIR = (88, 98, 112, 255), (60, 68, 80, 255), (0, 0, 0, 0)
NORTH, SOUTH, COPPER = (214, 64, 52, 255), (42, 110, 214, 255), (214, 140, 60, 255)


def _poly(cx, cy, pts, ang):
    """Rotate pole-frame points by ang about the image centre (image y down)."""
    c, s = math.cos(ang), math.sin(ang)
    return [(cx + x * c - y * s, cy - (x * s + y * c)) for x, y in pts]


def draw(size: int = S) -> Image.Image:
    img = Image.new("RGBA", (size, size), AIR)
    d = ImageDraw.Draw(img)
    c = size / 2
    Ro, Ri, Rr, Rsh = 0.49 * size, 0.335 * size, 0.322 * size, 0.08 * size
    d.ellipse([c - Ro, c - Ro, c + Ro, c + Ro], fill=STEEL_DARK)
    Q = 24
    for k in range(Q):                     # slots with copper
        a = 2 * math.pi * (k + 0.5) / Q
        w1, w2 = 0.028 * size, 0.045 * size
        pts = [(-w1, Ri - 2), (w1, Ri - 2), (w2, 0.44 * size), (-w2, 0.44 * size)]
        d.polygon(_poly(c, c, [(y, x) for x, y in pts], a - math.pi / 2), fill=AIR)
        cu = [(-w1 * 1.05, Ri + 0.03 * size), (w1 * 1.05, Ri + 0.03 * size), (w2 * 0.92, 0.432 * size),
              (-w2 * 0.92, 0.432 * size)]
        d.polygon(_poly(c, c, [(y, x) for x, y in cu], a - math.pi / 2), fill=COPPER)
    d.ellipse([c - Rr, c - Rr, c + Rr, c + Rr], fill=STEEL)
    for k in range(4):                     # V magnets opening towards the air gap, alternate polarity
        a0 = k * math.pi / 2               # pole axis angle
        col = NORTH if k % 2 == 0 else SOUTH
        for side in (-1, 1):
            ang = math.radians(30)         # arm angle from the pole's tangential direction
            L, t = 0.135 * size, 0.045 * size
            ux, uy = side * math.cos(ang), math.sin(ang)     # along the arm (pole frame: x tangential, y radial)
            nx, ny = uy * side, -ux * side                   # across the arm, towards the pole centre line
            x0, y0 = side * 0.012 * size, 0.165 * size
            pts = [(x0, y0), (x0 + L * ux, y0 + L * uy), (x0 + L * ux + t * nx, y0 + L * uy + t * ny),
                   (x0 + t * nx, y0 + t * ny)]
            # pole frame (x tangential, y radial) -> image, pole axis at angle a0 from +x
            ca, sa = math.cos(a0), math.sin(a0)
            img_pts = [(c + y * ca - x * sa, c - (y * sa + x * ca)) for x, y in pts]
            d.polygon(img_pts, fill=col)
    d.ellipse([c - Rsh, c - Rsh, c + Rsh, c + Rsh], fill=STEEL_DARK)
    return img


def main() -> None:
    big = draw()
    png = ROOT / "fluxpathsim_gui" / "resources" / "fluxpathsim.png"
    png.parent.mkdir(parents=True, exist_ok=True)
    big.resize((256, 256), Image.LANCZOS).save(png)
    ico = ROOT / "packaging" / "fluxpathsim.ico"
    big.resize((256, 256), Image.LANCZOS).save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                                           (128, 128), (256, 256)])
    print(f"wrote {png} and {ico}")


if __name__ == "__main__":
    main()
