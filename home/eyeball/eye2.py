#!/usr/bin/env nix-shell
#! nix-shell -i python3 -p "python3.withPackages (ps: [ ps.numpy ])"
"""
eye2.py - an ink-drawn eye with three spikes beneath it, dim purple on black.

Keys: q quit.  Run fullscreen in Alacritty (24-bit colour).

The eye starts shut and opens over the first ~10 seconds (CLOSED_HOLD, OPEN_TIME).

Structure, so later features can slot in:
  drawing space   x to the right, y downward, eye half-width = 1
  Stroke          the shape primitive: a pen line that reports each cell's distance
                  from its edge, so lines can fade out (helpers: line, curve, broken_*)
  SHAPES          the parts of the picture that never move, as named strokes
  upper_shapes()  the strokes riding on the upper lid, for a given openness
  openness(t)     0 = shut, 1 = open; the upper lid comes down to the lower one
  DECAY           where the lower lid degenerates into the three spikes
  InkLayer        '#' lines fading through sparser characters to black
  InnerFadeLayer  inside of the lids: a broken gradient fading to black mid-eye
  IrisLayer       the fibre iris dissolving at its edge, dark pupil, glare
  RainLayer       sparse cmatrix-style rain, almost black, behind everything
  (layers run in that order; the still parts are cached until the terminal is
  resized, the lid-dependent parts only change while the eye is opening)
  render()        maps terminal cells into drawing space, runs the layers,
                  turns inked cells into coloured glyphs
  Screen          writes frames to the terminal, sending only what changed

The iris pattern and choose_glyph() are ported from the "ASCII Eye" Obsidian plugin by
raznznzosoded (https://github.com/raznznzosoded/eye-cli-visual-for-obisidan),
MIT License, Copyright (c) 2026 raznznzosoded - full notice at the bottom.
"""
import os
import select
import signal
import sys
import termios
import time
import tty

import numpy as np

# --------------------------------------------------------------------------
# Look
# --------------------------------------------------------------------------
GLYPH = "#"                    # one character for every inked cell
BACKGROUND = (0, 0, 0)
LINE_INK = (62, 42, 106)       # eyelids, spikes and strands (was 98, 66, 166)
INNER_INK = LINE_INK           # gradient inside the lids; kept no brighter than the lids
# soft outer edge: only the side of the lids that faces the background (the inside
# of the eye keeps its crisp edge). OUTER_FADE = 1 and OUTER_SOFTEN = 0 is the old look.
OUTER_FADE = 2.0               # how far the outer edge fades into black (x the normal fade)
OUTER_SOFTEN = 0.015           # how much of the solid outer edge breaks up into the fade
                               # (drawing units; the lids are about 0.03-0.06 thick)
# background rain: sparse, dark purple, almost black
RAIN_DENSITY = 0.10            # share of columns with a drop on screen at once (0-1);
                               # 0.05 = very sparse, 0.25 = busy
RAIN_BRIGHTNESS = 1.0          # multiplies both colours below: 0.5 = dimmer, 2.0 = brighter
RAIN_HEAD = (40, 26, 70)       # the leading character of each drop
RAIN_TAIL = (12, 8, 22)        # the end of its trail
RAIN_SPEED = (4.0, 10.0)       # rows per second, slowest and fastest drops
RAIN_LENGTH = (5, 16)          # trail length in rows, shortest and longest
RAIN_FLICKER = 1.5             # how often a trail character changes, per second
# opening at launch
CLOSED_HOLD = 2.0              # seconds the eye stays shut
OPEN_TIME = 8.0                # seconds it then takes to open (fully open at 10 s)
# the iris is the one place with brightness variation, all in purples
IRIS_COLOURS = {
    "fiber": (172, 120, 255),  # main iris colour (the earlier "violet" iris)
    "deep": (118, 78, 222),    # the darker fibres
    "glare": (240, 225, 255),  # glints: pale lavender
}
CELL_ASPECT = 2.0              # terminal cell height / width
VIEW = (-1.25, 1.25, -0.78, 1.32)   # x0, x1, y0, y1 of drawing space kept on screen
FILL = 0.92                    # how much of the screen the view may use


# --------------------------------------------------------------------------
# Shape primitives
# Each shape reports, for every cell, how far the cell is outside it ("excess",
# negative = inside). That distance is what lets lines fade out instead of stopping.
# --------------------------------------------------------------------------
class Stroke:
    """A pen line through points, with a half-thickness at each point. `fade` is how
    far (in drawing units) the line's halo of sparser characters reaches."""

    def __init__(self, points, widths, fade=0.07):
        self.p = np.asarray(points, dtype=np.float64)
        self.w = np.array(np.broadcast_to(np.asarray(widths, dtype=np.float64), (len(self.p),)))
        self.fade = fade

    def excess(self, x, y):
        e = np.full(x.shape, np.inf)
        for (ax, ay), (bx, by), wa, wb in zip(self.p[:-1], self.p[1:], self.w[:-1], self.w[1:]):
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy or 1e-12
            t = np.clip(((x - ax) * vx + (y - ay) * vy) / L2, 0, 1)
            d = np.hypot(x - (ax + t * vx), y - (ay + t * vy))
            e = np.minimum(e, d - (wa + (wb - wa) * t))
        return e


def line(a, b, w0, w1=None, fade=0.07):
    return Stroke([a, b], [w0, w0 if w1 is None else w1], fade)


def curve(f, x0, x1, width, n=48, fade=0.07):
    """Stroke along y = f(x); width may be a function of x."""
    xs = np.linspace(x0, x1, n)
    ws = width(xs) if callable(width) else np.full(n, width)
    return Stroke(np.c_[xs, f(xs)], ws, fade)


def broken_curve(f, x0, x1, width, pieces, seed, fade=0.03):
    """A thin hand-drawn line along y = f(x) that keeps breaking off."""
    rng = np.random.default_rng(seed)
    edges = np.linspace(x0, x1, pieces + 1)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        keep = rng.uniform(0.35, 0.85)                 # how much of this piece is drawn
        s = a + rng.uniform(0, 1 - keep) * (b - a)
        out.append(curve(f, s, s + keep * (b - a), width, n=8, fade=fade))
    return out


def broken_line(a, b, width, pieces, seed, wobble=0.012, fade=0.03):
    """A thin straight line that keeps breaking off, with a little sideways jitter."""
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    nrm = np.array([-d[1], d[0]]) / np.hypot(*d)
    out = []
    for k in range(pieces):
        keep = rng.uniform(0.35, 0.85)
        s0 = (k + rng.uniform(0, 1 - keep)) / pieces
        s1 = s0 + keep / pieces
        j0, j1 = rng.uniform(-wobble, wobble, 2)
        out.append(line(a + d * s0 + nrm * j0, a + d * s1 + nrm * j1, width, fade=fade))
    return out


# --------------------------------------------------------------------------
# The picture (original drawing of the motif: eye, round iris, three spikes)
# --------------------------------------------------------------------------
EYE_Y = -0.08                              # vertical position of the eye corners
IRIS_C = (0.0, -0.13)                      # iris centre (move this to make it look around)
IRIS_R = 0.36                              # iris radius; its edge dissolves into the eye


def lower_lid(x):
    return EYE_Y + 0.36 * np.maximum(0.0, 1 - x * x) ** 0.85


def upper_lid(x, o=1.0):
    """Upper lid at openness o: 1 = open (the original curve), 0 = resting on the
    lower lid. Only the upper lid moves, so the spikes stay put."""
    return lower_lid(x) - 0.88 * o * np.maximum(0.0, 1 - x * x) ** 0.85


def openness(t):
    """0 while shut, then opens slowly: gentle start, fastest midway, settling at the end."""
    p = min(max((t - CLOSED_HOLD) / OPEN_TIME, 0.0), 1.0)
    return p * p * (3 - 2 * p)


SPIKES = {            # top, tip, half-width at top, at tip
    "c": ((0.0, 0.40), (0.0, 1.22), 0.075, 0.015),
    "l": ((-0.34, 0.36), (-0.60, 0.88), 0.050, 0.010),
    "r": ((0.34, 0.36), (0.60, 0.88), 0.050, 0.010),
}
# where the lid falls apart into the spikes: one soft blob per spike root
DECAY = [(0.0, 0.37, 0.13, 0.10), (-0.33, 0.34, 0.12, 0.10), (0.33, 0.34, 0.12, 0.10)]


def decay(x, y):
    D = np.zeros(x.shape)
    for cx, cy, sx, sy in DECAY:
        D = np.maximum(D, np.exp(-((x - cx) / sx) ** 2 - ((y - cy) / sy) ** 2))
    return D


def upper_shapes(o):
    """The strokes that ride on the upper lid, for openness o."""
    return {
        # heavier in the middle, thinning into the corners
        "upper_lid": curve(lambda x: upper_lid(x, o), -1.0, 1.0, lambda x: 0.032 + 0.030 * (1 - x * x)),
        # loose sketch lines riding along it
        "sketch_1": curve(lambda x: upper_lid(x, o) - 0.10, -0.92, -0.38, 0.014, fade=0.035),
        "sketch_2": curve(lambda x: upper_lid(x, o) - 0.08, 0.50, 0.95, 0.014, fade=0.035),
    }


def build_shapes():
    """Everything that stays still while the eye opens."""
    s = {
        "lower_lid": curve(lower_lid, -1.0, 1.0, lambda x: 0.028 + 0.020 * (1 - x * x)),
        "corner_l": line((-1.0, EYE_Y), (-1.13, EYE_Y + 0.05), 0.030, 0.010),
        "corner_r": line((1.0, EYE_Y), (1.14, EYE_Y - 0.06), 0.030, 0.010),
        "sketch_3": curve(lambda x: lower_lid(x) + 0.08, -0.80, -0.45, 0.012, fade=0.035),
    }
    for name, (top, tip, w0, w1) in SPIKES.items():
        s[f"spike_{name}"] = line(top, tip, w0, w1)
    # thin broken lines clinging to the lower lid where it degenerates ...
    for i, piece in enumerate(broken_curve(lambda x: lower_lid(x) + 0.055, -0.58, 0.58, 0.010, 7, 11)
                              + broken_curve(lambda x: lower_lid(x) + 0.10, -0.45, 0.45, 0.008, 5, 12)):
        s[f"lid_strand_{i}"] = piece
    # ... and to each spike, on both sides
    k = 0
    for name, (top, tip, w0, w1) in SPIKES.items():
        a, b = np.array(top), np.array(tip)
        d = (b - a) / np.hypot(*(b - a))
        nrm = np.array([-d[1], d[0]])
        for side, gap, seed in [(1, 0.035, 1), (-1, 0.035, 2), (1, 0.075, 3), (-1, 0.080, 4)]:
            off = nrm * side * (w0 + gap)
            end = 0.9 if gap < 0.05 else 0.65                 # outer strands are shorter
            for piece in broken_line(a + off + d * 0.03, a + (b - a) * end + nrm * side * (w1 + gap),
                                     0.009, 4, seed + 10 * k):
                s[f"spike_strand_{k}"] = piece
                k += 1
    return s


SHAPES = build_shapes()


# --------------------------------------------------------------------------
# Layers. Each paints into the character / colour arrays; ctx carries shared
# per-frame data (cell indices, which cells are solid line).
# --------------------------------------------------------------------------
def cell_hash(a, b):
    n = np.sin(a * 127.1 + b * 311.7) * 43758.5453
    return n - np.floor(n)


FADE_RAMP = np.array(list("%+=:;.,."))      # dense -> sparse as a line fades out


class InkLayer:
    """Solid '#' lines that fade through sparser, smaller characters to black. In the
    DECAY zone the lines thin out, break up and shed loose characters."""

    def __init__(self, shapes, moving=upper_shapes):
        self.shapes, self.moving = shapes, moving      # still strokes; o -> moving strokes
        self.base, self.cache_key, self.cache = None, None, None

    def paint(self, chars, colours, drawn, x, y, t, ctx):
        if self.base is None or self.base[1].shape != x.shape:
            self.base = self._still(x, y, ctx)
        key = (x.shape, ctx["open"])
        if key != self.cache_key:
            self.cache, self.cache_key = self._compute(x, y, ctx["open"]), key
        on, ch, col, core = self.cache
        chars[on], colours[on], drawn[on] = ch[on], col[on], True
        ctx["core"] = core

    OUTLINE = ("upper_lid", "lower_lid", "corner_l", "corner_r")   # the eye's border

    @staticmethod
    def _add(fields, name, shape, x, y):
        """Fold one stroke into the distance fields, in fade widths. Outline strokes
        get two versions: the normal one (used inside the eye opening) and a softer
        one for the side facing the background, whose solid edge is pulled in by
        OUTER_SOFTEN and whose fade reaches OUTER_FADE times as far."""
        other, inner, outer = fields
        e = shape.excess(x, y)
        if name in InkLayer.OUTLINE:
            inner = np.minimum(inner, e / shape.fade)
            outer = np.minimum(outer, (e + OUTER_SOFTEN) / (shape.fade * OUTER_FADE))
        else:
            other = np.minimum(other, e / shape.fade)
        return other, inner, outer

    def _still(self, x, y, ctx):
        """Distance fields of the strokes that never move, plus per-cell noise."""
        fields = tuple(np.full(x.shape, np.inf) for _ in range(3))
        for name, shape in self.shapes.items():
            fields = self._add(fields, name, shape, x, y)
        n = cell_hash(ctx["C"], ctx["R"])
        n2 = cell_hash(ctx["C"] * 1.7 + 31.0, ctx["R"] * 2.3 + 7.0)
        return fields, n, n2, decay(x, y)

    def _compute(self, x, y, o):
        fields, n, n2, D = self.base
        # the upper-lid strokes only matter in a band around where the lid is now
        reach = 0.30 + 0.20 * max(OUTER_FADE, 1.0)
        top = EYE_Y + 0.36 - 0.88 * o - 0.10 - reach
        band = (y > top) & (y < EYE_Y + 0.36 + reach) & (np.abs(x) < 1.5)
        xb, yb = x[band], y[band]
        fb = tuple(f[band] for f in fields)
        for name, shape in self.moving(o).items():
            fb = self._add(fb, name, shape, xb, yb)
        other, inner, outer = (f.copy() for f in fields)
        other[band], inner[band], outer[band] = fb
        # distance from the nearest line, in fade widths: the outline uses its soft
        # version everywhere outside the eye opening, its crisp one inside it
        fc = np.minimum(other, np.where(inside_eye(x, y, o), inner, outer))
        fc = fc + 0.5 * D                                # lines are thinner in the decay zone
        core = (fc < 0) & (n2 >= 0.55 * D)               # ... and solid parts drop out
        f = np.where(fc < 0, 0.45, fc / (1 + 1.5 * D))   # dropped cells become loose bits;
        halo = ~core & (f < 1) & (n < 0.85 * np.clip(1 - f, 0, 1) ** 1.6)   # debris spreads wider there
        ch = np.where(core, np.where((D > 0.35) & (n2 < D), np.where(n < 0.5, "%", "+"), GLYPH),
                      FADE_RAMP[np.clip((f * len(FADE_RAMP)).astype(int), 0, len(FADE_RAMP) - 1)])
        bright = np.where(core, 1 - 0.30 * D, (1 - 0.80 * f) * (1 - 0.35 * D))
        col = (np.array(LINE_INK, float) * bright[..., None]).astype(np.uint8)
        return core | halo, ch, col, core


def inside_eye(x, y, o=1.0):
    return (np.abs(x) < 1) & (y > upper_lid(x, o)) & (y < lower_lid(x))


class InnerFadeLayer:
    """The inside of the eyelids: a broken-down gradient that starts dense against both
    lids and thins out, through smaller and dimmer characters, to black along the
    middle of the eye. Density also varies in uneven patches along the lids, and the
    lower lid's gradient is weaker where it decays into the spikes."""

    RAMP = np.array(list("%+=:;.,."))       # against the lid -> towards the middle

    def __init__(self, strength=1.0, falloff=0.85):
        self.strength, self.falloff = strength, falloff    # peak density, how fast it thins
        self.cache_key, self.cache = None, None

    def paint(self, chars, colours, drawn, x, y, t, ctx):
        key = (x.shape, ctx["open"])
        if key != self.cache_key:
            self.cache_key = key
            n = cell_hash(ctx["C"] * 0.73 + 5.0, ctx["R"] * 1.31 + 19.0)
            n2 = cell_hash(ctx["C"] * 2.9 + 3.0, ctx["R"] * 0.57 + 41.0)
            up, lo = upper_lid(x, ctx["open"]), lower_lid(x)
            half = np.maximum((lo - up) / 2, 1e-6)
            wall = np.minimum(y - up, lo - y)                  # distance to the nearer lid
            u = np.clip(wall / half, 0, 1)                     # 0 at a lid, 1 in the middle
            lower = y > (up + lo) / 2
            patch = 0.60 + 0.40 * cell_hash(np.floor(x * 9) + 50 * lower, 3.0)  # uneven chunks
            p = self.strength * (1 - u) ** self.falloff * patch
            p *= np.where(lower, 1 - 0.45 * decay(x, y), 1.0)
            r = np.hypot(x - IRIS_C[0], y - IRIS_C[1])
            p += 0.16 * np.exp(-((r - IRIS_R) / 0.035) ** 2)   # a few round the iris edge
            on = ctx["eye"] & (n < p)
            g = np.clip(u + (n2 - 0.5) * 0.25, 0, 0.999)       # roughen the glyph steps
            ch = self.RAMP[(g * len(self.RAMP)).astype(int)]
            col = (np.array(INNER_INK, float) * np.clip(0.95 - 0.8 * u, 0.12, 1)[..., None]).astype(np.uint8)
            self.cache = (on, ch, col)
        on, ch, col = self.cache
        on = on & ~drawn                                       # never over the lid lines
        chars[on], colours[on], drawn[on] = ch[on], col[on], True


def choose_glyph(tone, angle, noise):
    """Sparse marks for dark tones, dense ones for bright (from the ASCII Eye plugin)."""
    horiz = np.abs(np.cos(angle)) > 0.55
    conds = [tone < .16, tone < .28, tone < .40, tone < .52, tone < .68, tone < .82]
    choices = [np.full(tone.shape, "."), np.where(horiz, "-", "_"),
               np.where(noise > .50, ":", "."), np.where(noise > .55, "+", ":"),
               np.where(noise > .55, "x", "+"), np.where(noise > .55, "X", "x")]
    return np.select(conds, choices, np.where(noise > .7, "*", np.where(noise > .35, "#", "%")))


class IrisLayer:
    """The iris from earlier: the ASCII Eye plugin's fibre iris (radial streaks drawn
    with - | / \\ glyphs, fine fibres, concentric rings, a dark rim and a collar round
    the pupil), with every fibre given its own brightness. No outline: past
    BLEND_START its characters thin out and dim, so it dissolves into the eye.
    Inside: a dark pupil with a glare spot, plus a second glint on the iris. The lids
    cover it, so it only appears inside the eye opening.

    The plugin works in units where the iris radius is 0.46; drawing units are
    rescaled to that so its numbers can be used as they are."""

    PLUGIN_IRIS_R = 0.46
    BLEND_START, BLEND_END = 0.36, 0.56      # plugin units

    def __init__(self, center=IRIS_C, radius=IRIS_R):
        self.center, self.radius = center, radius
        self.cache_key, self.cache = None, None

    def paint(self, chars, colours, drawn, x, y, t, ctx):
        key = (x.shape, self.center, self.radius)
        if key != self.cache_key:
            self.cache, self.cache_key = self._compute(x, y, ctx), key
        solid, ch, col, on = self.cache
        visible = ctx["eye"] & ~ctx["core"]             # the lids cover it as they move
        solid = solid & visible
        on = on & visible
        chars[solid], drawn[solid] = " ", False         # nothing shows through the iris itself
        chars[on], colours[on], drawn[on] = ch[on], col[on], True

    def _compute(self, x, y, ctx):
        k = self.radius / self.PLUGIN_IRIS_R
        dx, dy = (x - self.center[0]) / k, (y - self.center[1]) / k
        r, ang = np.hypot(dx, dy), np.arctan2(dy, dx)
        eye = np.ones(x.shape, bool)       # the eye opening is applied per frame in paint()
        n = cell_hash(ctx["C"] * 1.13 + 2.0, ctx["R"] * 0.87 + 13.0)
        hi = np.array(IRIS_COLOURS["glare"], float)

        # pupil: dark, with a glare spot up and to the left
        pupil = r < 0.16
        glare = np.exp(-((dx + .048) ** 2 + (dy + .058) ** 2) / .0012)
        glare_on = eye & pupil & (glare >= 0.09)

        # how solid the iris is: 1 inside, thinning to 0 across the blend band
        keep = np.clip((self.BLEND_END - r) / (self.BLEND_END - self.BLEND_START), 0, 1)
        iris = eye & ~pupil & (r < self.BLEND_END) & (n < keep ** 1.3)

        # iris fibres (plugin formulas)
        fibers = 0.5 + 0.5 * np.sin(ang * 43 + np.sin(ang * 17) * 2.1 + r * 2)
        fine = 0.5 + 0.5 * np.sin(ang * 91 + r * 4)
        ring = np.sin(r * 46 + ang * 3)
        rim = np.exp(-(((r - .45) / .024) ** 2))
        collar = np.exp(-(((r - .185) / .032) ** 2))
        illum = 0.22 * np.sin(ang) + 0.12 * np.cos(ang + 1.1)
        glint = np.exp(-((dx + .105) ** 2 + (dy + .115) ** 2) / .0011)
        light = np.clip(.24 + fibers * .45 + fine * .22 + ring * .10 + illum
                        - rim * .45 - collar * .16 + glint * .65, 0, 1)
        # each angular streak gets its own brightness; a few run hot
        q = np.floor((ang + np.pi) / (2 * np.pi) * 86)
        v = cell_hash(q, 17.0)
        streak = (0.50 + 0.85 * v + 0.40 * (v > 0.9)) * (0.85 + 0.15 * np.sin(r * 31 + q * 1.3))
        streak = np.where(glint > .35, 1.0, streak)
        tone = np.clip((0.22 + light * np.minimum(streak, 1.2) * (0.50 + 70 / 180))
                       * (0.55 + 0.45 * keep), 0, 1)          # sparser glyphs near the edge
        c, s = np.abs(np.cos(ang)), np.abs(np.sin(ang))
        direction = np.where(c > .8, "-", np.where(s > .8, "|",
                             np.where(np.sin(ang) * np.cos(ang) > 0, "\\", "/")))
        ch = np.where(tone > 0.65, direction, choose_glyph(tone, ang, np.full(x.shape, 0.45)))
        ch = np.where(glare_on, "*", ch)

        # colour: fibre colour scaled by brightness; bright tones blend towards the glare colour
        base = np.where((fibers < 0.25)[..., None], np.array(IRIS_COLOURS["deep"], float),
                        np.array(IRIS_COLOURS["fiber"], float))
        lv = np.clip((0.32 + 0.68 * light) * streak * (0.96 + n * 0.04), 0, 1.6)
        mix = np.clip(np.maximum(0, lv - 0.42) * 0.8, 0, 1)[..., None]
        col = base * (0.45 + np.clip(lv, 0, 1)[..., None] * 0.55) * (1 - mix) + hi * mix
        col = np.where((glint > .35)[..., None], hi, col)
        col = col * (0.40 + 0.60 * keep)[..., None]                # dimmer towards the edge
        col = np.where(glare_on[..., None], hi * np.clip(glare, 0, 1)[..., None], col)

        solid = eye & (r < self.BLEND_START)
        return solid, ch, np.clip(col, 0, 255).astype(np.uint8), iris | glare_on


class RainLayer:
    """cmatrix-style rain: sparse columns of falling characters, the leading one
    brightest, the trail fading to almost black. It runs last but only fills empty
    cells outside the eye opening, so it always sits behind the drawing."""

    CHARS = np.array(list("abcdefghijklmnopqrstuvwxyz0123456789$%&*+=<>?"))

    def __init__(self, seed=7):
        self.rng = np.random.default_rng(seed)
        self.size, self.last_t = None, None
        self.head_c = np.clip(np.array(RAIN_HEAD, float) * RAIN_BRIGHTNESS, 0, 255)
        self.tail_c = np.clip(np.array(RAIN_TAIL, float) * RAIN_BRIGHTNESS, 0, 255)

    def _gap(self, rows, length, n):
        """Rows of empty space before a column's next drop, set by RAIN_DENSITY."""
        mean = (rows + length) * (1 / max(RAIN_DENSITY, 1e-3) - 1)
        return mean * self.rng.uniform(0.5, 1.5, n)

    def _reset(self, cols, rows):
        rng = self.rng
        self.size = (cols, rows)
        self.speed = rng.uniform(*RAIN_SPEED, cols)
        self.length = rng.integers(RAIN_LENGTH[0], RAIN_LENGTH[1] + 1, cols).astype(float)
        cycle = rows + self.length + self._gap(rows, self.length, cols)
        self.head = rows + self.length - rng.uniform(0, cycle)   # spread drops out at the start

    def paint(self, chars, colours, drawn, x, y, t, ctx):
        rows, cols = chars.shape
        if self.size != (cols, rows):
            self._reset(cols, rows)
            self.last_t = t
        dt = min(max(t - self.last_t, 0.0), 0.1)
        self.last_t = t
        self.head += self.speed * dt
        done = self.head - self.length > rows                    # drop has left the screen
        if done.any():
            k = int(done.sum())
            self.speed[done] = self.rng.uniform(*RAIN_SPEED, k)
            self.length[done] = self.rng.integers(RAIN_LENGTH[0], RAIN_LENGTH[1] + 1, k)
            self.head[done] = -self._gap(rows, self.length[done], k)

        d = np.floor(self.head)[None, :] - ctx["R"]              # rows behind the head
        on = (d >= 0) & (d < self.length[None, :]) & ~drawn & ~ctx["eye"]
        if not on.any():
            return
        b = np.clip(1 - d / self.length[None, :], 0, 1) ** 1.5   # 1 at the head, 0 at the tail
        col = self.tail_c + (self.head_c - self.tail_c) * b[..., None]
        tick = np.floor(t * RAIN_FLICKER + cell_hash(ctx["C"], 3.0) * 7)
        idx = (cell_hash(ctx["C"] * 1.3 + tick * 0.71, ctx["R"] * 0.9 + tick * 1.37)
               * len(self.CHARS)).astype(int) % len(self.CHARS)
        chars[on] = self.CHARS[idx[on]]
        colours[on] = col[on].astype(np.uint8)
        drawn[on] = True


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------
def render(cols, rows, layers, t=0.0):
    """Return (chars, colours, drawn) arrays the size of the terminal."""
    x0, x1, y0, y1 = VIEW
    W, H = float(cols), rows * CELL_ASPECT                 # screen in "column widths"
    scale = FILL * min(W / (x1 - x0), H / (y1 - y0))       # columns per drawing unit
    C, R = np.meshgrid(np.arange(cols, dtype=np.float64), np.arange(rows, dtype=np.float64))
    x = (C + 0.5 - W / 2) / scale + (x0 + x1) / 2
    y = ((R + 0.5) * CELL_ASPECT - H / 2) / scale + (y0 + y1) / 2

    chars = np.full((rows, cols), " ", dtype="<U1")
    colours = np.zeros((rows, cols, 3), dtype=np.uint8)
    drawn = np.zeros((rows, cols), dtype=bool)
    o = openness(t)
    ctx = {"C": C, "R": R, "core": np.zeros((rows, cols), dtype=bool),
           "open": o, "eye": inside_eye(x, y, o)}
    for layer in layers:                                   # later layers paint on top
        layer.paint(chars, colours, drawn, x, y, t, ctx)
    return chars, colours, drawn


class Screen:
    """Writes frames, re-sending only the cells that changed since the last one."""

    def __init__(self, out):
        self.out, self.prev = out, None
        self.bg = "\x1b[48;2;%d;%d;%dm" % BACKGROUND

    def draw(self, chars, colours, drawn):
        packed = (colours[..., 0].astype(np.int32) << 16) | (colours[..., 1].astype(np.int32) << 8) | colours[..., 2]
        packed = np.where(drawn, packed, -1)
        full = self.prev is None or self.prev[0].shape != chars.shape
        changed = np.ones(chars.shape, bool) if full else (chars != self.prev[0]) | (packed != self.prev[1])
        self.prev = (chars, packed)
        parts = [self.bg, "\x1b[2J"] if full else [self.bg]
        for r in np.nonzero(changed.any(axis=1))[0]:
            cs = np.nonzero(changed[r])[0]
            parts.append(f"\x1b[{r + 1};{cs[0] + 1}H")
            last = None
            for c in range(cs[0], cs[-1] + 1):
                p = int(packed[r, c])
                if p >= 0 and p != last:
                    parts.append(f"\x1b[38;2;{p >> 16};{(p >> 8) & 255};{p & 255}m")
                    last = p
                parts.append(chars[r, c])
        self.out.write("".join(parts))
        self.out.flush()


# --------------------------------------------------------------------------
# Main loop
# --------------------------------------------------------------------------
def main():
    layers = [InkLayer(SHAPES), InnerFadeLayer(), IrisLayer(), RainLayer()]
    out = sys.stdout
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)

    def restore(*_):
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        out.flush()

    signal.signal(signal.SIGTERM, lambda *_: (restore(), sys.exit(0)))
    signal.signal(signal.SIGHUP, lambda *_: (restore(), sys.exit(0)))
    tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l")
    screen = Screen(out)
    start = time.monotonic()
    try:
        while True:
            if select.select([sys.stdin], [], [], 0)[0] and sys.stdin.read(1) in ("q", "Q", "\x1b"):
                break
            cols, rows = os.get_terminal_size()
            screen.draw(*render(cols, rows, layers, time.monotonic() - start))
            time.sleep(1 / 30)
    except KeyboardInterrupt:
        pass
    finally:
        restore()


if __name__ == "__main__":
    main()

# --------------------------------------------------------------------------
# MIT License
#
# Copyright (c) 2026 raznznzosoded
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
# --------------------------------------------------------------------------
