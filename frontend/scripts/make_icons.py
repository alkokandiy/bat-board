"""Rasterise public/icons/bat.svg to the PNG sizes iOS and Android ask for.

Run from the repo root with the backend's interpreter, which already has
Pillow:

    backend/.venv/bin/python frontend/scripts/make_icons.py

The SVG is the ONLY source. This script reads the shapes out of it rather
than holding a second copy of the geometry, because two copies of a drawing
drift the first time one of them is edited — and the drawing already drifted
twice while it was being made.

Why not an SVG renderer: ImageMagick's built-in one ignores `mask` and
`clipPath` and fills the whole tile yellow, and nothing else on the machine
rasterises SVG. These shapes are circles, ellipses and a triangle, so Pillow
draws them directly.
"""
import pathlib
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw

SVG = pathlib.Path(__file__).resolve().parents[1] / 'public' / 'icons' / 'bat.svg'
OUT = SVG.parent
NS = '{http://www.w3.org/2000/svg}'


def shapes(group, scale):
    """Every shape in one <g>, as a function that paints it onto a mask."""
    for el in group:
        tag = el.tag.replace(NS, '')
        f = lambda v: float(v) * scale                      # noqa: E731
        if tag == 'ellipse':
            cx, cy = f(el.get('cx')), f(el.get('cy'))
            rx, ry = f(el.get('rx')), f(el.get('ry'))
            yield lambda d, b=(cx - rx, cy - ry, cx + rx, cy + ry): d.ellipse(b, fill=255)
        elif tag == 'circle':
            cx, cy, r = f(el.get('cx')), f(el.get('cy')), f(el.get('r'))
            yield lambda d, b=(cx - r, cy - r, cx + r, cy + r): d.ellipse(b, fill=255)
        elif tag == 'polygon':
            pts = [tuple(f(n) for n in p.split(',')) for p in el.get('points').split()]
            yield lambda d, p=pts: d.polygon(p, fill=255)
        elif tag == 'rect':
            x, y = f(el.get('x', 0)), f(el.get('y', 0))
            w, h = f(el.get('width')), f(el.get('height'))
            yield lambda d, b=(x, y, x + w, y + h): d.rectangle(b, fill=255)


def half_mask(S, root, view):
    """The left wing: the additive shapes, less the subtractive ones."""
    groups = root.find(f'{NS}defs/{NS}mask').findall(f'{NS}g')
    add, cut = (Image.new('L', (S, S), 0) for _ in range(2))
    for group, canvas in zip(groups, (add, cut)):
        d = ImageDraw.Draw(canvas)
        for paint in shapes(group, S / view):
            paint(d)
    m = ImageChops.subtract(add, cut)
    # Mirrored, never drawn twice: one half reflected cannot be asymmetric.
    left = m.crop((0, 0, S // 2, S))
    out = Image.new('L', (S, S), 0)
    out.paste(left, (0, 0))
    out.paste(left.transpose(Image.FLIP_LEFT_RIGHT), (S // 2, 0))
    return out


def mark(root, view, bg, ink, radius, size, pad=0.0):
    # Drawn at 4x and shrunk: Pillow does not antialias its primitives, so
    # the scallops come out as stairs at 180px unless they are supersampled.
    S = size * 4
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, S - 1, S - 1],
                                         radius=int(S * radius), fill=bg)
    glyph = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    glyph.paste(Image.new('RGBA', (S, S), ink), (0, 0), half_mask(S, root, view))
    if pad:
        # A maskable icon is cropped to whatever shape the launcher likes,
        # so the mark has to sit inside the circle that survives every crop.
        inner = int(S * (1 - 2 * pad))
        small = glyph.resize((inner, inner), Image.LANCZOS)
        glyph = Image.new('RGBA', (S, S), (0, 0, 0, 0))
        glyph.paste(small, ((S - inner) // 2, (S - inner) // 2), small)
    im.alpha_composite(glyph)
    return im.resize((size, size), Image.LANCZOS)


def main():
    root = ET.parse(SVG).getroot()
    view = float(root.get('viewBox').split()[2])
    plate = root.find(f'{NS}rect')
    bg = plate.get('fill')
    radius = float(plate.get('rx')) / view
    ink = root.find(f'{NS}defs/{NS}g/{NS}rect').get('fill')

    def draw(name, size, **kw):
        mark(root, view, bg, ink, radius, size, **kw).save(OUT / name)
        print(f'  {name}')

    print(f'from {SVG.name}:')
    draw('apple-touch-icon.png', 180)
    draw('icon-192.png', 192)
    draw('icon-512.png', 512)
    # Rounder plate as well: a maskable icon is never shown square.
    mark(root, view, bg, ink, 0.5, 512, pad=0.16).save(OUT / 'maskable-512.png')
    print('  maskable-512.png')


if __name__ == '__main__':
    sys.exit(main())
