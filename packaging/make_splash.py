"""Draw the start-up image the Windows executable shows before Python starts (WP43, reviewer issue 1).

    python packaging/make_splash.py

Writes ``packaging/splash.png`` (480 x 270), used by ``FluxPathSim.spec`` as PyInstaller's bootloader splash; the Qt
splash with the status line replaces it a moment later (``fluxpathsim_gui/splash.py``). Needs only Pillow. Re-run
only to change the design; the file is kept in the repository.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 480, 270
BG, EDGE, INK, INK2 = (251, 250, 247), (216, 213, 205), (31, 31, 30), (74, 74, 72)


def _font(size: int, bold: bool = False):
    names = (["DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"] if bold
             else ["DejaVuSans.ttf", "arial.ttf", "Arial.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    try:
        import matplotlib
        f = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
        return ImageFont.truetype(str(f), size)
    except Exception:
        return ImageFont.load_default()


def draw() -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, H - 1], outline=EDGE)
    icon = ROOT / "fluxpathsim_gui" / "resources" / "fluxpathsim.png"
    if icon.is_file():
        ic = Image.open(icon).convert("RGBA").resize((104, 104), Image.LANCZOS)
        img.paste(ic, (28, 30), ic)
    d.text((152, 44), "FluxPathSim", fill=INK, font=_font(30, True))
    d.text((154, 90), "Permanent-magnet motor design aid", fill=INK2, font=_font(14))
    d.text((154, 112), "fluxpathsim.com", fill=INK2, font=_font(14))
    d.text((28, 222), "Starting...", fill=(31, 111, 74), font=_font(14))
    return img


if __name__ == "__main__":
    out = ROOT / "packaging" / "splash.png"
    draw().save(out)
    print(f"Wrote {out}")
