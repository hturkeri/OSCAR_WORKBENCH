"""MiHAD simge paketinden uygulama logolarını üretir.
MiHAD: paketteki light/desktop logosu. OSCAR ve polyMesher: aynı logo + sağ alt köşede ayırt edici rozet.
Çıktı: out/<urun>/<urun>_<boyut>.png (16-256), <urun>.ico, <urun>.svg
"""
import io
import os
import re
import sys

import cairosvg
from PIL import Image

PACK = sys.argv[1] if len(sys.argv) > 1 else "MiHAD_Icons"
OUT = sys.argv[2] if len(sys.argv) > 2 else "out"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

base_svg = open(os.path.join(PACK, "app/light/desktop.svg"), encoding="utf-8").read()
base_inner = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", base_svg.strip())


def glyph_inner(name):
    s = open(os.path.join(PACK, f"svg/light/{name}.svg"), encoding="utf-8").read()
    inner = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", s.strip())
    inner = re.sub(r'stroke="#[0-9A-Fa-f]{6}"', 'stroke="#FFFFFF"', inner)
    return inner.replace('stroke-width="1.7"', 'stroke-width="2.6"')


BADGES = {
    # ürün: (rozet rengi, paketteki simge)
    "oscar": ("#F97316", "residuals"),
    "polymesher": ("#16A34A", "mesh"),
}


def svg(product, small):
    parts = [base_inner]
    if product in BADGES:
        color, glyph = BADGES[product]
        if small:  # 16-24 px: yalnız renkli rozet, iç simge okunmaz
            parts.append(f'<circle cx="47" cy="47" r="16" fill="{color}" stroke="#FFFFFF" stroke-width="4"/>')
        else:
            parts.append(f'<circle cx="47" cy="47" r="16" fill="{color}" stroke="#FFFFFF" stroke-width="3"/>')
            parts.append(f'<svg x="36" y="36" width="22" height="22" viewBox="0 0 24 24">{glyph_inner(glyph)}</svg>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
            + "".join(parts) + "</svg>")


def render(product, size):
    data = svg(product, size <= 24).encode()
    png = cairosvg.svg2png(bytestring=data, output_width=size * 4, output_height=size * 4)
    return Image.open(io.BytesIO(png)).convert("RGBA").resize((size, size), Image.LANCZOS)


for product in ("mihad", "oscar", "polymesher"):
    d = os.path.join(OUT, product)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f"{product}.svg"), "w", encoding="utf-8").write(svg(product, False))
    imgs = {s: render(product, s) for s in SIZES}
    for s, im in imgs.items():
        im.save(os.path.join(d, f"{product}_{s}.png"))
    imgs[256].save(os.path.join(d, f"{product}.ico"), format="ICO", sizes=[(s, s) for s in SIZES],
                   append_images=[imgs[s] for s in SIZES if s != 256])

# önizleme
prev = Image.new("RGBA", (900, 330), "#f3f3f3")
dark = Image.new("RGBA", (900, 80), "#202020")
prev.paste(dark, (0, 250))
for i, product in enumerate(("mihad", "oscar", "polymesher")):
    x0 = 20 + i * 300
    prev.alpha_composite(Image.open(os.path.join(OUT, product, f"{product}_128.png")), (x0, 10))
    x = x0
    for s in (16, 24, 32, 48, 64):
        im = Image.open(os.path.join(OUT, product, f"{product}_{s}.png"))
        prev.alpha_composite(im, (x, 160))
        prev.alpha_composite(im, (x, 262))
        x += s + 10
prev.save(os.path.join(OUT, "preview_logos.png"))
print("ok")
