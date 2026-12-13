import cv2
import numpy as np
import pytest

from habitlens.vision.rectify import (
    DASHBOARD_SIZE,
    SLEEP_SIZE,
    RectifyError,
    order_corners,
    rectify,
)

PAPER = (235, 235, 235)
BLACK = (0, 0, 0)

# Sentetik form: tablolar tam "düz" boyutlarında çizilir. Böylece düzleştirmeden sonra
# her işaretin nerede olması gerektiğini önceden biliyoruz.
DASHBOARD_AT = (40, 100)  # sol üst köşe (x, y)
SLEEP_AT = (30, 660)
DASHBOARD_MARK = (300, 200)  # tablo içindeki konum
SLEEP_MARK_BELOW = (600, SLEEP_SIZE[1] + 25)  # uyku tablosunun alt kenarının 25 px altı


def _table(page, at, size, columns):
    x, y = at
    w, h = size
    cv2.rectangle(page, (x, y), (x + w - 1, y + h - 1), BLACK, 3)
    for i in range(1, columns):
        cx = x + i * w // columns
        cv2.line(page, (cx, y), (cx, y + h - 1), BLACK, 1)


def _mark(page, at, offset):
    cx, cy = at[0] + offset[0], at[1] + offset[1]
    cv2.rectangle(page, (cx - 12, cy - 12), (cx + 12, cy + 12), BLACK, -1)


def make_form(shift_x=0):
    page = np.full((960, 1280, 3), PAPER, np.uint8)
    dashboard_at = (DASHBOARD_AT[0] + shift_x, DASHBOARD_AT[1])
    _table(page, dashboard_at, DASHBOARD_SIZE, columns=33)
    _table(page, SLEEP_AT, SLEEP_SIZE, columns=32)
    _mark(page, dashboard_at, DASHBOARD_MARK)
    _mark(page, SLEEP_AT, SLEEP_MARK_BELOW)
    return page


def photograph(page, angle=3.0, scale=0.95):
    """Fotoğraf çekmeyi taklit eder: sayfayı biraz döndürür ve uzaklaştırır."""
    h, w = page.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    return cv2.warpAffine(page, matrix, (w, h), borderValue=PAPER)


def is_dark(image, center, radius=5):
    x, y = center
    patch = image[y - radius : y + radius, x - radius : x + radius]
    return patch.mean() < 80


def test_order_corners_returns_tl_tr_br_bl():
    shuffled = np.array([[90, 52], [12, 48], [10, 8], [88, 10]])
    assert order_corners(shuffled).tolist() == [[10, 8], [88, 10], [90, 52], [12, 48]]


@pytest.mark.parametrize("angle", [-3.0, 3.0])
def test_rectify_straightens_a_rotated_photo(angle):
    result = rectify(photograph(make_form(), angle=angle))

    assert result.dashboard.shape[:2] == (DASHBOARD_SIZE[1], DASHBOARD_SIZE[0])
    assert is_dark(result.dashboard, DASHBOARD_MARK)
    assert not is_dark(result.dashboard, (DASHBOARD_MARK[0] + 40, DASHBOARD_MARK[1]))


def test_sleep_keeps_a_strip_below_the_table():
    # "5 saatten az" noktaları tablonun dışına, alt kenarın altına konuyor.
    result = rectify(photograph(make_form()))

    assert result.sleep.shape[0] > SLEEP_SIZE[1]
    assert is_dark(result.sleep, SLEEP_MARK_BELOW)


def test_table_cut_by_the_photo_edge_is_rejected():
    cut = make_form(shift_x=100)  # alışkanlık tablosu sağdan taşıyor

    with pytest.raises(RectifyError, match="kenar"):
        rectify(cut)


def test_photo_without_tables_is_rejected():
    blank = np.full((960, 1280, 3), PAPER, np.uint8)

    with pytest.raises(RectifyError, match="İki tablo"):
        rectify(blank)
