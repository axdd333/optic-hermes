"""Optic's terminal scene for `hermes optic setup` and `hermes optic run`.

A red Tajik carpet fills the terminal, one knot per half cell: rows of
quartered guls on a madder field with a lattice between them, three borders,
elem panels, kilim ends and fringe. The desktop setup's title lies on it like
a pasted picture: "Optic Setup" in white bold italic serif with a hard black
shadow on the rust gradient. A small setup window shows the progress. The
carpet is woven in when the scene opens.

Only an interactive terminal gets the scene. Pipes, NO_COLOR, TERM=dumb and
OPTIC_PLAIN=1 get the plain lines. Try it: python3 cli_scene.py [run]
"""
from __future__ import annotations

import atexit
import base64
import math
import os
import random
import re
import signal
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

RGB = Tuple[int, int, int]
Cell = Tuple[str, Any, Any, int]          # glyph, fg, bg, bold

# ── wool ─────────────────────────────────────────────────────────────────
RED = (150, 28, 34)          # madder field
RED_DK = (110, 20, 30)       # main border ground
RED_LT = (180, 54, 44)       # gul quarters, elem ground
RUST = (198, 96, 52)
NAVY = (34, 40, 82)
NAVY_DK = (20, 22, 46)
IVORY = (232, 220, 192)
GOLD = (214, 162, 74)
BROWN = (44, 24, 24)
COTTON = (224, 214, 194)
WARP = (150, 140, 122)
FLOOR = (20, 15, 14)
LOOM = (30, 22, 20)
PICTURE = ((180, 82, 31), (156, 70, 26))   # the desktop setup's backdrop, top of its gradient
_DYED = {RED, RED_DK, RED_LT, RUST, NAVY, NAVY_DK}

# ── Windows 95 ───────────────────────────────────────────────────────────
FACE = (192, 192, 192)
HILITE = (255, 255, 255)
SHADE = (128, 128, 128)
DARK = (0, 0, 0)
CAPTION = ((0, 0, 128), (16, 132, 208))
SEGMENT = (0, 0, 128)

# "Optic Setup" in Times New Roman Bold Italic at 160 px, 1 bit, zlib.
# The same face as the desktop setup's title (.ox-setup-brand).
_TITLE_W, _TITLE_H, _TITLE_SPLIT, _TITLE_EM = 773, 142, 375, 160
_TITLE_BASE = 110                 # mask row where the letters sit
_TITLE_BITS = (
    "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"
)


def _mix(a: RGB, b: RGB, t: float) -> RGB:
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return (int(a[0] + (b[0] - a[0]) * t + 0.5), int(a[1] + (b[1] - a[1]) * t + 0.5), int(a[2] + (b[2] - a[2]) * t + 0.5))


def _scale(c: RGB, f: float) -> RGB:
    return (min(255, max(0, int(c[0] * f + 0.5))), min(255, max(0, int(c[1] * f + 0.5))), min(255, max(0, int(c[2] * f + 0.5))))


# ── terminal colour ──────────────────────────────────────────────────────
_LEVELS = (0, 95, 135, 175, 215, 255)
_BAYER = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)


def _to256(c: RGB) -> int:
    def lvl(v: int) -> int:
        return 0 if v < 48 else 1 if v < 115 else min(5, (v - 35) // 40)

    r, g, b = c
    ri, gi, bi = lvl(r), lvl(g), lvl(b)
    dc = (_LEVELS[ri] - r) ** 2 + (_LEVELS[gi] - g) ** 2 + (_LEVELS[bi] - b) ** 2
    k = min(23, max(0, int(round(((r + g + b) / 3.0 - 8) / 10.0))))
    gv = 8 + 10 * k
    dg = (gv - r) ** 2 + (gv - g) ** 2 + (gv - b) ** 2
    return 232 + k if dg < dc else 16 + 36 * ri + 6 * gi + bi


def truecolor_terminal() -> bool:
    ct = os.environ.get("COLORTERM", "").lower()
    if "truecolor" in ct or "24bit" in ct:
        return True
    prog = os.environ.get("TERM_PROGRAM", "")
    if prog in ("iTerm.app", "WezTerm", "vscode", "ghostty", "Hyper", "Tabby", "rio", "WarpTerminal"):
        return True
    if prog == "Apple_Terminal":  # 24-bit colour arrived with Terminal 2.15 (macOS 26)
        try:
            import platform

            return int(platform.mac_ver()[0].split(".")[0]) >= 26
        except Exception:
            return False
    return "kitty" in os.environ.get("TERM", "") or "direct" in os.environ.get("TERM", "")


class _Ink:
    """Colours out to SGR, in 24-bit or 256-colour (dithered for wool, flat for the window)."""

    def __init__(self, truecolor: bool) -> None:
        self.tc = truecolor
        self._cache: Dict[Tuple[RGB, int], int] = {}

    def q(self, c: Optional[RGB], x: int = 0, y: int = 0) -> Any:
        if c is None or self.tc:
            return c
        d = _BAYER[(y & 3) * 4 + (x & 3)]
        v = self._cache.get((c, d))
        if v is None:
            off = (d - 7.5) * 2.6
            v = _to256((min(255, max(0, int(c[0] + off))), min(255, max(0, int(c[1] + off))), min(255, max(0, int(c[2] + off)))))
            if len(self._cache) > 80000:
                self._cache.clear()
            self._cache[(c, d)] = v
        return v

    def flat(self, c: Optional[RGB]) -> Any:
        return c if c is None or self.tc else _to256(c)

    def sgr(self, fg: Any, bg: Any, bold: int = 0) -> str:
        if self.tc:
            f = "39" if fg is None else "38;2;%d;%d;%d" % fg
            b = "49" if bg is None else "48;2;%d;%d;%d" % bg
        else:
            f = "39" if fg is None else "38;5;%d" % fg
            b = "49" if bg is None else "48;5;%d" % bg
        return "\x1b[" + ("1;" if bold else "22;") + f + ";" + b + "m"


# ── the carpet ───────────────────────────────────────────────────────────
def _carpet(W: int, H: int, seed: int = 7) -> Tuple[List[RGB], Dict[str, int]]:
    """Knot colours, row-major W x H, and where the parts are."""
    rng = random.Random(seed)
    F = 3 if W >= 100 else 2                  # fringe
    K = 2 if W >= 100 else 1                  # kilim end
    E = 7 if W >= 170 else 5 if W >= 100 else 0   # elem panel
    B = 9 if H >= 56 else 7                   # main border
    G = 2                                     # guards
    T = G + B + G
    px0, px1 = F + K, W - F - K
    bx0, bx1 = px0 + E, px1 - E
    by0, by1 = 1, H - 1
    fx0, fx1, fy0, fy1 = bx0 + T, bx1 - T, by0 + T, by1 - T
    fw, fh = max(1, fx1 - fx0), max(1, fy1 - fy0)

    # guls on a lattice, minor guls between them
    nx, ny = max(1, int(round(fw / 21.0))), max(1, int(round(fh / 16.0)))
    pxs, pys = fw / nx, fh / ny
    cxs = [fx0 + int(round((i + 0.5) * pxs)) for i in range(nx)]
    cys = [fy0 + int(round((j + 0.5) * pys)) for j in range(ny)]
    ga = max(4, min(9, int(pxs * 0.38)))
    gb = max(3, min(6, int(pys * 0.34)))
    gc = ga + gb - max(2, gb // 2 + 1)
    mr = max(2, min(4, int(min(pxs, pys) * 0.2)))
    qx, qy = (ga + 1) // 2, (gb + 1) // 2

    def field(x: int, y: int) -> RGB:
        i = min(nx - 1, max(0, int((x - fx0) / pxs)))
        j = min(ny - 1, max(0, int((y - fy0) / pys)))
        dx, dy = x - cxs[i], y - cys[j]
        ax, ay = abs(dx), abs(dy)
        d = min(ga - ax, gb - ay, gc - ax - ay)
        if d >= 0:
            blue = (dx < 0) == (dy < 0)
            qc = NAVY if blue else RED_LT
            if d == 0:
                return BROWN
            if d == 1:
                k = ay if ga - ax == 1 else ax
                return IVORY if k % 2 == 0 else qc
            m = ax + ay
            if m == 0:
                return NAVY_DK
            if m == 1:
                return IVORY
            if dx == 0 or dy == 0:
                return GOLD if m == 2 else BROWN
            e = abs(ax - qx) + abs(ay - qy)
            if e == 0:
                return RUST if blue else IVORY
            if e == 1:
                return IVORY if blue else NAVY
            return qc
        mx = fx0 + int(round(round((x - fx0) / pxs) * pxs))
        my = fy0 + int(round(round((y - fy0) / pys) * pys))
        e = abs(x - mx) + abs(y - my)
        if e <= mr:
            k = mr - e
            if k == 0:
                return NAVY_DK
            if k == mr:
                return RUST
            return GOLD if k % 2 else IVORY
        if dx == 0 or dy == 0:
            return NAVY_DK
        return RED

    # main border: small octagons with diamonds between, a rosette in each corner
    lx, ly = bx1 - bx0 - 2 * (G + B), by1 - by0 - 2 * (G + B)
    nmx, nmy = max(1, int(round(lx / 12.0))), max(1, int(round(ly / 12.0)))
    pmx, pmy = max(1.0, lx / nmx), max(1.0, ly / nmy)
    ha = max(2, min(4, int(min(pmx, pmy) / 2) - 2))
    hb = (B - 3) // 2
    hc = ha + hb - 1
    mid = (B - 1) // 2

    def motif(du: int, dv: int) -> Optional[RGB]:
        au, av = abs(du), abs(dv)
        d = min(ha - au, hb - av, hc - au - av)
        if d < 0:
            return None
        if d == 0:
            return NAVY_DK
        if d == 1:
            k = av if ha - au == 1 else au
            return IVORY if k % 2 == 0 else GOLD
        if au + av == 0:
            return RUST
        if au + av == 1:
            return IVORY
        return NAVY

    def border(x: int, y: int) -> RGB:
        ex, ey = min(x - bx0, bx1 - 1 - x), min(y - by0, by1 - 1 - y)
        d = min(ex, ey)
        along = x if ey <= ex else y
        if d < G:                                     # outer guard, a twisted rope
            return (IVORY, NAVY, RED_LT)[(along + d) % 3]
        if d < G + B:
            v = d - G
            if v == 0 or v == B - 1:
                return NAVY_DK
            if ex < G + B and ey < G + B:              # corner rosette
                cx, cy = ex - G - mid, ey - G - mid
                m = abs(cx) + abs(cy)
                if m == 0:
                    return IVORY
                if m == 1:
                    return RUST
                if m == 2:
                    return GOLD
                if m == 3:
                    return NAVY
                if abs(cx) == abs(cy) or cx == 0 or cy == 0:
                    return IVORY if m % 2 == 0 else GOLD
                return RED_DK
            if ey < ex:
                s, p, n = x - (bx0 + G + B), pmx, nmx
            else:
                s, p, n = y - (by0 + G + B), pmy, nmy
            k = min(n - 1, max(0, int(s / p)))
            dv = v - mid
            c = motif(int(round(s - (k + 0.5) * p)), dv)
            if c:
                return c
            db = int(round(min(abs(s - k * p), abs(s - (k + 1) * p))))
            if db + abs(dv) <= 1:
                return GOLD if db + abs(dv) == 1 else RUST
            return RED_DK
        v = d - G - B                                 # inner guard, a meander
        return IVORY if v == (along // 2) % 2 else NAVY_DK

    def elem(x: int, y: int) -> RGB:
        e = x - px0 if x < bx0 else px1 - 1 - x
        if e == 0 or e == E - 1:
            return NAVY_DK
        m = abs(e - E // 2) + abs(((y - by0) % 6) - 3)
        if m == 0:
            return IVORY
        if m == 1:
            return NAVY
        if m == 2 and E > 5:
            return GOLD
        return RED_LT

    # dye lots change as the weaving moves along: abrash
    ab: List[float] = []
    level, left = 1.0, 0
    for x in range(W):
        if left <= 0:
            level, left = 1.0 + rng.uniform(-0.075, 0.05), rng.randint(8, 24)
        left -= 1
        ab.append(level)
    ab = [(ab[max(0, x - 1)] + 2 * ab[x] + ab[min(W - 1, x + 1)]) / 4.0 for x in range(W)]

    knots: List[RGB] = [FLOOR] * (W * H)
    for y in range(H):
        vy = (2.0 * y / max(1, H - 1) - 1.0) ** 2
        for x in range(F, W - F):
            if x < px0 or x >= px1:
                k = x - F if x < px0 else W - F - 1 - x
                c = (NAVY, RED_DK)[k % 2]
                c = _scale(c, 0.94 if y % 2 else 1.0)
            elif y < by0 or y >= by1:
                c = BROWN if x % 2 else (66, 40, 34)
            elif x < bx0 or x >= bx1:
                c = elem(x, y)
            elif fx0 <= x < fx1 and fy0 <= y < fy1:
                c = field(x, y)
            else:
                c = border(x, y)
            f = ab[x] if c in _DYED else 1.0 + (ab[x] - 1.0) * 0.3
            f *= (1.0 + rng.uniform(-0.035, 0.035)) * (1.0 - 0.09 * ((2.0 * x / max(1, W - 1) - 1.0) ** 2 + vy))
            r, g, b = _scale(c, f)
            j = rng.randint(-3, 3)
            knots[y * W + x] = (min(255, max(0, r + j)), min(255, max(0, g + rng.randint(-2, 2))), min(255, max(0, b - j)))
    return knots, {"F": F, "fx0": fx0, "fx1": fx1, "fy0": fy0, "fy1": fy1}


# ── the title ────────────────────────────────────────────────────────────
_SAT: Optional[List[List[int]]] = None
_LOWER = "▁▂▃▄▅▆▇"    # lower k/8
_LEFT = "▏▎▍▌▋▊▉"     # left k/8


def _glyph_masks() -> Dict[str, List[bool]]:
    m: Dict[str, List[bool]] = {}
    for k in range(1, 8):
        m[_LOWER[k - 1]] = [(i >> 3) >= 8 - k for i in range(64)]
        m[_LEFT[k - 1]] = [(i & 7) < k for i in range(64)]
    for ch, (qx, qy) in (("▘", (0, 0)), ("▝", (1, 0)), ("▖", (0, 1)), ("▗", (1, 1))):
        m[ch] = [((i & 7) >> 2) == qx and ((i >> 3) >> 2) == qy for i in range(64)]
    m["▚"] = [((i & 7) >> 2) == ((i >> 3) >> 2) for i in range(64)]
    return m


_MASKS = _glyph_masks()
_NONE = [False] * 64
# the same split drawn the other way round: the colours trade places, and so do the hairlines
_FLIP = {"▌": "▐", "▉": "▕", "▄": "▀", "▇": "▔", "▘": "▟", "▝": "▙", "▖": "▜", "▗": "▛", "▚": "▞"}
# Terminal.app draws a block glyph a little shorter than its row (SF Mono's line box is 14.3 pt in
# a 15 pt row), so a hairline of background shows above and below it. A hairline the colour of
# what it touches vanishes; any other is a stray line. Its cost, against one whole sample:
_HAIR = 1.2


def _d2(a: RGB, b: RGB) -> int:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _hair(h: RGB, own: RGB, other: Optional[RGB]) -> float:
    """What a hairline of colour h costs between own (inside the cell) and other (across the
    cell edge). It hides by matching either side, or inside an edge between two colours."""
    if other is None:
        return _HAIR * _d2(h, own)
    d = min(_d2(h, own), _d2(h, other))
    if _d2(own, other) > 2500:      # inside an edge it only blurs the edge a little
        return _HAIR * 0.15 * d
    if h == HILITE:
        d *= 1.5                    # a white hair shows most
    elif own not in (HILITE, DARK):
        d *= 1.3                    # then any line across the plain backdrop
    return _HAIR * d


def _half(top: RGB, bot: RGB, above: Optional[RGB], below: Optional[RGB]) -> str:
    """Which half-block draws two knots with the least visible hairline: ▀ puts the bottom knot's
    colour above the cell, ▄ puts the top knot's colour below it."""
    return "▀" if _hair(bot, top, above) < _hair(top, bot, below) else "▄"


def _title_sat() -> List[List[int]]:
    global _SAT
    if _SAT is None:
        raw = zlib.decompress(base64.b64decode("".join(_TITLE_BITS)))
        w, stride = _TITLE_W, (_TITLE_W + 7) // 8
        sat = [[0] * (w + 1)]
        for y in range(_TITLE_H):
            row, prev, run = raw[y * stride:(y + 1) * stride], sat[-1], 0
            cur = [0] * (w + 1)
            for x in range(w):
                run += (row[x >> 3] >> (7 - (x & 7))) & 1
                cur[x + 1] = prev[x + 1] + run
            sat.append(cur)
        _SAT = sat
    return _SAT


def _cov(sat: List[List[int]], x0: float, y0: float, x1: float, y1: float, mw: int, mh: int) -> float:
    ix0, iy0, ix1, iy1 = int(math.floor(x0)), int(math.floor(y0)), int(math.ceil(x1)), int(math.ceil(y1))
    area = (ix1 - ix0) * (iy1 - iy0)
    cx0, cy0, cx1, cy1 = max(0, ix0), max(0, iy0), min(mw, ix1), min(mh, iy1)
    if area <= 0 or cx1 <= cx0 or cy1 <= cy0:
        return 0.0
    return (sat[cy1][cx1] - sat[cy0][cx1] - sat[cy1][cx0] + sat[cy0][cx0]) / area


def _err(s: List[RGB], mask: List[bool], fg: RGB, bg: RGB, above: Optional[List[RGB]],
         below: Optional[List[RGB]]) -> float:
    """How far a glyph in fg on bg is from the samples, hairlines included."""
    e = 0.0
    for i, c in enumerate(s):          # the letters' outline matters; the shadow's, half as much
        r = fg if mask[i] else bg
        e += _d2(r, c) * (1.0 if HILITE in (r, c) else 0.5)
    for j in range(8):
        if mask[j]:
            e += _hair(bg, s[j], above[j] if above else None)
        if mask[56 + j]:
            e += _hair(bg, s[56 + j], below[j] if below else None)
    return e


def _mode(cs: List[RGB]) -> RGB:
    n: Dict[RGB, int] = {}
    for c in cs:
        n[c] = n.get(c, 0) + 1
    return max(n, key=n.__getitem__)


def _fit(s: List[RGB], above: Optional[List[RGB]] = None,
         below: Optional[List[RGB]] = None) -> Tuple[str, Optional[RGB], RGB]:
    """The block glyph and two colours that draw 8x8 samples of a cell best, in clean colours.
    above and below are the samples just outside the cell, where its hairlines fall."""
    rs = [[0, 0, 0] for _ in range(8)]
    cs = [[0, 0, 0] for _ in range(8)]
    qs = [[0, 0, 0] for _ in range(4)]
    for i, (r, g, b) in enumerate(s):
        y, x = i >> 3, i & 7
        for acc in (rs[y], cs[x], qs[(y >> 2) * 2 + (x >> 2)]):
            acc[0] += r
            acc[1] += g
            acc[2] += b
    tot = [sum(a[k] for a in rs) for k in range(3)]
    cands: List[Tuple[str, List[int], int]] = []
    acc = [0, 0, 0]
    for k in range(1, 8):
        acc = [acc[c] + rs[8 - k][c] for c in range(3)]
        cands.append((_LOWER[k - 1], acc, 8 * k))
    acc = [0, 0, 0]
    for k in range(1, 8):
        acc = [acc[c] + cs[k - 1][c] for c in range(3)]
        cands.append((_LEFT[k - 1], acc, 8 * k))
    for ch, i in (("▘", 0), ("▝", 1), ("▖", 2), ("▗", 3)):
        cands.append((ch, qs[i], 16))
    cands.append(("▚", [qs[0][c] + qs[3][c] for c in range(3)], 32))
    scored = []
    for ch, inn, n in cands:
        out = [tot[c] - inn[c] for c in range(3)]
        m = 64 - n
        scored.append(((inn[0] ** 2 + inn[1] ** 2 + inn[2] ** 2) / n + (out[0] ** 2 + out[1] ** 2 + out[2] ** 2) / m, ch))
    scored.sort(reverse=True)
    solid = _mode(s)
    best = (_err(s, _NONE, solid, solid, above, below), " ", None, solid)
    for _, ch in scored[:4]:
        mask = _MASKS[ch]
        fg = _mode([c for i, c in enumerate(s) if mask[i]])
        bg = _mode([c for i, c in enumerate(s) if not mask[i]])
        if fg == bg:
            continue
        opts = [(ch, mask, fg, bg)]
        if ch in _FLIP:
            opts.append((_FLIP[ch], [not v for v in mask], bg, fg))
        for g, m_, f_, b_ in opts:
            e = _err(s, m_, f_, b_, above, below)
            if e < best[0]:
                best = (e, g, f_, b_)
    return best[1], best[2], best[3]


def _ink_x(sat: List[List[int]], mw: int, mh: int) -> Tuple[int, int]:
    """First and last-plus-one mask columns with ink, left of mw."""
    cols = [x for x in range(mw) if sat[mh][x + 1] - sat[mh][x]]
    return (cols[0], cols[-1] + 1) if cols else (0, mw)


def _picture(knots: List[RGB], cols: int, rows: int, text: str, box: Tuple[int, int, int, int], k: float,
             aspect: float) -> Dict[Tuple[int, int], Tuple[str, Optional[RGB], RGB]]:
    """The desktop setup's title as a picture laid on the carpet: the rust gradient, the title in
    white bold italic with a hard black shadow, and the picture's own hard shadow on the pile.

    box is (x0, knot y0, x1, knot y1); k is mask px per cell."""
    sat = _title_sat()
    mw, mh = (_TITLE_SPLIT if text == "Optic" else _TITLE_W), _TITLE_H
    x0, ky0, x1, ky1 = box
    cw, ch = k, k * aspect
    # the shadow, 0.1 em down and right, snapped to whole columns and half rows so no cell
    # has to show white, black and rust at once
    shx = max(1, round(0.1 * _TITLE_EM / cw)) * cw
    shy = max(1, round(0.2 * _TITLE_EM / ch)) * ch / 2.0
    span = float(max(1, ky1 - ky0))

    def under(x: int, ky: int) -> RGB:
        ky = min(2 * rows - 1, max(0, ky))
        if x0 <= x < x1 and ky0 <= ky < ky1:
            return _mix(PICTURE[0], PICTURE[1], (ky - ky0 + 0.5) / span)
        c = knots[ky * cols + x]
        return _scale(c, 0.38) if x0 < x <= x1 and ky0 < ky <= ky1 else c

    ia, ib = _ink_x(sat, mw, mh)
    tx = x0 + (x1 - x0 - (ib - ia + shx) / cw) / 2.0 - ia / cw  # title centred in the picture
    ty = (ky0 + (ky1 - ky0 - (mh + shy) / ch * 2.0) / 2.0) / 2.0
    ty = round(ty + _TITLE_BASE / ch) - _TITLE_BASE / ch       # baseline on a row edge
    out: Dict[Tuple[int, int], Tuple[str, Optional[RGB], RGB]] = {}
    hx, hy = cw / 16.0, ch / 16.0

    def sample(px: float, py: float, base: RGB) -> RGB:
        if _cov(sat, px - hx, py - hy, px + hx, py + hy, mw, mh) >= 0.5:
            return HILITE
        if _cov(sat, px - hx - shx, py - hy - shy, px + hx - shx, py + hy - shy, mw, mh) >= 0.5:
            return DARK
        return base

    for r in range(ky0 // 2, min(rows, ky1 // 2 + 1)):
        for x in range(x0, min(cols, x1 + 1)):
            top, bot = under(x, 2 * r), under(x, 2 * r + 1)
            X0, Y0 = (x - tx) * cw, (r - ty) * ch
            tc = _cov(sat, X0, Y0, X0 + cw, Y0 + ch, mw, mh)
            sc = _cov(sat, X0 - shx, Y0 - shy, X0 + cw - shx, Y0 + ch - shy, mw, mh)
            if tc == 0.0 and sc == 0.0:
                if top == bot:
                    out[(x, r)] = (" ", None, top)
                elif _half(top, bot, under(x, 2 * r - 1), under(x, 2 * r + 2)) == "▀":
                    out[(x, r)] = ("▀", top, bot)
                else:
                    out[(x, r)] = ("▄", bot, top)
                continue
            if tc == 1.0:
                out[(x, r)] = (" ", None, HILITE)
                continue
            rows8 = []
            for sy in range(-1, 9):
                base = under(x, 2 * r - 1) if sy < 0 else top if sy < 4 else bot if sy < 8 else under(x, 2 * r + 2)
                py = Y0 + (sy + 0.5) * ch / 8.0
                rows8.append([sample(X0 + (sx + 0.5) * cw / 8.0, py, base) for sx in range(8)])
            out[(x, r)] = _fit(sum(rows8[1:9], []), rows8[0], rows8[9])
    return out


# ── status ───────────────────────────────────────────────────────────────
class Status:
    """What the setup window says. Written by the main thread, read by the painter."""

    def __init__(self, label: str = "") -> None:
        self._lock = threading.Lock()
        self.t0 = time.monotonic()
        self.label = label
        self.total: Optional[float] = None
        self.probe: Optional[Callable[[], Tuple[int, bool]]] = None
        self.state = "busy"

    def step(self, label: str, total: Optional[float] = None, probe: Optional[Callable[[], Tuple[int, bool]]] = None) -> None:
        with self._lock:
            self.label, self.total, self.probe = label, total, probe

    def finish(self, ok: bool, label: str) -> None:
        with self._lock:
            self.state, self.label, self.total, self.probe = ("done" if ok else "failed"), label, None, None

    def snapshot(self) -> Tuple[str, Optional[float], Optional[Callable], str, float]:
        with self._lock:
            return self.label, self.total, self.probe, self.state, time.monotonic() - self.t0


def _clock(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    return "%d:%02d" % (m, s)


# ── the scene ────────────────────────────────────────────────────────────
class Scene:
    WEAVE = 1.1        # seconds to weave the carpet when it opens
    MIN = (64, 22)     # smallest terminal that gets the scene (cols, rows)

    def __init__(self, cols: int, rows: int, *, truecolor: bool = True, woven: bool = False, born: float = 0.0,
                 seed: int = 7, title: str = "Optic Setup", caption: Optional[str] = None, aspect: float = 2.15) -> None:
        self.cols, self.rows = cols, rows
        self.ink = _Ink(truecolor)
        self.woven, self.born = woven, born
        self.W, self.H = cols, rows * 2
        self.caption = caption or title
        self.knots, geo = _carpet(self.W, self.H, seed)
        self.F = geo["F"]
        q, flat = self.ink.q, self.ink.flat
        rng = random.Random(seed + 1)

        # base: the woven carpet, fringe on both ends
        self.base: List[List[Cell]] = []
        self.up: set = set()          # cells drawn ▀ rather than ▄
        floor = flat(FLOOR)
        for r in range(rows):
            row: List[Cell] = []
            for x in range(cols):
                if x < self.F or x >= cols - self.F:
                    outer = x == 0 or x == cols - 1
                    if outer and rng.random() < 0.28:
                        row.append((" ", None, floor, 0))
                    else:
                        row.append(("═", flat(_scale(COTTON, rng.uniform(0.86, 1.0))), floor, 0))
                else:
                    kn = self.knots
                    up = _half(kn[2 * r * cols + x], kn[(2 * r + 1) * cols + x],
                               kn[(2 * r - 1) * cols + x] if r else None,
                               kn[(2 * r + 2) * cols + x] if r < rows - 1 else None) == "▀"
                    if up:
                        self.up.add((x, r))
                    row.append(self._pile(x, r, kn[2 * r * cols + x], kn[(2 * r + 1) * cols + x]))
            self.base.append(row)
        self._warp: Cell = ("═", flat(WARP), flat(LOOM), 0)

        # the picture, centred and as large as the carpet allows: the letters need cells. Narrow
        # terminals give it more of the width; too narrow for both words, it says Optic alone.
        def scale(w: int, share: float) -> float:
            return max(w / (cols * share), _TITLE_H / (rows * 0.26 * aspect), _TITLE_H / (11.0 * aspect))
        k = scale(_TITLE_W, min(0.82, max(0.6, 66.0 / cols)))
        if title != "Optic" and k > 13.0:
            title = "Optic"
            k = scale(_TITLE_SPLIT, 0.6)
        mw = _TITLE_SPLIT if title == "Optic" else _TITLE_W
        pw = min(cols - 4, int(round((mw + 0.1 * _TITLE_EM + 0.7 * _TITLE_EM) / k)))
        ph = int(round((_TITLE_H + 0.1 * _TITLE_EM + 0.45 * _TITLE_EM) / (k * aspect) * 2.0))   # knots
        px0 = (cols - pw) // 2
        py0 = 2 * max(1, int(round(rows * 0.07)))
        self.pic_cells = _picture(self.knots, cols, rows, title, (px0, py0, px0 + pw, py0 + ph), k, aspect)
        self.titled = [list(row) for row in self.base]
        for (x, r), (ch, fg, bg) in self.pic_cells.items():
            self.titled[r][x] = (ch, flat(fg), flat(bg), 0)
        title_bottom = (py0 + ph + 1) / 2.0

        # the setup window
        w = max(40, min(60, int(cols * 0.42)))
        w = min(w, cols - 4)
        h = 8
        y0 = max(int(math.ceil(title_bottom)) + 1, (rows - h) // 2 + 1)
        y0 = min(y0, rows - h - 1)
        self.dlg = ((cols - w) // 2, y0, w, h)

    # one frame ───────────────────────────────────────────────────────────
    def render(self, t: float, info: Optional[Dict[str, Any]] = None, state: str = "busy") -> List[List[Cell]]:
        age = t - self.born
        if not self.woven and age < self.WEAVE:
            front = int(self.cols * max(0.0, age) / self.WEAVE)
            grid = []
            for r in range(self.rows):
                row = self.base[r][:front] + [self._warp] * (self.cols - front)
                x = front - 1
                if self.F <= x < self.cols - self.F:
                    top, bot = self.knots[2 * r * self.cols + x], self.knots[(2 * r + 1) * self.cols + x]
                    row[x] = self._pile(x, r, _scale(top, 1.3), _scale(bot, 1.3))
                grid.append(row)
            return grid
        grid = [list(row) for row in self.titled]
        self._sheen(grid, t)
        if self.woven or age >= self.WEAVE + 0.3:
            self._window(grid, info or {}, state, t)
        return grid

    def _pile(self, x: int, r: int, top: RGB, bot: RGB) -> Cell:
        q = self.ink.q
        if (x, r) in self.up:
            return ("▀", q(top, x, 2 * r), q(bot, x, 2 * r + 1), 0)
        return ("▄", q(bot, x, 2 * r + 1), q(top, x, 2 * r), 0)

    def _sheen(self, grid: List[List[Cell]], t: float) -> None:
        """Now and then a faint light runs across the pile."""
        ph = (t - self.born - self.WEAVE - 2.5) % 17.0
        if t - self.born < self.WEAVE + 2.5 or ph > 6.0:
            return
        s = -0.2 + 1.4 * ph / 6.0
        W, H = self.W, self.H
        for r in range(self.rows):
            for x in range(self.F, self.cols - self.F):
                p = 0.62 * x / W + 0.38 * (2 * r) / H
                e = (p - s) / 0.055
                if abs(e) > 3.0 or (x, r) in self.pic_cells:
                    continue
                e1 = (p + 0.38 / H - s) / 0.055
                top, bot = self.knots[2 * r * W + x], self.knots[(2 * r + 1) * W + x]
                grid[r][x] = self._pile(x, r, _scale(top, 1 + 0.08 * math.exp(-e * e)),
                                        _scale(bot, 1 + 0.08 * math.exp(-e1 * e1)))

    def _text(self, grid: List[List[Cell]], x: int, r: int, s: str, fg: RGB, bold: int = 0) -> None:
        for i, ch in enumerate(s):
            if 0 <= x + i < self.cols and 0 <= r < self.rows:
                grid[r][x + i] = (ch, self.ink.flat(fg), grid[r][x + i][2], bold)

    def _window(self, grid: List[List[Cell]], info: Dict[str, Any], state: str, t: float) -> None:
        x0, y0, w, h = self.dlg
        flat = self.ink.flat
        face = flat(FACE)
        for r in range(y0 + 1, y0 + h):
            for x in range(x0, x0 + w):
                grid[r][x] = (" ", None, face, 0)
        for x in range(x0, x0 + w):
            grid[y0][x] = (" ", None, flat(_mix(CAPTION[0], CAPTION[1], (x - x0) / max(1, w - 1))), 0)
        self._text(grid, x0 + 1, y0, self.caption, HILITE, 1)
        for r in range(y0 + 1, y0 + h):
            grid[r][x0] = ("▏", flat(HILITE), face, 0)
            grid[r][x0 + w - 1] = ("▕", flat(DARK), face, 0)
        for x in range(x0, x0 + w):
            grid[y0 + h - 1][x] = ("▁", flat(DARK), face, 0)

        label = str(info.get("label") or "")
        got, total = info.get("got"), info.get("total")
        self._text(grid, x0 + 2, y0 + 2, label[: w - 4], DARK)
        bx0, bx1 = x0 + 3, x0 + w - 3
        for x in range(bx0, bx1):
            grid[y0 + 3][x] = ("▁", flat(SHADE), face, 0)
            grid[y0 + 5][x] = ("▔", flat(HILITE), face, 0)
        grid[y0 + 4][bx0 - 1] = ("▕", flat(SHADE), face, 0)
        grid[y0 + 4][bx1] = ("▏", flat(HILITE), face, 0)
        n = bx1 - bx0
        if state == "done":
            fill = range(n)
        elif state == "failed":
            fill = range(0)
        elif got and total:
            fill = range(min(n, int(n * got / total)))
        else:  # no total: a few blocks run along the bar
            p = int(t * 10) % (n + 5) - 4
            fill = range(max(0, p), min(n, p + 4))
        seg = flat(SEGMENT)
        for i in fill:
            grid[y0 + 4][bx0 + i] = ("▊", seg, face, 0)
        if got and state == "busy":
            amount = "%.1f of %.0f GB" % (got / 1e9, total / 1e9) if total else "%.1f GB" % (got / 1e9)
            self._text(grid, x0 + 2, y0 + 6, amount, DARK)
        clock = _clock(float(info.get("elapsed") or 0.0))
        self._text(grid, x0 + w - 2 - len(clock), y0 + 6, clock, SHADE if state != "busy" else DARK)


def diff(prev: Optional[List[List[Cell]]], grid: List[List[Cell]], ink: _Ink) -> str:
    """Only the cells that changed since the last frame."""
    out: List[str] = []
    cur = None
    for y, row in enumerate(grid):
        prow = prev[y] if prev is not None and y < len(prev) else None
        x, n = 0, len(row)
        while x < n:
            if prow is not None and x < len(prow) and row[x] == prow[x]:
                x += 1
                continue
            out.append("\x1b[%d;%dH" % (y + 1, x + 1))
            while x < n and (prow is None or x >= len(prow) or row[x] != prow[x]):
                ch, fg, bg, bold = row[x]
                if (fg, bg, bold) != cur:
                    out.append(ink.sgr(fg, bg, bold))
                    cur = (fg, bg, bold)
                out.append(ch)
                x += 1
    if out:
        out.append("\x1b[0m")
    return "".join(out)


def blank_grid(cols: int, rows: int) -> List[List[Cell]]:
    return [[(" ", None, None, 0)] * cols for _ in range(rows)]


def snapshot(cols: int, rows: int, t: float, info: Optional[Dict[str, Any]] = None, *, state: str = "busy",
             truecolor: bool = True, woven: bool = False, title: str = "Optic Setup", **kw: Any) -> List[List[Cell]]:
    """One frame at time t, for tests and previews."""
    return Scene(cols, rows, truecolor=truecolor, woven=woven, title=title, **kw).render(t, info, state)


# ── the terminal session ─────────────────────────────────────────────────
def scene_ok() -> bool:
    if os.environ.get("OPTIC_PLAIN") or os.environ.get("NO_COLOR") or os.environ.get("TERM", "dumb") == "dumb":
        return False
    if os.name != "posix":
        return False
    try:
        if not (sys.stdout.isatty() and sys.stdin.isatty()):
            return False
        cols, rows = os.get_terminal_size(sys.stdout.fileno())
    except (OSError, ValueError):
        return False
    return cols >= Scene.MIN[0] and rows >= Scene.MIN[1]


def _cell_aspect(fd: int) -> float:
    """Cell height over width, from the pixel size the terminal reports; 2.15 when it reports none."""
    try:
        import fcntl
        import struct
        import termios

        rows, cols, xp, yp = struct.unpack("HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8))
        if rows and cols and xp and yp:
            a = (yp / rows) / (xp / cols)
            if 1.4 < a < 3.2:
                return a
    except Exception:
        pass
    return 2.15


class Theatre:
    """Full-screen scene on the alternate screen while work runs on the main thread.

    Output from the work (prints, child processes) is held back and shown after the scene closes."""

    def __init__(self, status: Status, *, hold: float = 1.8, title: str = "Optic Setup") -> None:
        self.status, self.hold, self.title = status, hold, title
        self.stop = threading.Event()
        self.tc = truecolor_terminal()
        self.ink = _Ink(self.tc)
        self.active = False
        self._probe_at, self._probe_val = 0.0, None
        self._last_bytes, self._still_since = -1, 0.0

    def _write(self, s: str) -> None:
        data = s.encode("utf-8")
        while data:
            try:
                n = os.write(self.tty, data)
            except InterruptedError:
                continue
            except OSError:
                return
            data = data[n:]

    def __enter__(self) -> "Theatre":
        sys.stdout.flush()
        sys.stderr.flush()
        self.tty = os.dup(sys.stdout.fileno())
        self.saved = (os.dup(1), os.dup(2))
        self.cap = tempfile.TemporaryFile()
        os.dup2(self.cap.fileno(), 1)
        os.dup2(self.cap.fileno(), 2)
        self._term_old = None
        try:
            import termios

            fd = sys.stdin.fileno()
            self._term_old = termios.tcgetattr(fd)
            new = termios.tcgetattr(fd)
            new[3] &= ~(termios.ECHO | termios.ICANON)
            termios.tcsetattr(fd, termios.TCSANOW, new)
        except Exception:
            self._term_old = None
        self._old_term_handler = None
        if threading.current_thread() is threading.main_thread():
            def _on_term(*_: Any) -> None:
                raise SystemExit(143)
            try:
                self._old_term_handler = signal.signal(signal.SIGTERM, _on_term)
            except (ValueError, OSError):
                self._old_term_handler = None
        self.active = True
        atexit.register(self._restore)
        self._write("\x1b[?1049h\x1b[?25l\x1b[0m\x1b[2J")
        self.thread = threading.Thread(target=self._loop, name="optic-scene", daemon=True)
        self.thread.start()
        return self

    def __exit__(self, et: Any, ev: Any, tb: Any) -> None:
        if et is None:
            end = time.monotonic() + self.hold
            while time.monotonic() < end and self.thread.is_alive():
                time.sleep(0.05)
        self.stop.set()
        self.thread.join(2.0)
        self._restore()

    def _restore(self) -> None:
        if not self.active:
            return
        self.active = False
        self._write("\x1b[0m\x1b[?25h\x1b[?1049l")
        if self._term_old is not None:
            try:
                import termios

                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._term_old)
                termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
            except Exception:
                pass
        if self._old_term_handler is not None:
            try:
                signal.signal(signal.SIGTERM, self._old_term_handler)
            except (ValueError, OSError):
                pass
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os.dup2(self.saved[0], 1)
        os.dup2(self.saved[1], 2)
        for fd in (*self.saved, self.tty):
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            self.cap.seek(0)
            held = self.cap.read().decode("utf-8", "replace")
            self.cap.close()
        except Exception:
            held = ""
        if held.strip():
            sys.stdout.write(held if held.endswith("\n") else held + "\n")
            sys.stdout.flush()

    def _probe(self, probe: Optional[Callable[[], Tuple[int, bool]]]) -> Optional[Tuple[int, bool]]:
        now = time.monotonic()
        if probe is None:
            return None
        if now - self._probe_at > 0.5:
            self._probe_at = now
            try:
                got, busy = probe()
            except Exception:
                got, busy = 0, False
            if got != self._last_bytes:
                self._last_bytes, self._still_since = got, now
            self._probe_val = (got, busy or now - self._still_since < 4.0)
        return self._probe_val

    def _loop(self) -> None:
        t0 = time.monotonic()
        scene: Optional[Scene] = None
        prev: Optional[List[List[Cell]]] = None
        aspect = _cell_aspect(self.tty)
        while not self.stop.is_set():
            start = time.monotonic()
            t = start - t0
            try:
                cols, rows = os.get_terminal_size(self.tty)
            except OSError:
                cols, rows = 80, 24
            label, total, probe, state, elapsed = self.status.snapshot()
            got = None
            pv = self._probe(probe)
            if pv is not None:
                got, busy = pv
                if total and not busy and got >= total * 0.9:
                    label, got = "Calibrating", None
            try:
                if cols < Scene.MIN[0] or rows < Scene.MIN[1]:
                    line = "%s  %s" % (self.title, label)
                    self._write("\x1b[0m\x1b[2J\x1b[%d;%dH%s" % (rows // 2 + 1, max(1, (cols - len(line)) // 2 + 1), line[:cols]))
                    scene, prev = None, None
                else:
                    if scene is None or (scene.cols, scene.rows) != (cols, rows):
                        scene = Scene(cols, rows, truecolor=self.tc, woven=prev is not None or t > 3.0, born=t,
                                      title=self.title, aspect=aspect)
                        prev = blank_grid(cols, rows)
                        self._write("\x1b[0m\x1b[2J")
                    grid = scene.render(t, {"label": label, "got": got, "total": total, "elapsed": elapsed}, state)
                    self._write(diff(prev, grid, self.ink))
                    prev = grid
            except Exception:
                pass  # a painting error must never break the work underneath
            fast = scene is not None and not scene.woven and t - scene.born < Scene.WEAVE + 0.4
            self.stop.wait(max(0.005, (1 / 30.0 if fast else 1 / 12.0) - (time.monotonic() - start)))


# ── what the commands call ───────────────────────────────────────────────
def _step_for(msg: str, custom_model: bool) -> Tuple[str, Optional[float], bool]:
    m = msg.strip().rstrip("…").strip()
    low = m.lower()
    if low.startswith("creating a private python"):
        return "Python environment", None, False
    if low.startswith("installing pytorch"):
        return "PyTorch and Transformers", None, False
    if low.startswith("downloading and calibrating"):
        gb = re.search(r"about ([\d.]+) GB", m)
        return "First-impressions model", (float(gb.group(1)) * 1e9 if gb and not custom_model else None), True
    return m[:60], None, False


def _hub_probe(hub: Optional[Path], model_id: str) -> Optional[Callable[[], Tuple[int, bool]]]:
    if hub is None or "/" not in model_id:
        return None
    blobs = Path(hub) / ("models--" + model_id.replace("/", "--")) / "blobs"

    def probe() -> Tuple[int, bool]:
        got, busy = 0, False
        try:
            for p in blobs.iterdir():
                try:
                    got += p.stat().st_size
                except OSError:
                    continue
                busy = busy or p.name.endswith(".incomplete")
        except OSError:
            pass
        return got, busy

    return probe


def run_setup(steer: Any, model_id: Optional[str] = None) -> bool:
    """`hermes optic setup`: the scene on a terminal, the old plain lines anywhere else."""
    if not scene_ok():
        res = steer.setup_local_model(model_id)
        print("Local model ready." if res.get("ok") else f"Setup failed: {res.get('error')}")
        return bool(res.get("ok"))
    default = getattr(steer, "DEFAULT_STEERING_MODEL", "")
    target = model_id or default
    try:
        hub = steer._hf_hub_dir()
    except Exception:
        hub = None
    status = Status("Getting ready")

    def log(msg: str) -> None:
        label, total, is_model = _step_for(str(msg), bool(model_id) and model_id != default)
        status.step(label, total, _hub_probe(hub, target) if is_model else None)

    res: Dict[str, Any] = {}
    try:
        with Theatre(status):
            try:
                res = steer.setup_local_model(model_id, log=log) or {}
            except Exception as e:  # a failed pip or venv step
                res = {"ok": False, "error": str(e)}
            ok = bool(res.get("ok"))
            status.finish(ok, "Local model ready" if ok else "Setup failed")
    except KeyboardInterrupt:
        print("Stopped. Run it again to pick up where it left off.")
        return False
    if res.get("ok"):
        print("Local model ready.")
        return True
    print(f"Setup failed: {res.get('error')}")
    return False


def with_scene(label: str, work: Callable[[], Any], *, enabled: bool = True) -> Any:
    """Run `work` under the scene. Returns what work returns."""
    if not enabled or not scene_ok():
        return work()
    status = Status(label)
    with Theatre(status, hold=0.6, title="Optic"):
        result = work()
        status.finish(True, "Done")
    return result


# ── python3 cli_scene.py [run] ───────────────────────────────────────────
def _demo(argv: Sequence[str]) -> None:
    if "run" in argv:
        with_scene("Reading your footprint", lambda: time.sleep(12))
        print("(demo) The readout would print here.")
        return
    tmp = Path(tempfile.mkdtemp(prefix="optic-scene-"))

    class _Steer:
        DEFAULT_STEERING_MODEL = "demo/model"

        @staticmethod
        def _hf_hub_dir() -> Path:
            return tmp

        @staticmethod
        def setup_local_model(model_id: Optional[str] = None, *, log: Callable[[str], None] = print) -> Dict[str, Any]:
            log("Creating a private Python environment at ~/.hermes/… …")
            time.sleep(3.0)
            log("Installing PyTorch and Transformers (about 1 GB, one time) …")
            time.sleep(4.0)
            log("Downloading and calibrating demo/model (about 3 GB for the default model, one time) …")
            blob = tmp / "models--demo--model" / "blobs"
            blob.mkdir(parents=True, exist_ok=True)
            f = blob / "weights.incomplete"
            for k in range(1, 61):
                with open(f, "ab") as fh:
                    fh.truncate(int(3.09e9 * k / 60))
                time.sleep(0.25)
            f.rename(blob / "weights")
            time.sleep(4.5)
            return {"ok": True}

    try:
        run_setup(_Steer())
    finally:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    _demo(sys.argv[1:])
