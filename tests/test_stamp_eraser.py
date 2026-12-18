import numpy as np
import pytest
from PIL import Image

from app.core import stamp_eraser as se
from stamp_cases import ORANGE, psnr, stamped, surface


@pytest.fixture(scope="module")
def photo():
    return stamped(surface())


def erase(img, hit):
    out = np.asarray(img).copy()
    l, t, r, b = hit.region
    out[t:b, l:r] = se.fill(np.asarray(img), hit)
    return Image.fromarray(out)


def near(box_a, box_b, slack=4):
    return all(abs(a - b) <= slack for a, b in zip(box_a, box_b))


def around(box, dl=25, dt=15, dr=20, db=18):
    """A rectangle a person would drag over the date."""
    l, t, r, b = box
    return (l - dl, t - dt, r + dr, b + db)


def test_large_area_is_repaired_on_a_smaller_copy(monkeypatch):
    """The time of the repair grows with the area, so the area is bounded."""
    with_date, _clean, box, _point = stamped(surface(4000, 3000, seed=4), size_pct=5.5, margin=(90, 80))
    rgb = np.asarray(with_date)
    hit = se.detect_in_rect(rgb, around(box, 40, 30, 40, 30))
    assert hit.strokes and np.count_nonzero(hit.mask) > 1.5 * se._FILL_PIXELS
    seen = []
    real = se._inpaint
    monkeypatch.setattr(se, "_inpaint", lambda bgr, mask, radius: seen.append(np.count_nonzero(mask))
                        or real(bgr, mask, radius))
    patch = se.fill(rgb, hit)
    assert seen and seen[0] <= 1.25 * se._FILL_PIXELS
    assert patch.shape[:2] == hit.mask.shape
    l, t, r, b = hit.region
    left = se._similar(patch, hit.color, se.DEFAULT_TOLERANCE)
    assert left.mean() / 255 < 0.002                      # the date is gone
    untouched = hit.mask == 0
    assert (patch[untouched] == rgb[t:b, l:r][untouched]).all()


def test_marked_rectangle_around_a_date_erases_only_the_glyphs(photo):
    with_date, clean, box, _point = photo
    rgb = np.asarray(with_date)
    hit = se.detect_in_rect(rgb, around(box))
    assert hit is not None and hit.strokes and near(hit.ink_box, box)
    assert psnr(erase(with_date, hit), clean, box) > psnr(with_date, clean, box) + 10
    # the repair leaves no trace of the stamp's colour and changes nothing outside the strokes
    l, t, r, b = hit.region
    result = np.asarray(erase(with_date, hit))
    assert int((se._similar(result[t:b, l:r], hit.color, 40) > 0).sum()) == 0
    untouched = hit.mask == 0
    assert np.array_equal(result[t:b, l:r][untouched], rgb[t:b, l:r][untouched])
    bl, bt, br, bb = hit.box
    ml, mt = bl - hit.region[0], bt - hit.region[1]
    inside = hit.mask[mt:mt + (bb - bt), ml:ml + (br - bl)]
    assert 0.25 < (inside > 0).mean() < 0.8               # a rectangle would be 1.0


def test_white_date_on_a_dark_surface():
    base = Image.fromarray((np.asarray(surface(seed=8)) * 0.45).astype(np.uint8))
    with_date, clean, box, _point = stamped(base, color=(250, 250, 250))
    hit = se.detect_in_rect(np.asarray(with_date), around(box))
    assert psnr(erase(with_date, hit), clean, box) > psnr(with_date, clean, box) + 10     # glyphs or whole rectangle


def test_marked_rectangle_without_text_is_erased_whole(photo):
    _with_date, clean, _box, _point = photo
    hit = se.detect_in_rect(np.asarray(clean), (200, 300, 420, 380))
    assert hit is not None and not hit.strokes and hit.box == (200, 300, 420, 380)
    assert (hit.mask > 0).sum() == 220 * 80


def test_sensitivity_changes_what_is_taken_for_the_stamp(photo):
    with_date, _clean, box, _point = photo
    rgb = np.asarray(with_date)
    low = se.detect_in_rect(rgb, around(box), tolerance=15)
    high = se.detect_in_rect(rgb, around(box), tolerance=80)
    assert (high.mask > 0).sum() > (low.mask > 0).sum()


def test_marked_date_crossed_by_a_scratch_still_erases_only_glyphs():
    """Digits joined by a line running through them must not break the row."""
    import cv2
    base = np.asarray(surface(seed=3)).copy()
    cv2.line(base, (1380, 1100), (1470, 1180), (235, 235, 235), 2, cv2.LINE_AA)     # across the date
    with_date, _clean, box, _point = stamped(Image.fromarray(base))
    hit = se.detect_in_rect(np.asarray(with_date), around(box, 30, 20, 25, 20))
    assert hit is not None and hit.strokes and near(hit.ink_box, box, slack=6)


def test_area_is_kept_as_fractions_and_lands_in_the_same_relative_place():
    ref = se.rect_ref((1300, 1100, 1560, 1170), 1600, 1200)
    assert se.expected_box(ref, 1600, 1200) == (1300, 1100, 1560, 1170)      # the same photo: exact
    assert se.expected_box(ref, 800, 600) == (650, 550, 780, 585)           # half the size
    # another shape and an upright photo: the same share of width and height
    assert se.expected_box(ref, 1200, 1600) == (975, 1467, 1170, 1560)


def test_find_and_fill_uses_only_marked_areas(tmp_path, photo):
    with_date, _clean, box, _point = photo
    path = tmp_path / "a.jpg"
    with_date.save(path, quality=95)
    loads = []

    def load():
        loads.append(1)
        return np.asarray(Image.open(path).convert("RGB"))

    se.clear_cache()
    W, H = with_date.size
    # nothing marked: nothing is looked at, the photo is not even opened
    for settings in (None, {}, {"tolerance": 40}, {"auto": True, "tolerance": 40},
                     {"rects": {}, "shared_rects": []}):
        assert se.find_and_fill(path, settings, load) == []
    assert loads == []

    own = se.rect_ref(around(box), W, H)
    marked = {"tolerance": 40, "rects": {str(path): [own]}}
    hits = se.find_and_fill(path, marked, load)
    assert [h.kind for h in hits] == ["manual"] and hits[0].patch is not None and hits[0].strokes
    assert se.find_and_fill(path, marked, load) is hits and len(loads) == 1      # cached
    # another photo's marks do not matter here
    assert se.find_and_fill(path, {"rects": {"other.jpg": [own]}}, load) == []

    everywhere = se.rect_ref((W - 300, 40, W - 60, 110), W, H)
    both = dict(marked, shared_rects=[everywhere])
    hits = se.find_and_fill(path, both, load)
    assert [(h.kind, h.index) for h in hits] == [("manual", 0), ("shared", 0)]
    # a shared area switched off for this photo is not used on it
    off = dict(both, shared_off={str(path): [0]})
    assert [h.kind for h in se.find_and_fill(path, off, load)] == ["manual"]
    assert [h.kind for h in se.find_and_fill(path, dict(off, shared_off={"x.jpg": [0]}), load)] == ["manual", "shared"]


# ── through the whole pipeline ────────────────────────────────────────────────
from datetime import datetime  # noqa: E402

from app.core import imaging  # noqa: E402


def _orange_box(img, color=ORANGE, tolerance=45):
    """Box of the pixels that have the stamp colour."""
    mask = se._similar(np.asarray(img.convert("RGB")), color, tolerance)
    ys, xs = np.nonzero(mask)
    return None if xs.size == 0 else (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def _marked(path, box, size, **extra):
    return dict({"rects": {str(path): [se.rect_ref(around(box), *size)]}}, **extra)


def test_processing_erases_the_marked_date(tmp_path, photo):
    with_date, clean, box, _point = photo
    src, dst = tmp_path / "a.jpg", tmp_path / "out" / "a.jpg"
    with_date.save(src, quality=95)
    se.clear_cache()
    info = imaging.process_file(src, dst, {"erase": _marked(src, box, with_date.size)})
    assert info == {"erase_wanted": True, "erased": 1}
    out = Image.open(dst)
    assert out.size == with_date.size and _orange_box(out) is None
    assert psnr(out, clean, box) > psnr(with_date, clean, box) + 10


def test_without_a_marked_area_nothing_is_erased(tmp_path, photo):
    """The date is there, the checkbox is on, but nothing is marked: the file comes out
    exactly as it does with the setting off."""
    with_date, _clean, box, _point = photo
    src = tmp_path / "a.jpg"
    with_date.save(src, quality=95)
    se.clear_cache()
    on = imaging.process_file(src, tmp_path / "on.png", {"erase": {"tolerance": 40}, "out_format": "png"})
    imaging.process_file(src, tmp_path / "off.png", {"erase": None, "out_format": "png"})
    assert on == {"erase_wanted": True, "erased": 0}
    assert np.array_equal(np.asarray(Image.open(tmp_path / "on.png")), np.asarray(Image.open(tmp_path / "off.png")))
    assert _orange_box(Image.open(tmp_path / "on.png")) is not None            # the date is still there
    preview, _size, meta = imaging.render_preview(src, imaging.with_defaults({"erase": {"tolerance": 40}}), max_side=400)
    assert meta["areas"] == []


def test_new_date_takes_the_place_of_the_old_one(tmp_path, photo):
    with_date, _clean, box, _point = photo
    src, dst = tmp_path / "a.jpg", tmp_path / "out.png"
    with_date.save(src, quality=95)
    se.clear_cache()
    imaging.process_file(src, dst, {
        "erase": _marked(src, box, with_date.size), "out_format": "png",
        "watermark_mode": "date", "wm_match_erased": True,
        "wm_date_dt": datetime(2025, 1, 13, 8, 5), "wm_date_format_index": 0,     # 2025/01/13
        "wm_color": (255, 255, 255), "wm_position": "Top-left",                   # ignored when matching
    })
    new = _orange_box(Image.open(dst), tolerance=30)
    assert new is not None                                  # the old stamp's colour, not white
    assert abs((new[3] - new[1]) - (box[3] - box[1])) <= 3  # same height
    assert abs(new[2] - box[2]) <= 3 and abs(new[3] - box[3]) <= 3      # same corner
    assert new[0] > box[0]                                  # shorter text: date without the time


def test_new_date_follows_the_old_spot_through_resize(tmp_path, photo):
    with_date, _clean, box, _point = photo
    src, dst = tmp_path / "a.jpg", tmp_path / "out.png"
    with_date.save(src, quality=95)
    se.clear_cache()
    cfg = {"erase": _marked(src, box, with_date.size), "out_format": "png", "resize_mode": "percent",
           "resize_percent": 50, "watermark_mode": "date", "wm_match_erased": True,
           "wm_date_dt": datetime(2025, 1, 13), "wm_date_format_index": 0}
    imaging.process_file(src, dst, cfg)
    new = _orange_box(Image.open(dst), tolerance=30)
    assert abs(new[2] - box[2] / 2) <= 3 and abs(new[3] - box[3] / 2) <= 3
    assert abs((new[3] - new[1]) - (box[3] - box[1]) / 2) <= 3
    # the preview shows the same thing at its own scale, and reports the area
    preview, out_size, meta = imaging.render_preview(src, imaging.with_defaults(cfg), max_side=400)
    assert out_size == (800, 600) and preview.size == (400, 300)
    assert [a["kind"] for a in meta["areas"]] == ["manual"] and meta["view_box"] == (0, 0, 1600, 1200)
    small = _orange_box(preview, tolerance=45)
    assert small is not None and abs(small[2] - box[2] / 4) <= 3 and abs(small[3] - box[3] / 4) <= 3


def test_loupe_shows_before_and_after(tmp_path, photo):
    with_date, _clean, box, _point = photo
    src = tmp_path / "a.jpg"
    with_date.save(src, quality=95)
    se.clear_cache()
    cfg = imaging.with_defaults({"erase": _marked(src, box, with_date.size)})
    sheet, _size, _meta = imaging.render_preview(src, cfg, mode="loupe")
    half = (sheet.height - 6) // 2
    before, after = sheet.crop((0, 0, sheet.width, half)), sheet.crop((0, half + 6, sheet.width, sheet.height))
    assert _orange_box(before) is not None and _orange_box(after) is None
    assert sheet.width < with_date.width                    # a close-up, not the whole photo
    # nothing marked: the normal preview comes back
    plain, _s, meta = imaging.render_preview(src, imaging.with_defaults({}), mode="loupe")
    assert plain.size == (1400, 1050) and meta["areas"] == []


def test_the_same_places_work_on_a_photo_of_another_size(tmp_path, photo):
    with_date, _clean, box, _point = photo
    other, _c, box2, _p = stamped(surface(800, 600, seed=5), text="2025/01/14 09:30", margin=(20, 18))
    a, b = tmp_path / "a.jpg", tmp_path / "b.jpg"
    with_date.save(a, quality=95)
    other.save(b, quality=95)
    se.clear_cache()
    shared = [se.rect_ref(around(box), *with_date.size)]
    imaging.process_file(b, tmp_path / "out.jpg", {"erase": {"shared_rects": shared}})
    out = Image.open(tmp_path / "out.jpg")
    assert _orange_box(other) is not None and _orange_box(out) is None
