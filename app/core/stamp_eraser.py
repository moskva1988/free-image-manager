"""Paint out a date a camera printed on a photo, in the place the person marked.

Nothing here looks for dates by itself: where to erase is always marked by
hand (one photo, or the same places on every photo).

How it works
  * Inside the marked rectangle, a printed date is a row of glyphs of one
    height and exactly one colour. It is traced by its colour, glyph by glyph
    along its line. Where the rectangle has no such row, all of it is erased.
  * Only the glyph strokes are erased, not the rectangle around them: the
    photo between the digits stays real, which is what makes the repair hard
    to see.
  * The strokes are filled by frequency-selective reconstruction, which
    continues the texture and the lines under the digits.

Images are numpy RGB arrays (H×W×3, uint8), upright and at full resolution.
"""

from __future__ import annotations

import json
import os
from collections import OrderedDict
from dataclasses import dataclass, replace

import cv2
import numpy as np

DEFAULT_TOLERANCE = 40          # colour distance in which glyph pixels count as the stamp's colour
_CACHE_BYTES = 160 * 1024 * 1024
_FILL_PIXELS = 60_000           # more erased pixels than this are repaired on a smaller copy


@dataclass
class StampHit:
    box: tuple[int, int, int, int]        # erased area (l, t, r, b)
    ink_box: tuple[int, int, int, int]    # the glyphs themselves
    glyph_h: int                          # height of the tallest glyph
    color: tuple[int, int, int]           # stamp colour, RGB
    region: tuple[int, int, int, int]     # padded area the patch replaces
    mask: np.ndarray                      # region-sized, 255 where erased
    patch: np.ndarray | None = None       # region-sized RGB with the stamp gone
    kind: str = "manual"                  # "manual" (this photo) | "shared" (every photo)
    index: int = -1                       # position in its list
    strokes: bool = True                  # False: the whole rectangle is erased

    @property
    def size(self) -> tuple[int, int]:
        l, t, r, b = self.ink_box
        return r - l, b - t


# ── Colour ────────────────────────────────────────────────────────────────────
def _similar(rgb: np.ndarray, color, tolerance: float) -> np.ndarray:
    """255 where a pixel is within ``tolerance`` of ``color`` (Lab distance,
    brightness counted at half weight — JPEG changes it the most)."""
    lab = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2LAB).astype(np.int16)
    ref = cv2.cvtColor(np.uint8([[list(color)]]), cv2.COLOR_RGB2LAB)[0, 0].astype(np.int16)
    d = lab - ref
    dist2 = (d[..., 0] // 2) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2
    return (dist2 <= tolerance * tolerance).astype(np.uint8) * 255


# ── Collecting the glyphs of one line ─────────────────────────────────────────
def _chain(stats: np.ndarray, seed: int, h0: float) -> list[int]:
    """Components that sit on the same text line as ``seed`` and follow one
    another without a gap wider than about a character and a half."""
    x, y, w, h = (int(v) for v in stats[seed, :4])
    top, bottom, left, right = y, y + h, x, x + w
    slack = 0.3 * h0
    candidates = []
    for i in range(1, len(stats)):
        cx, cy, cw, ch, area = (int(v) for v in stats[i])
        if i == seed or area < 3 or ch > 1.6 * h0 or cw > 6 * h0:
            continue
        if cy >= top - slack and cy + ch <= bottom + slack:
            candidates.append((cx, cx + cw, i))
    members = [seed]
    changed = True
    while changed:
        changed = False
        for item in list(candidates):
            cl, cr, i = item
            gap = max(cl - right, left - cr, 0)
            if gap <= 1.4 * h0:
                members.append(i)
                candidates.remove(item)
                left, right = min(left, cl), max(right, cr)
                changed = True
    return members


def _grow_line(rgb, color, seed_box, tolerance) -> StampHit | None:
    """Build the full stamp from one glyph at ``seed_box`` (l, t, r, b)."""
    H, W = rgb.shape[:2]
    sl, st, sr, sb = seed_box
    h0 = max(3, sb - st)
    line = (sl, st, sr, sb)
    strip_top = labels = members = None
    for _ in range(2):          # second pass uses the real line height
        l, t, r, b = line
        strip_top, strip_bottom = max(0, t - h0), min(H, b + h0)
        sim = _similar(rgb[strip_top:strip_bottom], color, tolerance)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(sim, 8)
        if n <= 1:
            return None
        inside = labels[max(0, st - strip_top):sb - strip_top, sl:sr]
        ids = inside[inside > 0]
        if ids.size == 0:
            return None
        seed = int(np.bincount(ids).argmax())
        members = _chain(stats, seed, h0)
        xs, ys = stats[members, 0], stats[members, 1]
        ws, hs = stats[members, 2], stats[members, 3]
        line = (int(xs.min()), int(ys.min()) + strip_top,
                int((xs + ws).max()), int((ys + hs).max()) + strip_top)
        h0 = int(hs.max())

    ink = np.isin(labels, members).astype(np.uint8) * 255
    # the colour as it is on the photo: what was asked for may come from a
    # smaller, blurred copy
    color = np.median(rgb[strip_top:strip_top + ink.shape[0]][ink > 0], axis=0)
    grow = max(2, round(0.08 * h0))     # covers the JPEG halo and a thin outline
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1))
    erased = cv2.dilate(ink, kernel)
    ys, xs = np.nonzero(erased)
    box = (int(xs.min()), int(ys.min()) + strip_top, int(xs.max()) + 1, int(ys.max()) + 1 + strip_top)

    pad = max(16, h0)
    region = (max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad))
    mask = np.zeros((region[3] - region[1], region[2] - region[0]), np.uint8)
    top = max(region[1], strip_top)
    bottom = min(region[3], strip_top + erased.shape[0])
    mask[top - region[1]:bottom - region[1], :] = \
        erased[top - strip_top:bottom - strip_top, region[0]:region[2]]
    return StampHit(box=box, ink_box=line, glyph_h=h0,
                    color=tuple(int(c) for c in color), region=region, mask=mask)


# ── Filling ───────────────────────────────────────────────────────────────────
def _inpaint(bgr: np.ndarray, mask: np.ndarray, radius: int) -> np.ndarray:
    try:
        out = np.zeros_like(bgr)
        # xphoto wants the opposite mask: non-zero marks pixels to keep
        cv2.xphoto.inpaint(bgr, cv2.bitwise_not(mask), out, cv2.xphoto.INPAINT_FSR_FAST)
        return out
    except Exception:           # contrib module missing or it refused the input
        return cv2.inpaint(bgr, mask, max(3, radius), cv2.INPAINT_TELEA)


def fill(rgb: np.ndarray, hit: StampHit) -> np.ndarray:
    """RGB patch for ``hit.region`` with the stamp painted out.

    The repair takes time in proportion to the number of erased pixels (about
    half a minute per million), so when there are more than ``_FILL_PIXELS``
    of them (a date on a very large photo, a big marked rectangle) it is done
    on a smaller copy and the result is enlarged."""
    l, t, r, b = hit.region
    bgr = np.ascontiguousarray(rgb[t:b, l:r, ::-1])
    h, w = hit.mask.shape
    k = min(1.0, (_FILL_PIXELS / max(1, cv2.countNonZero(hit.mask))) ** 0.5)
    if k < 1.0:
        size = (max(8, round(w * k)), max(8, round(h * k)))
        small = cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)
        small_mask = (cv2.resize(hit.mask, size, interpolation=cv2.INTER_AREA) > 0).astype(np.uint8) * 255
        out = _inpaint(small, small_mask, int(hit.glyph_h * k) // 12)
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC)
    else:
        out = _inpaint(bgr, hit.mask, hit.glyph_h // 12)
    out = np.where(hit.mask[..., None] > 0, out, bgr)
    return np.ascontiguousarray(out[..., ::-1])



# ── Glyphs inside a marked rectangle ──────────────────────────────────────────
def _text_lines(rgb: np.ndarray, hmin: float, hmax: float, min_glyphs: int,
                min_width: float = 0.0) -> list[tuple]:
    """Rows of same-height, same-colour glyphs in ``rgb``, at least
    ``min_width`` px wide.
    Returns [(colour RGB, glyph box (l, t, r, b), glyph count)], best first."""
    k = int(1.6 * hmax) | 1                       # wide enough to wipe the strokes out
    background = cv2.medianBlur(np.ascontiguousarray(rgb), max(3, k))
    lab = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2LAB).astype(np.int16)
    d = lab - cv2.cvtColor(background, cv2.COLOR_RGB2LAB).astype(np.int16)
    standout = ((d ** 2).sum(axis=2) > 30 * 30).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(standout, 8)

    glyphs = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        # up to 6 heights wide: neighbours can be joined by a scratch or by blur
        if not (hmin <= h <= hmax and 0.12 * h <= w <= 6 * h and area >= 0.12 * w * h):
            continue
        comp = (labels[y:y + h, x:x + w] == i).astype(np.uint8)
        core = cv2.erode(comp, np.ones((3, 3), np.uint8))
        pixels = lab[y:y + h, x:x + w][(core if core.sum() >= 4 else comp) > 0]
        glyphs.append((x, y, w, h, area, np.median(pixels, axis=0)))
    glyphs.sort(key=lambda g: -g[4])

    lines, used = [], set()
    for si, seed in enumerate(glyphs):
        if si in used:
            continue
        x, y, w, h, _area, colour = seed
        left, right, members = x, x + w, [si]
        changed = True
        while changed:
            changed = False
            for gi, (gx, gy, gw, gh, _ga, gc) in enumerate(glyphs):
                if gi in used or gi in members:
                    continue
                same_size = abs(gh - h) <= 0.25 * h and abs(gy - y) <= 0.25 * h
                # glyphs joined to something crossing them (a scratch, a seam):
                # taller, but spanning the line from top to bottom
                spans = gh <= 2.5 * h and gy <= y + 0.25 * h and gy + gh >= y + 0.75 * h
                if not (same_size or spans):
                    continue
                if ((gc - colour) ** 2).sum() > 24 * 24:
                    continue
                if max(gx - right, left - (gx + gw), 0) > 2.4 * h:
                    continue
                members.append(gi)
                left, right = min(left, gx), max(right, gx + gw)
                changed = True
        joined = sum(max(0, round(glyphs[m][2] / (0.62 * h)) - 1) for m in members)
        if len(members) + joined >= min_glyphs and right - left >= min_width:
            used.update(members)
            median_lab = np.median([glyphs[m][5] for m in members], axis=0)
            rgb_colour = cv2.cvtColor(np.uint8([[median_lab]]), cv2.COLOR_LAB2RGB)[0, 0]
            lines.append((tuple(int(c) for c in rgb_colour), (x, y, x + w, y + h), len(members)))
    lines.sort(key=lambda item: -item[2])
    return lines


# ── Areas the user marks ──────────────────────────────────────────────────────
# A marked area is tied to its nearest corner, so it can be reused on photos of
# another size (the same rule for every photo).
def rect_ref(box, width: int, height: int) -> dict:
    """A marked rectangle, tied to its nearest corner so it can be reused on
    photos of another size."""
    l, t, r, b = box
    right_side = (l + r) / 2 > width / 2
    bottom_side = (t + b) / 2 > height / 2
    return {
        "anchor": ("b" if bottom_side else "t") + ("r" if right_side else "l"),
        "dx": (width - r) if right_side else l,
        "dy": (height - b) if bottom_side else t,
        "w": r - l, "h": b - t, "long_side": max(width, height),
    }


def expected_box(ref: dict, width: int, height: int) -> tuple[int, int, int, int]:
    """Where the stamp of ``ref`` should be on a width×height photo."""
    s = max(width, height) / ref["long_side"]
    w, h, dx, dy = ref["w"] * s, ref["h"] * s, ref["dx"] * s, ref["dy"] * s
    left = width - dx - w if "r" in ref["anchor"] else dx
    top = height - dy - h if "b" in ref["anchor"] else dy
    return int(left), int(top), int(left + w), int(top + h)


def detect_in_rect(rgb: np.ndarray, box, tolerance: float = DEFAULT_TOLERANCE) -> StampHit | None:
    """What to erase for a rectangle the user marked: just the glyphs when the
    rectangle frames a line of text, otherwise the whole rectangle."""
    H, W = rgb.shape[:2]
    l, t, r, b = (int(v) for v in box)
    l, t, r, b = max(0, l), max(0, t), min(W, r), min(H, b)
    if r - l < 4 or b - t < 4:
        return None
    sub = rgb[t:b, l:r]
    # Text counts only when it is at least a fifth of the rectangle's height,
    # so 220 rows are enough to see it; a larger copy only takes longer.
    f = min(1.0, 1200 / (r - l), 220 / (b - t))
    small = sub if f == 1.0 else cv2.resize(
        sub, (int((r - l) * f), max(1, int((b - t) * f))), interpolation=cv2.INTER_AREA)
    # Text counts only if it fills the rectangle: at least half its width,
    # and what is traced from it must stay about the rectangle's own size.
    for colour, (gl, gt, gr, gb), _count in _text_lines(
            small, max(5, 0.22 * small.shape[0]), small.shape[0], 3,
            min_width=0.5 * small.shape[1]):
        seed = (int(gl / f) + l, int(gt / f) + t, int(gr / f) + 1 + l, int(gb / f) + 1 + t)
        hit = _grow_line(rgb, colour, seed, tolerance)
        if hit is not None and hit.size[1] <= 1.2 * (b - t) \
                and 0.5 * (r - l) <= hit.size[0] <= 2.5 * (r - l):
            return hit
    pad = max(16, min(b - t, 48))
    region = (max(0, l - pad), max(0, t - pad), min(W, r + pad), min(H, b + pad))
    mask = np.zeros((region[3] - region[1], region[2] - region[0]), np.uint8)
    mask[t - region[1]:b - region[1], l - region[0]:r - region[0]] = 255
    return StampHit(box=(l, t, r, b), ink_box=(l, t, r, b), glyph_h=b - t, color=(0, 0, 0),
                    region=region, mask=mask, strokes=False)


# ── One call for the pipeline, with a cache ───────────────────────────────────
_cache: "OrderedDict[tuple, list]" = OrderedDict()
_cache_bytes = 0


def _hits_bytes(hits) -> int:
    return 64 + sum(h.mask.nbytes + (h.patch.nbytes if h.patch is not None else 0) for h in hits)


def _cache_put(key, hits):
    global _cache_bytes
    _cache[key] = hits
    _cache_bytes += _hits_bytes(hits)
    while _cache_bytes > _CACHE_BYTES and len(_cache) > 1:
        _old_key, old = _cache.popitem(last=False)
        _cache_bytes -= _hits_bytes(old)


def clear_cache():
    global _cache_bytes
    _cache.clear()
    _cache_bytes = 0


def is_active(erase: dict | None) -> bool:
    """Whether any area is marked at all; without one nothing is looked at."""
    return bool(erase) and bool(erase.get("rects") or erase.get("shared_rects"))


def find_and_fill(path, erase: dict | None, load_rgb) -> list[StampHit]:
    """Areas to erase on one photo, each with its repaired patch.

    ``erase``: {"tolerance": int,                       colour distance counted as the stamp's colour
                "rects": {path: [rect_ref, ...]},       areas marked on this photo
                "shared_rects": [rect_ref, ...]}         areas for every photo
    A photo with no marked area is not even opened. An old "auto" key is
    ignored. ``load_rgb()`` returns the photo; it
    is only called when the answer is not cached. Patches are made one after
    another, so overlapping areas agree.
    """
    if not is_active(erase):
        return []
    path = str(path)
    tolerance = int(erase.get("tolerance", DEFAULT_TOLERANCE))
    own = (erase.get("rects") or {}).get(path, [])
    shared = erase.get("shared_rects") or []
    if not own and not shared:
        return []
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        stamp = 0.0
    key = (path, stamp, tolerance, json.dumps([own, shared], sort_keys=True))
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]

    rgb = load_rgb()
    H, W = rgb.shape[:2]
    hits: list[StampHit] = []
    for kind, refs in (("manual", own), ("shared", shared)):
        for i, ref in enumerate(refs):
            hit = detect_in_rect(rgb, expected_box(ref, W, H), tolerance)
            if hit is not None:
                hits.append(replace(hit, kind=kind, index=i))

    work = rgb if len(hits) < 2 else rgb.copy()
    for hit in hits:
        hit.patch = fill(work, hit)
        if work is not rgb:
            l, t, r, b = hit.region
            work[t:b, l:r] = hit.patch
    _cache_put(key, hits)
    return hits
