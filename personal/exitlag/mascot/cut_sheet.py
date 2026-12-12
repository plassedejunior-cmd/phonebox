"""Cut a green-screen sprite sheet of the mascot into an atlas with equal cells and no background.

    python cut_sheet.py <sheet.jpg|png> <out.png> [--cols 6] [--rows 2] [--cell 210 361] [--preview preview.png]

The generator does not keep a strict grid, so the characters are found by the green gaps between them, not by
dividing the image. Each one is placed in its cell with the feet on the cell's bottom margin and the legs' centre
on the cell's centre, so that swapping one cell for another does not make the character jump.

The green is removed by how much green exceeds red and blue; pixels half way (the outline's edge, blurred by JPEG)
become half transparent and have the green taken out of their colour. Prints the atlas's geometry as JSON.

Without --cell the cell is as small as the largest character allows, so it changes from one sheet to the next;
the shop prototype is laid out for 210×361, so pass that when cutting a sheet for it.
"""
import argparse
import json

import numpy as np
from PIL import Image

PAD = 6          # empty pixels around the largest character in a cell
KEY_LO = 24      # green excess at which a pixel starts to become transparent
KEY_HI = 96      # green excess at which it is fully background


def runs(values, minimum):
    """Stretches of consecutive indexes whose value is above zero, at least `minimum` long."""
    out, start = [], None
    for i, v in enumerate(values):
        if v > 0 and start is None:
            start = i
        if v <= 0 and start is not None:
            if i - start >= minimum:
                out.append((start, i))
            start = None
    if start is not None and len(values) - start >= minimum:
        out.append((start, len(values)))
    return out


def key(rgb):
    """RGBA with the green screen removed."""
    c = rgb.astype(np.float32)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    excess = g - np.maximum(r, b)
    alpha = np.clip((KEY_HI - excess) / (KEY_HI - KEY_LO), 0, 1)
    g = np.where(excess > 0, np.maximum(r, b), g)  # no green above the other two where it spilled
    out = np.dstack([r, g, b, alpha * 255])
    return np.clip(out, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('sheet')
    ap.add_argument('out')
    ap.add_argument('--cols', type=int, default=6)
    ap.add_argument('--rows', type=int, default=2)
    ap.add_argument('--cell', type=int, nargs=2, metavar=('W', 'H'), help='fixed cell size; fails if a character does not fit')
    ap.add_argument('--preview')
    a = ap.parse_args()

    rgba = key(np.asarray(Image.open(a.sheet).convert('RGB')))
    solid = rgba[..., 3] > 128
    bands = runs(solid.sum(1) > 2, 40)
    if len(bands) != a.rows:
        raise SystemExit('expected %d rows of characters, found %d' % (a.rows, len(bands)))

    sprites = []
    for y0, y1 in bands:
        cols = runs(solid[y0:y1].sum(0), 40)
        if len(cols) != a.cols:
            raise SystemExit('expected %d characters in a row, found %d' % (a.cols, len(cols)))
        for x0, x1 in cols:
            part = solid[y0:y1, x0:x1]
            ys = np.where(part.any(1))[0]
            top, bottom = y0 + ys[0], y0 + ys[-1] + 1
            legs = solid[bottom - (bottom - top) // 5:bottom, x0:x1]  # the lowest fifth: boots and shins
            xs = np.where(legs.any(0))[0]
            cx = x0 + (xs[0] + xs[-1] + 1) / 2.0
            sprites.append({'box': (x0, top, x1, bottom), 'cx': cx})

    half = max(max(s['cx'] - s['box'][0], s['box'][2] - s['cx']) for s in sprites)
    cw = int(np.ceil(half)) * 2 + PAD * 2
    ch = max(s['box'][3] - s['box'][1] for s in sprites) + PAD * 2
    if a.cell:
        if a.cell[0] < cw or a.cell[1] < ch:
            raise SystemExit('the characters need a cell of %d×%d, larger than --cell' % (cw, ch))
        cw, ch = a.cell
    atlas = np.zeros((ch * a.rows, cw * a.cols, 4), np.uint8)
    for i, s in enumerate(sprites):
        x0, top, x1, bottom = s['box']
        ox = (i % a.cols) * cw + cw // 2 - int(round(s['cx'] - x0))
        oy = (i // a.cols) * ch + ch - PAD - (bottom - top)
        atlas[oy:oy + bottom - top, ox:ox + x1 - x0] = rgba[top:bottom, x0:x1]
    # 256 colours with transparency: a third of the weight, and the JPEG's grain inside flat colours goes with it
    Image.fromarray(atlas, 'RGBA').quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(a.out, optimize=True)

    if a.preview:
        bg = Image.new('RGBA', (atlas.shape[1], atlas.shape[0]), (17, 19, 23, 255))
        bg.alpha_composite(Image.fromarray(atlas, 'RGBA'))
        bg.convert('RGB').save(a.preview)
    print(json.dumps({'cell': [int(cw), int(ch)], 'cols': a.cols, 'rows': a.rows, 'pad': PAD,
                      'heights': [int(s['box'][3] - s['box'][1]) for s in sprites]}))


if __name__ == '__main__':
    main()
