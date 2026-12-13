import cv2
import numpy as np
import pytest

from habitlens.vision.grid import Box, GridError, dashboard_grid, sleep_grid
from habitlens.vision.rectify import DASHBOARD_SIZE, SLEEP_BOTTOM_MARGIN, SLEEP_SIZE

PAPER = (235, 235, 235)
BLACK = (0, 0, 0)

# Gerçek düzleştirilmiş görüntülerdeki konumlara benzeyen, ama bilinen çizgiler.
# Alışkanlık tablosu: etiket sütunu 137 px, ardından 31 gün sütunu.
DASH_XS = [0, 137] + [137 + round(i * 1062 / 31) for i in range(1, 32)]
DASH_YS = [0, 31, 58, 85] + [85 + 33 * i for i in range(1, 13)] + [519]
SLEEP_XS = [0, 138] + [138 + round(i * 1081 / 31) for i in range(1, 32)]
SLEEP_YS = [0, 27, 54, 78, 103, 127, 151, 174]


def draw_table(width, height, xs, ys):
    page = np.full((height, width, 3), PAPER, np.uint8)
    for x in xs:
        cv2.line(page, (x, 0), (x, height - 1), BLACK, 2)
    for y in ys:
        cv2.line(page, (0, y), (width - 1, y), BLACK, 2)
    return page


def draw_x(page, center, size=11):
    x, y = center
    cv2.line(page, (x - size, y - size), (x + size, y + size), BLACK, 2)
    cv2.line(page, (x - size, y + size), (x + size, y - size), BLACK, 2)


def make_dashboard(xs=DASH_XS):
    page = draw_table(*DASHBOARD_SIZE, xs, DASH_YS)
    # X'ler ve el yazısı benzeri bir çizgi: çizgi aramasını bozmamalı.
    for day in range(1, 32, 2):
        draw_x(page, ((DASH_XS[day] + DASH_XS[day + 1]) // 2, (DASH_YS[4] + DASH_YS[5]) // 2))
    cv2.line(page, (10, 100), (120, 102), BLACK, 2)
    return page


def make_sleep():
    width, height = SLEEP_SIZE
    page = np.full((height + SLEEP_BOTTOM_MARGIN, width, 3), PAPER, np.uint8)
    page[:height] = draw_table(width, height, SLEEP_XS, SLEEP_YS)
    # Pay şeridinde uzun, kalın bir şekil (ör. not satırının üstü karalanmış).
    cv2.rectangle(page, (100, height + 15), (700, height + 40), BLACK, -1)
    return page


def assert_close(found, expected, tolerance=2):
    assert len(found) == len(expected)
    assert all(abs(f - e) <= tolerance for f, e in zip(found, expected, strict=True))


def test_dashboard_lines_are_found_despite_marks():
    grid = dashboard_grid(make_dashboard())

    assert_close(grid.xs, DASH_XS)
    assert_close(grid.ys, DASH_YS)


def test_dashboard_cell_boxes():
    grid = dashboard_grid(make_dashboard())

    assert grid.cell(1, 1) == Box(grid.xs[1], grid.ys[3], grid.xs[2], grid.ys[4])
    assert grid.cell(12, 31) == Box(grid.xs[31], grid.ys[14], grid.xs[32], grid.ys[15])
    assert grid.total_cell(5) == Box(grid.xs[5], grid.ys[15], grid.xs[6], grid.ys[16])
    with pytest.raises(ValueError):
        grid.cell(13, 1)


def test_missing_line_is_reported():
    without_day_10_edge = [x for i, x in enumerate(DASH_XS) if i != 11]

    with pytest.raises(GridError, match="33 çizgi bekleniyordu, 32 bulundu"):
        dashboard_grid(make_dashboard(xs=without_day_10_edge))


def test_sleep_grid_ignores_the_strip_below_the_table():
    grid = sleep_grid(make_sleep())

    assert_close(grid.xs, SLEEP_XS)
    assert_close(grid.ys, SLEEP_YS)


def test_sleep_hour_lines():
    grid = sleep_grid(make_sleep())

    assert list(grid.hour_lines()) == [10, 9, 8, 7, 6, 5]
    assert_close(list(grid.hour_lines().values()), SLEEP_YS[2:])
    assert grid.day_center(1) == (grid.xs[1] + grid.xs[2]) // 2
