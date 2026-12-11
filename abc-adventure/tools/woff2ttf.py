"""Convert the woff/woff2 webfonts into TTF so Pillow can use them."""
import glob
import os

from fontTools.ttLib import TTFont

HERE = os.path.dirname(__file__)
FONTS = os.path.join(HERE, "..", "assets", "fonts")
os.makedirs(FONTS, exist_ok=True)

for src in glob.glob(os.path.join(FONTS, "*.woff*")):
    ttf = src.rsplit(".", 1)[0] + ".ttf"
    if os.path.exists(ttf):
        continue
    f = TTFont(src, flavor=None)
    f.flavor = None
    f.save(ttf)
    print("wrote", os.path.basename(ttf))
