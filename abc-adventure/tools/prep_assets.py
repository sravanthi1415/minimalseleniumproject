"""Chroma-key the raw green-screen sprites into trimmed RGBA cutouts.

Outputs assets/sprites/*.png plus a small JSON manifest with useful anchors
(hand centres, bottom centre) so the animation stage can pin objects to them.
"""
import json
import os
import numpy as np
from PIL import Image, ImageFilter

SRC = os.path.join(os.path.dirname(__file__), "..", "assets", "raw")
OUT = os.path.join(os.path.dirname(__file__), "..", "assets", "sprites")
os.makedirs(OUT, exist_ok=True)


def key_green(im):
    """Key only the backdrop that is connected to the border, so dark outlines and
    mouth/eye shadows inside the artwork survive."""
    import cv2

    a = np.asarray(im.convert("RGB")).astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    dom = g - np.maximum(r, b)
    bg = ((dom > 14) & (g > 70)).astype(np.uint8)
    n, lab = cv2.connectedComponents(bg, 8)
    border = np.zeros(n, bool)
    for row in (lab[0], lab[-1]):
        border[np.unique(row)] = True
    for col in (lab[:, 0], lab[:, -1]):
        border[np.unique(col)] = True
    border[0] = False
    bg = border[lab].astype(np.float32)
    bg = cv2.dilate(bg, np.ones((3, 3), np.uint8), iterations=2).astype(np.float32)
    bg = cv2.GaussianBlur(bg, (5, 5), 1.2)
    alpha = np.clip(1.0 - bg, 0.0, 1.0)
    alpha[alpha < 0.06] = 0.0
    # de-spill the green cast off the fringe pixels
    spill = np.clip((g - np.maximum(r, b)) / 80.0, 0, 1)[..., None]
    rgb = np.stack([r, g, b], -1)
    rgb = rgb * (1 - spill) + np.stack([r, (r + b) * 0.5, b], -1) * spill
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha * 255]).astype(np.uint8), "RGBA")


def trim(im, pad=2):
    bbox = im.split()[-1].getbbox()
    x0, y0, x1, y1 = bbox
    return im.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))


def soften(im):
    """Tiny feather so edges do not look cut out."""
    a = im.split()[-1].filter(ImageFilter.GaussianBlur(0.6))
    im = im.copy()
    im.putalpha(a)
    return im


def skin_clusters(im):
    """Return list of (bbox, area) for skin-toned connected blobs, biggest first."""
    import cv2

    a = np.asarray(im).astype(np.int16)
    r, g, b, al = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    skin = ((r > 120) & (r - g > 22) & (r - b > 30) & (g - b > -5) & (al > 200)).astype(np.uint8)
    skin = cv2.morphologyEx(skin, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(skin, 8)
    blobs = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area > 400:
            blobs.append((area, (int(x), int(y), int(x + w), int(y + h))))
    blobs.sort(reverse=True)
    return blobs


def main():
    manifest = {}
    specs = [
        ("boy.png", "boy"),
        ("girl.png", "girl"),
        ("apple.png", "apple"),
        ("apple_bitten.png", "apple_bitten"),
        ("ball.png", "ball"),
        ("letter-a.png", "letter_a"),
        ("letter-b.png", "letter_b"),
        ("bg.png", "bg"),
    ]
    for fname, stem in specs:
        im = Image.open(os.path.join(SRC, fname))
        if stem == "bg":
            im = im.convert("RGB")
            im.save(os.path.join(OUT, "bg.png"))
            manifest[stem] = {"size": im.size}
            print(stem, im.size)
            continue
        spr = soften(trim(key_green(im)))
        spr.save(os.path.join(OUT, f"{stem}.png"))
        entry = {
            "size": list(spr.size),
            "hand1": None,
            "hand2": None,
        }
        if stem in ("boy", "girl"):
            blobs = skin_clusters(spr)
            # hands = the two smallest big skin blobs in the upper 70%
            cands = [bb for _, bb in blobs[1:]] if len(blobs) > 1 else []
            cands = [bb for bb in cands if (bb[1] + bb[3]) / 2 < spr.height * 0.75]
            cands = sorted(cands, key=lambda bb: -(bb[2] - bb[0]))[:2]
            for i, bb in enumerate(sorted(cands, key=lambda bb: bb[0])):
                entry[f"hand{i+1}"] = [int((bb[0] + bb[2]) / 2), int((bb[1] + bb[3]) / 2)]
        manifest[stem] = entry
        print(stem, spr.size, entry.get("hand1"), entry.get("hand2"))

    with open(os.path.join(OUT, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)


if __name__ == "__main__":
    main()
