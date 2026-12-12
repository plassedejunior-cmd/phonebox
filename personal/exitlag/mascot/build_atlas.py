"""Builds mascot_forms.png, the mascot's atlas, from the green-screen sheets in source/.

    python build_atlas.py [--preview preview.png]

One column per form (6) and one row per pose, in this order: standing, power-up, hit, hurt; then a last row of the
knockout, base form only (KO below): falling to the knees, knocked out lying (two cells wide), getting up, resting
seated. Each pose of the first rows comes from one
row of a source sheet (ROWS below); the generator drew the sheets at slightly different scales, so each row has a
scale that brings the character's head to the size it has in formas.jpg (measured on the hood's width).

Every cell is CELL pixels; the character stands with its feet PAD pixels above the cell's bottom and the middle of
its lowest fifth (boots and shins) on the cell's middle, so changing pose does not move it. loja_prototype.html is
laid out for this cell and this order of rows.
"""
import argparse

import numpy as np
from PIL import Image

from cut_sheet import key, runs

CELL = (240, 400)
PAD = 6
COLS = 6
# pose -> (sheet, its rows of characters, the row to take, scale)
ROWS = [
    ('standing', 'source/formas.jpg', 2, 0, 1.0),
    ('power-up', 'source/formas.jpg', 2, 1, 1.0),
    ('hit', 'source/golpe.jpg', 1, 0, 0.94),
    ('hurt', 'source/golpe_ferido_v1.jpg', 2, 1, 1.0),
]
# the knockout sheet: its four poses in reading order, each with the cells it takes in the last row (first column,
# how many); drawn about a tenth larger than formas.jpg (hood 181 px against 163)
KO = ('source/nocaute.jpg', 0.90, [('fall', 0, 1), ('lying', 1, 2), ('up', 3, 1), ('rest', 4, 1)])


def row_sprites(path, rows, take):
    """The characters of one row of a sheet, as RGBA images cropped to them."""
    rgba = key(np.asarray(Image.open(path).convert('RGB')))
    solid = rgba[..., 3] > 128
    bands = runs(solid.sum(1) > 2, 40)
    if len(bands) != rows:
        raise SystemExit('%s: expected %d rows of characters, found %d' % (path, rows, len(bands)))
    y0, y1 = bands[take]
    cols = runs(solid[y0:y1].sum(0), 40)
    if len(cols) != COLS:
        raise SystemExit('%s: expected %d characters in row %d, found %d' % (path, COLS, take + 1, len(cols)))
    out = []
    for x0, x1 in cols:
        ys = np.where(solid[y0:y1, x0:x1].any(1))[0]
        out.append(Image.fromarray(rgba[y0 + ys[0]:y0 + ys[-1] + 1, x0:x1], 'RGBA'))
    return out


def sheet_sprites(path):
    """Every character of a sheet, in reading order, as RGBA images cropped to them."""
    rgba = key(np.asarray(Image.open(path).convert('RGB')))
    solid = rgba[..., 3] > 128
    out = []
    for y0, y1 in runs(solid.sum(1) > 2, 40):
        for x0, x1 in runs(solid[y0:y1].sum(0), 40):
            ys = np.where(solid[y0:y1, x0:x1].any(1))[0]
            xs = np.where(solid[y0:y1, x0:x1].any(0))[0]
            out.append(Image.fromarray(rgba[y0 + ys[0]:y0 + ys[-1] + 1, x0 + xs[0]:x0 + xs[-1] + 1], 'RGBA'))
    return out


def legs_middle(img):
    a = np.asarray(img)[..., 3] > 128
    low = a[len(a) - len(a) // 5:]
    xs = np.where(low.any(0))[0]
    return (xs[0] + xs[-1] + 1) / 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--preview')
    a = ap.parse_args()
    cw, ch = CELL
    atlas = Image.new('RGBA', (cw * COLS, ch * (len(ROWS) + 1)), (0, 0, 0, 0))
    for r, (pose, path, rows, take, scale) in enumerate(ROWS):
        for c, img in enumerate(row_sprites(path, rows, take)):
            if scale != 1.0:
                img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
            if img.width + 2 * PAD > cw or img.height + PAD > ch:
                raise SystemExit('%s, form %d: %d×%d does not fit a %d×%d cell' % (pose, c, img.width, img.height, cw, ch))
            x = c * cw + cw // 2 - int(round(legs_middle(img)))
            x = min(max(x, c * cw + PAD), c * cw + cw - PAD - img.width)
            atlas.alpha_composite(img, (x, r * ch + ch - PAD - img.height))
    path, scale, poses = KO
    found = sheet_sprites(path)
    if len(found) != len(poses):
        raise SystemExit('%s: expected %d poses, found %d' % (path, len(poses), len(found)))
    y = len(ROWS) * ch
    for img, (pose, col, span) in zip(found, poses):
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        w = cw * span
        if img.width + 2 * PAD > w or img.height + PAD > ch:
            raise SystemExit('knockout %s: %d×%d does not fit %d×%d' % (pose, img.width, img.height, w, ch))
        atlas.alpha_composite(img, (col * cw + (w - img.width) // 2, y + ch - PAD - img.height)) # centred: no legs to stand on
    atlas.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save('mascot_forms.png', optimize=True)
    if a.preview:
        bg = Image.new('RGBA', atlas.size, (17, 19, 23, 255))
        bg.alpha_composite(atlas)
        bg.convert('RGB').save(a.preview)
    print('mascot_forms.png: %d×%d cells of %d×%d' % (COLS, len(ROWS) + 1, cw, ch))


if __name__ == '__main__':
    main()
