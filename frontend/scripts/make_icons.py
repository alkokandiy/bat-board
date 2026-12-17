"""Rasterise public/icons/bat.svg to the PNG sizes iOS and Android ask for.

Run from anywhere with the backend's interpreter, which already has Pillow:

    backend/.venv/bin/python frontend/scripts/make_icons.py

The SVG is the ONLY source. This script reads the shapes out of it rather
than holding a second copy of the geometry, because two copies of a drawing
drift the first time one of them is edited.

Why not an SVG renderer: ImageMagick's built-in one ignores half of SVG and
fills the whole tile with the first colour it finds, and nothing else on the
machine rasterises SVG. The mark is a rounded rectangle, an ellipse and a
polygon, which Pillow draws directly.
"""
import pathlib
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw

SVG = pathlib.Path(__file__).resolve().parents[1] / 'public' / 'icons' / 'bat.svg'
OUT = SVG.parent
NS = '{http://www.w3.org/2000/svg}'


def paint(draw, el, k):
    """One SVG shape onto a canvas, scaled by k. Returns False if unknown."""
    tag = el.tag.replace(NS, '')
    fill = el.get('fill')
    f = lambda name, default=0: float(el.get(name, default)) * k   # noqa: E731
    if tag == 'rect':
        x, y, w, h = f('x'), f('y'), f('width'), f('height')
        r = f('rx')
        box = [x, y, x + w - 1, y + h - 1]
        if r:
            draw.rounded_rectangle(box, radius=r, fill=fill)
        else:
            draw.rectangle(box, fill=fill)
    elif tag == 'ellipse':
        cx, cy, rx, ry = f('cx'), f('cy'), f('rx'), f('ry')
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill)
    elif tag == 'polygon':
        pts = [tuple(float(n) * k for n in p.split(','))
               for p in el.get('points').split()]
        draw.polygon(pts, fill=fill)
    else:
        return False
    return True


def mark(size, pad=0.0, plate_radius=None):
    # Drawn at 4x and shrunk: Pillow does not antialias its primitives, so
    # the wing scallops come out as stairs at 180px unless supersampled.
    root = ET.parse(SVG).getroot()
    view = float(root.get('viewBox').split()[2])
    S = size * 4
    k = S / view

    shapes = [el for el in root if el.tag.replace(NS, '') in
              ('rect', 'ellipse', 'polygon', 'circle')]
    plate, rest = shapes[0], shapes[1:]

    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    if plate_radius is not None:
        plate = ET.fromstring(ET.tostring(plate))
        plate.set('rx', str(plate_radius * view))
    paint(ImageDraw.Draw(im), plate, k)

    emblem = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(emblem)
    for el in rest:
        if not paint(d, el, k):
            raise SystemExit(f"{SVG.name} uses <{el.tag.replace(NS, '')}>, "
                             "which this script cannot draw. Add it here, or "
                             "keep the mark to rectangles, ellipses and "
                             "polygons — do NOT let the PNGs drift from it.")
    if pad:
        # A maskable icon is cropped to whatever shape a launcher likes, so
        # the mark has to survive the worst of those crops.
        inner = int(S * (1 - 2 * pad))
        small = emblem.resize((inner, inner), Image.LANCZOS)
        emblem = Image.new('RGBA', (S, S), (0, 0, 0, 0))
        emblem.paste(small, ((S - inner) // 2, (S - inner) // 2), small)
    im.alpha_composite(emblem)
    return im.resize((size, size), Image.LANCZOS)


def main():
    print(f'from {SVG.name}:')
    for name, size in (('apple-touch-icon.png', 180),
                       ('icon-192.png', 192),
                       ('icon-512.png', 512)):
        mark(size).save(OUT / name)
        print(f'  {name}')
    # Rounder plate as well: a maskable icon is never shown square.
    mark(512, pad=0.16, plate_radius=0.5).save(OUT / 'maskable-512.png')
    print('  maskable-512.png')


if __name__ == '__main__':
    sys.exit(main())
