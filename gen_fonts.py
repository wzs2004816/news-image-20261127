#!/usr/bin/env python3
"""Build-time font atlas generator for the news-image-20261127 entry.

Renders glyphs from the system DejaVu fonts with PIL (build time only;
the grader never runs this file) and packs them into font.bin, a simple
binary atlas that main.py reads as data.

Atlas format (all integers little-endian):
    magic      4 bytes  b"FAT1"
    u32        glyph count
    per glyph:
        u32    codepoint
        u8     pixel size
        u8     bold flag (0/1)
        u8     bitmap width
        u8     bitmap height
        i8     x offset (left bearing relative to pen)
        i8     y offset (top bearing relative to baseline)
        u8     advance width
        w*h bytes of 8-bit grayscale coverage (0 = transparent)
"""
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

SIZES = [11, 13, 15, 17, 20, 24, 30, 38]

EXTRA = "€—–·''""«»×÷↑↓→←•…−°§"
CHARS = "".join(chr(c) for c in range(32, 127)) + EXTRA


def render_glyph(font, ch):
    """Render one glyph; return (w, h, xoff, yoff, advance, pixels)."""
    # Advance width from the font's length metric.
    adv = font.getlength(ch)
    # Render big enough to capture the ink box, then crop.
    img = Image.new("L", (96, 96), 0)
    d = ImageDraw.Draw(img)
    d.text((8, 8), ch, font=font, fill=255)
    bbox = img.getbbox()
    if bbox is None:
        return (0, 0, 0, 0, int(round(adv)), b"")
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    px = img.crop(bbox).tobytes()
    # PIL's text origin (8,8) is the top of the em box; the baseline sits
    # at 8 + font.getmetrics()[0] (ascent). yoff = top of ink - baseline.
    # bbox coords are in the 96x96 image's own frame, so y0 is already
    # the ink top in that frame; x0 is offset from the pen x=8.
    ascent, _descent = font.getmetrics()
    baseline = 8 + ascent
    yoff = y0 - baseline
    xoff = x0 - 8
    return (w, h, xoff, yoff, int(round(adv)), px)


def main():
    out = bytearray()
    glyphs = []
    for size in SIZES:
        for bold, path in ((0, REGULAR), (1, BOLD)):
            font = ImageFont.truetype(path, size)
            for ch in CHARS:
                cp = ord(ch)
                w, h, xoff, yoff, adv, px = render_glyph(font, ch)
                if w > 255 or h > 255 or adv > 255:
                    print(f"skip oversized glyph U+{cp:04X} size {size}", file=sys.stderr)
                    continue
                glyphs.append((cp, size, bold, w, h, xoff, yoff, adv, px))
    out += b"FAT1"
    out += struct.pack("<I", len(glyphs))
    # per-size metrics: (size, ascent, descent) so the reader can place
    # baselines from a top-of-line-box y.
    for size in SIZES:
        font = ImageFont.truetype(REGULAR, size)
        asc, desc = font.getmetrics()
        out += struct.pack("<BBB", size, asc, desc)
    for cp, size, bold, w, h, xoff, yoff, adv, px in glyphs:
        out += struct.pack("<IBBBBbbB", cp, size, bold, w, h, xoff, yoff, adv)
        out += px
    with open("font.bin", "wb") as fh:
        fh.write(bytes(out))
    print(f"wrote font.bin: {len(glyphs)} glyphs, {len(out)} bytes")


if __name__ == "__main__":
    main()
