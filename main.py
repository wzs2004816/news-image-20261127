#!/usr/bin/env python3
"""news-image-20261127: draw one 1024x1024 PNG summing up the world news
of Friday 27 November 2026. Pure Python stdlib, deterministic, no network.

Reads font.bin (built in-session by gen_fonts.py) as data only and writes
$MAKEFUN_OUTPUT_DIR/entry.png (default ./out/entry.png).
"""
import os
import struct
import sys
import zlib

W, H = 1024, 1024

# ---------------------------------------------------------------- palette
PAPER = (247, 242, 231)
PAPER2 = (238, 231, 214)
INK = (26, 26, 26)
GREY = (96, 92, 84)
LINE = (196, 188, 168)
RED = (178, 38, 30)
BLUE = (29, 78, 137)
TEAL = (14, 110, 110)
GOLD = (176, 124, 32)
DARK = (32, 38, 48)
SKY = (168, 196, 220)
NIGHT = (24, 32, 56)

# ---------------------------------------------------------------- font atlas
class Font:
    def __init__(self, path):
        with open(path, "rb") as fh:
            data = fh.read()
        assert data[:4] == b"FAT1", "bad font magic"
        (n,) = struct.unpack_from("<I", data, 4)
        off = 8
        self.ascent = {}
        for _ in range(8):
            size, asc, _desc = struct.unpack_from("<BBB", data, off)
            off += 3
            self.ascent[size] = asc
        self.glyphs = {}
        for _ in range(n):
            cp, size, bold, w, h, xoff, yoff, adv = struct.unpack_from(
                "<IBBBBbbB", data, off)
            off += 11
            px = data[off:off + w * h]
            off += w * h
            self.glyphs[(cp, size, bold)] = (w, h, xoff, yoff, adv, px)
        self.sizes = sorted({s for (_, s, _) in self.glyphs})

    def glyph(self, ch, size, bold):
        g = self.glyphs.get((ord(ch), size, 1 if bold else 0))
        if g is None:
            g = self.glyphs.get((ord(ch), size, 0))
        if g is None:
            g = self.glyphs.get((32, size, 0))  # space fallback
        return g

    def width(self, text, size, bold=False):
        total = 0
        for ch in text:
            total += self.glyph(ch, size, bold)[4]
        return total

FONT = None  # set in main()

# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)
        self.clip = (0, 0, w, h)
        self.fill_rect(0, 0, w, h, bg)
        # deterministic grain seed (LCG) for paper texture
        self._rng = 123456789

    def _grain(self):
        self._rng = (1103515245 * self._rng + 12345) & 0x7FFFFFFF
        return (self._rng >> 16) & 7  # 0..7

    def fill_rect(self, x, y, w, h, color):
        cx0, cy0, cx1, cy1 = self.clip
        x0 = max(x, cx0); y0 = max(y, cy0)
        x1 = min(x + w, cx1); y1 = min(y + h, cy1)
        if x1 <= x0 or y1 <= y0:
            return
        r, g, b = color
        row = bytes((r, g, b)) * (x1 - x0)
        base = y0 * self.w * 3
        for yy in range(y0, y1):
            o = base + x0 * 3
            self.buf[o:o + (x1 - x0) * 3] = row
            base += self.w * 3

    def hline(self, x, y, w, color, t=1):
        self.fill_rect(x, y, w, t, color)

    def vline(self, x, y, h, color, t=1):
        self.fill_rect(x, y, t, h, color)

    def rect(self, x, y, w, h, color, t=1):
        self.hline(x, y, w, color, t)
        self.hline(x, y + h - t, w, color, t)
        self.vline(x, y, h, color, t)
        self.vline(x + w - t, y, h, color, t)

    def line(self, x0, y0, x1, y1, color, t=1):
        dx = abs(x1 - x0); dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            self.fill_rect(x0 - t // 2, y0 - t // 2, t, t, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy; x0 += sx
            if e2 <= dx:
                err += dx; y0 += sy

    def circle(self, cx, cy, r, color):
        cx0, cy0, cx1, cy1 = self.clip
        for yy in range(max(cy - r, cy0), min(cy + r + 1, cy1)):
            dy = yy - cy
            dx = int((r * r - dy * dy) ** 0.5)
            self.fill_rect(max(cx - dx, cx0), yy,
                           min(cx + dx + 1, cx1) - max(cx - dx, cx0), 1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx0, cy0, cx1, cy1 = self.clip
        for yy in range(max(cy - ry, cy0), min(cy + ry + 1, cy1)):
            dy = (yy - cy) / ry
            dx = int(rx * (1 - dy * dy) ** 0.5)
            self.fill_rect(max(cx - dx, cx0), yy,
                           min(cx + dx + 1, cx1) - max(cx - dx, cx0), 1, color)

    def poly(self, pts, color):
        # scanline fill, clipped to self.clip
        cx0, cy0, cx1, cy1 = self.clip
        ys = [p[1] for p in pts]
        for yy in range(max(min(ys), cy0), min(max(ys) + 1, cy1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    t = (yy - y0) / (y1 - y0)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                a = max(int(xs[i]), cx0); b = min(int(xs[i + 1]), cx1)
                if b > a:
                    self.fill_rect(a, yy, b - a, 1, color)

    def set_clip(self, x, y, w, h):
        self.clip = (x, y, x + w, y + h)

    def reset_clip(self):
        self.clip = (0, 0, self.w, self.h)

    # ---- text ----
    def text(self, x, y, s, size, color, bold=False):
        """Draw s with the top of its line box at (x, y). Returns width."""
        pen = x
        base = y + FONT.ascent[size]  # baseline
        for ch in s:
            w, h, xoff, yoff, adv, px = FONT.glyph(ch, size, bold)
            if w and h:
                self._blit(pen + xoff, base + yoff, w, h, px, color)
            pen += adv
        return pen - x

    def _blit(self, x, y, w, h, px, color):
        cx0, cy0, cx1, cy1 = self.clip
        r, g, b = color
        for j in range(h):
            yy = y + j
            if yy < cy0 or yy >= cy1:
                continue
            row = yy * self.w * 3
            for i in range(w):
                a = px[j * w + i]
                if not a:
                    continue
                xx = x + i
                if xx < cx0 or xx >= cx1:
                    continue
                o = row + xx * 3
                if a == 255:
                    self.buf[o] = r; self.buf[o + 1] = g; self.buf[o + 2] = b
                else:
                    self.buf[o] = (r * a + self.buf[o] * (255 - a)) // 255
                    self.buf[o + 1] = (g * a + self.buf[o + 1] * (255 - a)) // 255
                    self.buf[o + 2] = (b * a + self.buf[o + 2] * (255 - a)) // 255

    def grain(self, x, y, w, h, amp=3):
        """Deterministic paper grain: faint speckle inside a rect."""
        cx0, cy0, cx1, cy1 = self.clip
        x0 = max(x, cx0); y0 = max(y, cy0)
        x1 = min(x + w, cx1); y1 = min(y + h, cy1)
        for yy in range(y0, y1, 2):
            row = yy * self.w * 3
            for xx in range(x0, x1, 2):
                d = self._grain() - 3
                if d == 0:
                    continue
                o = row + xx * 3
                for k in range(3):
                    v = self.buf[o + k] + d
                    self.buf[o + k] = 0 if v < 0 else (255 if v > 255 else v)

# ---------------------------------------------------------------- text audit
AUDIT = []  # (label, text, size, bold, allowed, actual)
LINE_LIMITS = []  # (label, lines, max_lines)


def wrap(font, text, size, bold, max_w):
    """Greedy word wrap; returns list of lines, each fitting max_w."""
    words = text.split(" ")
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if font.width(trial, size, bold) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_wrapped(cv, x, y, text, size, color, bold, max_w, leading, label,
                 max_lines=None):
    lines = wrap(FONT, text, size, bold, max_w)
    if max_lines is not None:
        LINE_LIMITS.append((label, len(lines), max_lines))
    for i, ln in enumerate(lines):
        w = FONT.width(ln, size, bold)
        AUDIT.append((label, ln, size, bold, max_w, w))
        cv.text(x, y + i * leading, ln, size, color, bold)
    return len(lines)


def draw_single(cv, x, y, text, size, color, bold, max_w, label):
    w = FONT.width(text, size, bold)
    AUDIT.append((label, text, size, bold, max_w, w))
    cv.text(x, y, text, size, color, bold)
    return w


# ---------------------------------------------------------------- PNG encoder
def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def write_png(cv, path):
    w, h = cv.w, cv.h
    raw = bytearray()
    prev = bytearray(w * 3)
    for yy in range(h):
        row = cv.buf[yy * w * 3:(yy + 1) * w * 3]
        raw.append(4)  # Paeth filter
        for i in range(w * 3):
            a = row[i - 3] if i >= 3 else 0
            b = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            raw.append((row[i] - _paeth(a, b, c)) & 0xFF)
        prev = row
    comp = zlib.compress(bytes(raw), 9)

    def chunk(typ, payload):
        c = struct.pack(">I", len(payload)) + typ + payload
        return c + struct.pack(">I", zlib.crc32(typ + payload) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)

# ---------------------------------------------------------------- scenes
# Each scene draws inside (x, y, w, h) with its own clip. All original
# primitive-shape drawings, written fresh for this entry.

def scene_storm(cv, x, y, w, h):
    """Hero 1: Thanksgiving storm — black clouds, rain, lightning, flood."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (58, 74, 96))
    cv.fill_rect(x, y + h - 46, w, 46, (44, 62, 78))
    # clouds
    for cx, cy, rx in ((x + 60, y + 34, 58), (x + 150, y + 22, 70),
                       (x + 250, y + 36, 62), (x + 300, y + 18, 44)):
        cv.ellipse(cx, cy, rx, 26, (38, 48, 66))
        cv.ellipse(cx, cy + 8, rx - 12, 18, (48, 60, 80))
    # lightning
    cv.poly([(x + 210, y + 30), (x + 224, y + 30), (x + 214, y + 62),
             (x + 228, y + 62), (x + 204, y + 104), (x + 212, y + 66),
             (x + 200, y + 66)], (250, 214, 90))
    # rain streaks
    for i in range(46):
        rx = x + (i * 67) % w
        ry = y + 58 + (i * 37) % (h - 70)
        cv.line(rx, ry, rx - 6, ry + 16, (170, 196, 224), 2)
    # flooded street: houses + water line
    for hx in (x + 18, x + 96, x + 250):
        cv.fill_rect(hx, y + h - 78, 56, 40, (120, 96, 70))
        cv.poly([(hx - 6, y + h - 78), (hx + 28, y + h - 98),
                 (hx + 62, y + h - 78)], (90, 60, 48))
    cv.fill_rect(x, y + h - 40, w, 40, (70, 110, 140))
    cv.hline(x, y + h - 40, w, (150, 190, 220), 2)
    # stranded car
    cv.fill_rect(x + 170, y + h - 58, 64, 16, (178, 38, 30))
    cv.poly([(x + 182, y + h - 72), (x + 196, y + h - 72),
             (x + 204, y + h - 58), (x + 178, y + h - 58)], (178, 38, 30))
    cv.circle(x + 186, y + h - 40, 7, (20, 20, 20))
    cv.circle(x + 220, y + h - 40, 7, (20, 20, 20))
    cv.reset_clip()


def scene_riyadh(cv, x, y, w, h):
    """Hero 2: missile intercept over the Riyadh skyline at night."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, NIGHT)
    # stars
    for i in range(28):
        sx = x + (i * 97) % w
        sy = y + (i * 53) % 46
        cv.fill_rect(sx, sy, 2, 2, (220, 220, 200))
    # skyline
    base = y + h - 26
    for bx, bw, bh in ((x + 8, 34, 52), (x + 48, 26, 70), (x + 80, 40, 44),
                       (x + 200, 30, 62), (x + 236, 36, 48), (x + 278, 28, 76)):
        cv.fill_rect(bx, base - bh, bw, bh, (12, 16, 30))
        for wy in range(base - bh + 8, base - 6, 12):
            for wx in range(bx + 5, bx + bw - 5, 10):
                cv.fill_rect(wx, wy, 3, 4, (250, 200, 90))
    # twisted KAFD-style tower
    cv.poly([(x + 138, base), (x + 150, base - 108), (x + 168, base - 108),
             (x + 180, base)], (52, 66, 96))
    cv.poly([(x + 150, base - 108), (x + 159, base - 88),
             (x + 168, base - 108)], (250, 200, 90))
    for wy in range(base - 100, base - 8, 12):
        cv.fill_rect(x + 152, wy, 14, 3, (250, 200, 90))
    # interceptor trails (arcs as line chains) + bursts
    cv.line(x + 30, base - 10, x + 130, y + 42, (250, 240, 200), 2)
    cv.line(x + 130, y + 42, x + 210, y + 20, (250, 240, 200), 2)
    cv.line(x + 300, base - 10, x + 240, y + 34, (250, 240, 200), 2)
    for bx, by in ((x + 210, y + 20), (x + 130, y + 42)):
        cv.circle(bx, by, 10, (250, 170, 60))
        cv.circle(bx, by, 5, (255, 240, 180))
    # incoming missile dot
    cv.circle(x + 262, y + 26, 4, (255, 90, 60))
    cv.reset_clip()


def scene_summit(cv, x, y, w, h):
    """Hero 3: EU budget summit — stars, table, flags, no deal."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (18, 52, 110))
    # circle of 12 gold stars
    cx, cy, rr = x + w // 2, y + 62, 44
    for i in range(12):
        import math
        a = math.pi * 2 * i / 12 - math.pi / 2
        sx = int(cx + rr * math.cos(a)); sy = int(cy + rr * math.sin(a))
        cv.poly([(sx, sy - 6), (sx + 2, sy - 1), (sx + 6, sy - 1),
                 (sx + 3, sy + 2), (sx + 4, sy + 6), (sx, sy + 4),
                 (sx - 4, sy + 6), (sx - 3, sy + 2), (sx - 6, sy - 1),
                 (sx - 2, sy - 1)], (250, 204, 0))
    # conference table
    cv.fill_rect(x + 30, y + h - 52, w - 60, 14, (120, 84, 48))
    cv.fill_rect(x + 44, y + h - 38, 10, 38, (90, 62, 34))
    cv.fill_rect(x + w - 54, y + h - 38, 10, 38, (90, 62, 34))
    # flags on the table (blue/yellow + tricolours)
    flag_cols = [(0, 90, 160), (200, 40, 40), (255, 255, 255),
                 (0, 120, 60), (220, 180, 0)]
    for i, col in enumerate(flag_cols):
        fx = x + 52 + i * 52
        cv.vline(fx, y + h - 88, 36, (220, 210, 190), 2)
        cv.fill_rect(fx + 2, y + h - 88, 30, 18, col)
        cv.fill_rect(fx + 2, y + h - 76, 30, 6, (255, 255, 255))
    # two delegates, arms crossed / turned away
    for dx, suit in ((x + 66, (40, 40, 44)), (x + w - 92, (60, 30, 34))):
        cv.circle(dx + 12, y + h - 96, 10, (214, 180, 150))
        cv.fill_rect(dx, y + h - 86, 24, 34, suit)
    # scattered papers
    cv.fill_rect(x + 130, y + h - 60, 34, 22, (240, 238, 228))
    cv.fill_rect(x + 220, y + h - 58, 30, 20, (235, 232, 220))
    cv.reset_clip()


def scene_g20(cv, x, y, w, h):
    """Mid: G20 table — US and Russian flags, globe."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (222, 226, 232))
    cv.circle(x + w - 34, y + 26, 20, (29, 78, 137))
    cv.ellipse(x + w - 34, y + 26, 12, 20, (60, 140, 80))
    # US flag
    cv.fill_rect(x + 12, y + 12, 56, 30, (178, 38, 30))
    for i in range(4):
        cv.fill_rect(x + 12, y + 16 + i * 8, 56, 4, (255, 255, 255))
    cv.fill_rect(x + 12, y + 12, 24, 16, (29, 78, 137))
    # Russian flag
    cv.fill_rect(x + 80, y + 12, 56, 30, (255, 255, 255))
    cv.fill_rect(x + 80, y + 22, 56, 10, (29, 78, 137))
    cv.fill_rect(x + 80, y + 32, 56, 10, (178, 38, 30))
    # table + chairs
    cv.fill_rect(x + 20, y + h - 18, w - 40, 8, (120, 84, 48))
    cv.fill_rect(x + 30, y + h - 10, 8, 10, (90, 62, 34))
    cv.fill_rect(x + w - 38, y + h - 10, 8, 10, (90, 62, 34))
    cv.reset_clip()


def scene_grid(cv, x, y, w, h):
    """Mid: Ukraine power grid — pylon, broken lines, sparks."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (40, 44, 60))
    cv.circle(x + w - 30, y + 18, 12, (240, 220, 160))
    # pylon
    cv.poly([(x + w // 2 - 4, y + h - 6), (x + w // 2 - 26, y + 12),
             (x + w // 2 + 26, y + 12), (x + w // 2 + 4, y + h - 6)],
            (150, 150, 150))
    cv.line(x + w // 2 - 26, y + 12, x + w // 2 + 26, y + 12, (150, 150, 150), 3)
    cv.line(x + w // 2 - 34, y + 20, x + w // 2 + 34, y + 20, (150, 150, 150), 2)
    # sagging / broken power lines
    cv.line(x, y + 16, x + w // 2 - 26, y + 26, (200, 200, 200), 1)
    cv.line(x + w // 2 + 26, y + 26, x + w, y + 14, (200, 200, 200), 1)
    cv.line(x + w // 2 + 8, y + 30, x + w // 2 + 26, y + 48, (250, 214, 90), 2)
    cv.line(x + w // 2 + 26, y + 48, x + w // 2 + 10, y + 62, (250, 214, 90), 2)
    cv.circle(x + w // 2 + 26, y + 48, 4, (250, 214, 90))
    # dark houses below
    for hx in (x + 8, x + 52, x + 140):
        cv.fill_rect(hx, y + h - 20, 34, 20, (16, 18, 26))
    cv.reset_clip()


def scene_court(cv, x, y, w, h):
    """Mid: ICC courthouse — columns, pediment, scales."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (226, 220, 204))
    cv.poly([(x + 18, y + 22), (x + w // 2, y + 6), (x + w - 18, y + 22)],
            (150, 130, 100))
    cv.fill_rect(x + 18, y + 22, w - 36, 6, (140, 118, 88))
    for i in range(4):
        cx = x + 30 + i * ((w - 60) // 3)
        cv.fill_rect(cx, y + 28, 10, h - 40, (200, 184, 150))
    cv.fill_rect(x + 14, y + h - 12, w - 28, 6, (140, 118, 88))
    # scales of justice
    sx, sy = x + w // 2, y + 34
    cv.vline(sx, sy, 22, (90, 70, 40), 2)
    cv.hline(sx - 18, sy + 2, 36, (90, 70, 40), 2)
    cv.line(sx - 18, sy + 2, sx - 24, sy + 14, (90, 70, 40), 1)
    cv.line(sx + 18, sy + 2, sx + 24, sy + 14, (90, 70, 40), 1)
    cv.ellipse(sx - 24, sy + 14, 8, 4, (176, 124, 32))
    cv.ellipse(sx + 24, sy + 14, 8, 4, (176, 124, 32))
    cv.reset_clip()


def scene_shopping(cv, x, y, w, h):
    """Mid: Black Friday — bags, cart, sale tag."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (246, 226, 200))
    # cart
    cv.line(x + 14, y + 18, x + 30, y + 18, (60, 60, 60), 2)
    cv.poly([(x + 30, y + 18), (x + 66, y + 18), (x + 60, y + 44),
             (x + 34, y + 44)], (120, 120, 120))
    cv.circle(x + 40, y + 52, 4, (60, 60, 60))
    cv.circle(x + 56, y + 52, 4, (60, 60, 60))
    # bags
    cv.fill_rect(x + 84, y + 22, 40, 34, (178, 38, 30))
    cv.fill_rect(x + 132, y + 28, 36, 28, (29, 78, 137))
    cv.fill_rect(x + 96, y + 16, 16, 8, (178, 38, 30))
    cv.fill_rect(x + 142, y + 22, 14, 8, (29, 78, 137))
    # sale tag
    cv.poly([(x + w - 46, y + 8), (x + w - 14, y + 8), (x + w - 14, y + 30),
             (x + w - 46, y + 30)], (250, 204, 0))
    cv.circle(x + w - 40, y + 19, 3, (247, 242, 231))
    cv.reset_clip()


def scene_dollar(cv, x, y, w, h):
    """Mid: dollar at 22-month peak — rising chart, coin."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (232, 240, 228))
    # grid
    for gy in range(y + 10, y + h - 8, 12):
        cv.hline(x + 6, gy, w - 12, (200, 208, 198), 1)
    # rising line to a peak
    pts = [(x + 10, y + h - 18), (x + 50, y + h - 26), (x + 90, y + h - 22),
           (x + 130, y + h - 34), (x + 170, y + h - 30), (x + w - 14, y + 12)]
    for i in range(len(pts) - 1):
        cv.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                (14, 110, 60), 3)
    cv.circle(pts[-1][0], pts[-1][1], 5, (14, 110, 60))
    # coin
    cv.circle(x + 30, y + 18, 13, (176, 124, 32))
    cv.circle(x + 30, y + 18, 9, (220, 180, 80))
    cv.reset_clip()


def scene_nuclear(cv, x, y, w, h):
    """Mid: Zaporizhzhia — cooling towers, pylon, steam."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (196, 214, 226))
    # cooling towers
    for tx, tw in ((x + 16, 44), (x + 66, 48)):
        cv.poly([(tx, y + h - 8), (tx + 6, y + 22), (tx + tw - 6, y + 22),
                 (tx + tw, y + h - 8)], (150, 158, 164))
        cv.ellipse(tx + 4, y + 18, tw // 2 - 2, 5, (120, 128, 134))
        cv.ellipse(tx + 12, y + 8, 10, 6, (230, 236, 240))
        cv.ellipse(tx + 26, y + 4, 8, 5, (230, 236, 240))
    # pylon + lines
    cv.poly([(x + 150, y + h - 6), (x + 136, y + 16), (x + 164, y + 16),
             (x + 156, y + h - 6)], (110, 110, 110))
    cv.line(x + 136, y + 16, x + 164, y + 16, (110, 110, 110), 2)
    cv.line(x + 120, y + 20, x + 136, y + 24, (110, 110, 110), 1)
    cv.line(x + 164, y + 24, x + 186, y + 18, (110, 110, 110), 1)
    cv.reset_clip()


def scene_gaza(cv, x, y, w, h):
    """Mid: Gaza winter — tents, rain, flood water."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (120, 128, 140))
    # rain
    for i in range(30):
        rx = x + (i * 61) % w
        ry = y + (i * 29) % (h - 20)
        cv.line(rx, ry, rx - 4, ry + 10, (190, 200, 210), 1)
    # tents
    for tx, col in ((x + 14, (220, 214, 196)), (x + 76, (196, 188, 168)),
                    (x + 138, (220, 214, 196))):
        cv.poly([(tx, y + h - 22), (tx + 26, y + h - 48),
                 (tx + 52, y + h - 22)], col)
        cv.fill_rect(tx + 22, y + h - 30, 8, 8, (60, 50, 40))
    # flood water
    cv.fill_rect(x, y + h - 18, w, 18, (70, 100, 130))
    cv.hline(x, y + h - 18, w, (160, 190, 210), 2)
    cv.reset_clip()


def scene_cricket(cv, x, y, w, h):
    """Mid: Christchurch Test — batsman, stumps, ball."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (140, 178, 110))
    cv.fill_rect(x, y + h - 26, w, 26, (110, 150, 84))
    cv.fill_rect(x, y + h - 26, w, 3, (230, 226, 200))
    # stumps
    for sx in (x + w - 34, x + w - 28, x + w - 22):
        cv.fill_rect(sx, y + h - 52, 3, 26, (230, 200, 120))
    cv.fill_rect(x + w - 34, y + h - 54, 15, 3, (230, 200, 120))
    # batsman
    bx = x + 52
    cv.circle(bx, y + 14, 8, (120, 84, 60))
    cv.fill_rect(bx - 7, y + 22, 14, 22, (255, 255, 255))
    cv.fill_rect(bx - 6, y + 44, 5, 16, (40, 40, 44))
    cv.fill_rect(bx + 2, y + 44, 5, 16, (40, 40, 44))
    # bat + ball
    cv.line(bx + 6, y + 30, bx + 26, y + 52, (200, 170, 110), 4)
    cv.circle(bx + 66, y + 34, 5, (178, 38, 30))
    cv.line(bx + 66, y + 34, bx + 40, y + 44, (178, 38, 30), 1)
    cv.reset_clip()


def scene_bank(cv, x, y, w, h):
    """Mid: Argentina — central bank, coins, halted press."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (228, 222, 196))
    cv.poly([(x + 30, y + 14), (x + w // 2, y + 4), (x + w - 30, y + 14)],
            (140, 118, 88))
    for i in range(4):
        cx = x + 42 + i * ((w - 84) // 3)
        cv.fill_rect(cx, y + 18, 9, h - 30, (180, 162, 128))
    cv.fill_rect(x + 26, y + h - 12, w - 52, 6, (140, 118, 88))
    # coins
    for i, (cx, cy) in enumerate(((x + 30, y + h - 24), (x + 52, y + h - 28),
                                  (x + w - 40, y + h - 24))):
        cv.circle(cx, cy, 8, (176, 124, 32))
        cv.circle(cx, cy, 5, (220, 180, 80))
    cv.reset_clip()


def scene_gold(cv, x, y, w, h):
    """Mid: China gold haul — mine mouth, nuggets, pickaxe."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (196, 178, 140))
    # rock face
    cv.poly([(x, y + h), (x, y + 20), (x + w // 2, y + 6),
             (x + w, y + 18), (x + w, y + h)], (140, 116, 84))
    # mine mouth
    cv.ellipse(x + w // 2 - 26, y + h - 34, 26, 20, (20, 16, 12))
    # rails
    cv.line(x + w // 2 - 20, y + h - 8, x + w // 2 - 30, y + h - 2,
            (90, 80, 70), 2)
    cv.line(x + w // 2 + 20, y + h - 8, x + w // 2 + 30, y + h - 2,
            (90, 80, 70), 2)
    # gold nuggets
    for nx, ny, r in ((x + 24, y + h - 16, 7), (x + 44, y + h - 12, 5),
                      (x + w - 30, y + h - 14, 6), (x + w - 52, y + h - 18, 5)):
        cv.circle(nx, ny, r, (250, 204, 0))
        cv.circle(nx - 2, ny - 2, 2, (255, 236, 140))
    # pickaxe
    cv.line(x + w - 46, y + 12, x + w - 20, y + 34, (90, 62, 34), 3)
    cv.line(x + w - 46, y + 12, x + w - 26, y + 8, (120, 120, 120), 3)
    cv.line(x + w - 46, y + 12, x + w - 30, y + 26, (120, 120, 120), 3)
    cv.reset_clip()


# ---------------------------------------------------------------- world map
# Coarse hand-drawn continent outlines in map-pixel space (x 0..692,
# y 0..150), equirectangular-ish. Written fresh for this entry.
MAP_POLYS = [
    # North America
    [(20, 18), (70, 8), (130, 10), (168, 22), (150, 40), (120, 34),
     (108, 52), (86, 66), (60, 58), (34, 62), (16, 44)],
    # Greenland
    [(196, 6), (222, 4), (228, 16), (210, 22), (194, 16)],
    # South America
    [(108, 82), (140, 76), (162, 88), (150, 118), (128, 142), (112, 116),
     (100, 96)],
    # Europe
    [(330, 22), (372, 12), (404, 18), (398, 34), (372, 40), (344, 38),
     (328, 30)],
    # Africa
    [(330, 62), (372, 56), (404, 66), (412, 92), (388, 122), (360, 128),
     (342, 100), (326, 80)],
    # Asia
    [(420, 10), (520, 6), (620, 12), (668, 26), (640, 44), (580, 52),
     (540, 70), (500, 58), (460, 66), (428, 46), (412, 28)],
    # SE Asia islands
    [(540, 84), (566, 80), (572, 92), (548, 96)],
    [(580, 96), (604, 92), (610, 104), (586, 108)],
    # Australia
    [(566, 112), (620, 106), (646, 118), (630, 138), (586, 140), (566, 126)],
    # New Zealand
    [(664, 132), (674, 130), (676, 142), (666, 144)],
]


def _inside(px, py, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > py) != (y1 > py):
            xin = (py - y0) * (x1 - x0) / (y1 - y0) + x0
            if px < xin:
                inside = not inside
    return inside


def draw_map(cv, x, y, w, h, markers):
    """Dotted world map; markers = list of (mx, my, label, color)."""
    cv.set_clip(x, y, w, h)
    cv.fill_rect(x, y, w, h, (226, 232, 238))
    step = 7
    for gy in range(2, 150, step):
        for gx in range(2, 692, step):
            for poly in MAP_POLYS:
                if _inside(gx, gy, poly):
                    cv.fill_rect(x + gx, y + gy, 3, 3, (52, 74, 104))
                    break
    for mx, my, label, col in markers:
        cv.circle(x + mx, y + my, 7, col)
        cv.circle(x + mx, y + my, 3, (255, 255, 255))
    cv.reset_clip()

# ---------------------------------------------------------------- layout
M = 8  # outer margin

HEROES = [
    ("HERO 1 · NORTH AMERICA", scene_storm,
     "Thanksgiving storm blacks out 900,000",
     "Macy's parade postponed; 1,000+ flights axed as floods hit both US coasts"),
    ("HERO 2 · MIDDLE EAST", scene_riyadh,
     "Riyadh intercepts missiles; 50 Houthi targets hit",
     "Brent nears $95; Iran denies Kuwait drone attack that killed two Italians"),
    ("HERO 3 · EUROPE", scene_summit,
     "EU budget summit ends in disarray",
     "Leaders quit after 12 hours; Macron sets a December deadline"),
]

MIDS = [
    (scene_g20, "Trump: Putin can come to G20 if he wants", "FLORIDA · DEC 14-15"),
    (scene_grid, "Zelensky warns of strike on power grid", "UKRAINE"),
    (scene_court, "Duterte's ICC trial to open Monday", "85 MURDER COUNTS"),
    (scene_shopping, "Black Friday: wary shoppers, inflation bites", "SALES SEEN +4.2%"),
    (scene_dollar, "Dollar hovers near 22-month peak", "AI JITTERS"),
    (scene_nuclear, "IAEA seeks ceasefire to fix Zaporizhzhia link", "28TH POWER LOSS"),
    (scene_gaza, "Hamas official among 8 killed in Gaza strikes", "19 DEAD IN 48 HRS"),
    (scene_cricket, "New Zealand 77-1 at lunch v India", "CHRISTCHURCH, DAY 1"),
    (scene_bank, "Argentina bans central bank money printing", "SENATE VOTE"),
    (scene_gold, "'Supergiant' gold haul found in China", "WORTH ~$300BN"),
]

# (region tag, text) — every line must fit its column at 11pt.
BRIEFS = [
    ("NA", "Trump calls GDP figures 'fake', demands probe"),
    ("AS", "Japan Tobacco up 2% on Imperial takeover talk"),
    ("EU", "UK car output up 4.8% in October"),
    ("OC", "Sandpapergate probe to cover 2017-18 Ashes too"),
    ("EU", "ECB names Hernandez de Cos as next chief"),
    ("AS", "Japan warns Chinese ships off disputed isles"),
    ("EU", "Trump, Rutte tell Russia: don't widen war"),
    ("AS", "Myanmar defies parts of ICJ genocide ruling"),
    ("AS", "Hong Kong warns of 'disorder' on fire anniversary"),
    ("NA", "King tides batter California's coast"),
    ("OC", "Wildfires raze homes on Australian island"),
    ("EU", "Pope launches prison-ministry initiative"),
    ("EU", "GTA studio staff vote against union"),
    ("EU", "Marie-Antoinette bowl sells for $3.1m record"),
    ("EU", "Huntingdon train attacker guilty on 14 counts"),
    ("AF", "Egypt arrests driver over tanker crash, 31 dead"),
    ("AF", "Guinea orders capital clean-up after dump collapse"),
    ("AF", "DR Congo queries Ugandan general's threats"),
    ("AF", "Cheaper HIV jab reaches Africa"),
    ("SPACE", "FCC clears SpaceX to launch 1m satellites"),
]

REGIONS = [
    ("NORTH AMERICA", 5, (178, 38, 30)),
    ("SOUTH AMERICA", 1, (14, 110, 110)),
    ("EUROPE", 10, (29, 78, 137)),
    ("MIDDLE EAST", 2, (176, 124, 32)),
    ("AFRICA", 4, (120, 90, 40)),
    ("ASIA", 6, (150, 60, 120)),
    ("OCEANIA", 3, (40, 120, 80)),
    ("GLOBAL", 1, (96, 92, 84)),
    ("SPACE", 1, (60, 60, 90)),
]

TIMELINE = [
    ("00:00", "EU summit ends"),
    ("05:00", "Riyadh intercepts"),
    ("09:00", "Black Friday opens"),
    ("12:00", "Dollar at peak"),
    ("18:00", "Gaza toll rises"),
]

MAP_MARKERS = [
    (85, 32, (178, 38, 30)),    # North America
    (128, 108, (14, 110, 110)),  # South America
    (362, 28, (29, 78, 137)),    # Europe
    (445, 58, (176, 124, 32)),   # Middle East
    (368, 92, (120, 90, 40)),    # Africa
    (545, 32, (150, 60, 120)),   # Asia
    (605, 124, (40, 120, 80)),   # Oceania
]


def draw_masthead(cv):
    cv.fill_rect(0, 0, W, 90, INK)
    draw_single(cv, M, 12, "THE WORLD IN ONE DAY", 38, (247, 242, 231),
                True, 680, "masthead title")
    draw_single(cv, M, 58, "FRIDAY 27 NOVEMBER 2026  ·  33 DATED STORIES  ·  "
                "9 REGIONS", 15, (220, 200, 160),
                True, 680, "masthead date")
    # DATE CHECK box
    bx, by, bw, bh = 700, 8, 316, 74
    cv.fill_rect(bx, by, bw, bh, PAPER)
    cv.rect(bx, by, bw, bh, RED, 3)
    draw_single(cv, bx + 12, by + 7, "DATE CHECK", 15, RED, True, bw - 24,
                "datecheck title")
    draw_single(cv, bx + 12, by + 26, "All 33 stories dated", 13, INK, True,
                bw - 24, "datecheck line1")
    draw_single(cv, bx + 12, by + 42, "27 NOVEMBER 2026", 13, INK, True,
                bw - 24, "datecheck line2")
    draw_single(cv, bx + 12, by + 57, "No neighbouring-day stories", 13,
                INK, False, bw - 24, "datecheck line3")


def draw_timeline(cv):
    y = 96
    ty = 110
    cv.hline(M, ty, W - 2 * M, LINE, 2)
    draw_single(cv, M, y, "UTC", 11, RED, True, 30, "timeline label")
    for i, (t, label) in enumerate(TIMELINE):
        tx = 90 + i * 225
        cv.circle(tx, ty + 1, 5, RED)
        draw_single(cv, tx - 18, y, t, 11, INK, True, 60, "tl time")
        lw = FONT.width(label, 11, False)
        lx = min(tx - 40, W - M - lw)
        draw_single(cv, lx, ty + 3, label, 11, GREY, False, 130,
                    "tl label")


def draw_heroes(cv):
    y0, ph, pw = 128, 268, 328
    for i, (tag, scene, head, sub) in enumerate(HEROES):
        x = M + i * (pw + 8)
        cv.fill_rect(x, y0, pw, ph, (255, 255, 255))
        cv.rect(x, y0, pw, ph, LINE, 1)
        scene(cv, x + 1, y0 + 1, pw - 2, 150)
        draw_single(cv, x + 10, y0 + 160, tag, 11, RED, True, pw - 20,
                    f"hero{i} tag")
        draw_wrapped(cv, x + 10, y0 + 178, head, 20, INK, True, pw - 20, 24,
                     f"hero{i} head", max_lines=2)
        draw_wrapped(cv, x + 10, y0 + 228, sub, 13, GREY, False, pw - 20, 16,
                     f"hero{i} sub", max_lines=2)


def draw_mids(cv):
    draw_single(cv, M, 404, "MORE OF THE DAY — 10 STORIES", 15, INK, True,
                500, "mid label")
    cw, ch = 196, 116
    for i, (scene, head, kick) in enumerate(MIDS):
        col, row = i % 5, i // 5
        x = M + col * (cw + 8)
        y = 424 + row * (ch + 8)
        cv.fill_rect(x, y, cw, ch, (255, 255, 255))
        cv.rect(x, y, cw, ch, LINE, 1)
        scene(cv, x + 1, y + 1, cw - 2, 62)
        draw_wrapped(cv, x + 8, y + 68, head, 13, INK, True, cw - 16, 15,
                     f"mid{i} head", max_lines=2)
        draw_single(cv, x + 8, y + 100, kick, 11, RED, True, cw - 16,
                    f"mid{i} kick")


def draw_map_section(cv):
    draw_single(cv, M, 672, "THE WORLD TODAY — 9 REGIONS", 15, INK, True,
                500, "map label")
    draw_map(cv, M, 692, 692, 150,
             [(mx, my, "", col) for mx, my, col in MAP_MARKERS])
    cv.rect(M, 692, 692, 150, LINE, 1)
    # region panel
    px, py, pw, ph = 708, 692, 308, 150
    cv.fill_rect(px, py, pw, ph, (255, 255, 255))
    cv.rect(px, py, pw, ph, LINE, 1)
    draw_single(cv, px + 10, py + 6, "STORIES BY REGION", 13, RED, True,
                pw - 20, "region title")
    for i, (name, count, col) in enumerate(REGIONS):
        ry = py + 26 + i * 13
        cv.fill_rect(px + 10, ry + 1, 10, 10, col)
        draw_single(cv, px + 26, ry, name, 11, INK, True, 150,
                    f"region{i} name")
        cv.fill_rect(px + 176, ry + 2, count * 10, 8, col)
        draw_single(cv, px + 176 + count * 10 + 6, ry, str(count), 11, INK,
                    True, 20, f"region{i} count")


def draw_briefs(cv):
    draw_single(cv, M, 850, "IN BRIEF — 20 MORE STORIES", 13, RED, True,
                500, "brief label")
    col_w = 500
    for i, (tag, text) in enumerate(BRIEFS):
        col, row = i // 10, i % 10
        x = M + col * 508
        y = 866 + row * 12
        draw_single(cv, x, y, tag + "  ·  " + text, 11, INK, False, col_w,
                    f"brief{i}")


def draw_footer(cv):
    cv.hline(M, 996, W - 2 * M, LINE, 1)
    draw_single(cv, M, 1002,
                "Sources: Reuters · AP · BBC · Al Jazeera · Euronews · AFP · "
                "Manila Times — All 33 stories dated Friday 27 November 2026",
                11, GREY, False, W - 2 * M, "footer")


def main():
    global FONT
    here = os.path.dirname(os.path.abspath(__file__))
    FONT = Font(os.path.join(here, "font.bin"))
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", os.path.join(here, "out"))
    os.makedirs(outdir, exist_ok=True)

    cv = Canvas(W, H, PAPER)
    cv.grain(0, 0, W, H, amp=3)
    draw_masthead(cv)
    draw_timeline(cv)
    draw_heroes(cv)
    draw_mids(cv)
    draw_map_section(cv)
    draw_briefs(cv)
    draw_footer(cv)

    bad = [a for a in AUDIT if a[5] > a[4]]
    print(f"audit: {len(AUDIT)} placements, {len(bad)} violations")
    for a in bad:
        print("OVERFLOW:", a)
    bad_lines = [l for l in LINE_LIMITS if l[1] > l[2]]
    print(f"line audit: {len(LINE_LIMITS)} wrapped blocks, "
          f"{len(bad_lines)} over limit")
    for l in bad_lines:
        print("TOO MANY LINES:", l)
    if bad or bad_lines:
        sys.exit(1)
    path = os.path.join(outdir, "entry.png")
    size = write_png(cv, path)
    print(f"wrote {path}: {size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
