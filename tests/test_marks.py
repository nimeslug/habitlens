import cv2
import pytest

from habitlens.vision.grid import dashboard_grid
from habitlens.vision.marks import classify, read_marks
from tests.test_grid import BLACK, DASH_XS, DASH_YS, make_dashboard

# make_dashboard 2. satırın tek günlerine X çizer: 1, 3, 5, ... 31.


def center(row, day):
    return (DASH_XS[day] + DASH_XS[day + 1]) // 2, (DASH_YS[2 + row] + DASH_YS[3 + row]) // 2


@pytest.mark.parametrize(
    ("ink", "mark"),
    [
        (0.0, "not_done"),
        (0.029, "not_done"),
        (0.03, "uncertain"),
        (0.079, "uncertain"),
        (0.08, "done"),
        (0.4, "done"),
    ],
)
def test_classify_uses_two_thresholds(ink, mark):
    assert classify(ink) == mark


def test_x_marks_are_found_and_grid_lines_are_ignored():
    image = make_dashboard()
    readings = read_marks(image, dashboard_grid(image), n_days=31)

    done = {(r.row, r.day) for r in readings if r.mark == "done"}
    assert done == {(2, day) for day in range(1, 32, 2)}
    # Boş hücrelerde ızgara çizgileri mürekkep sayılmamalı.
    assert all(r.ink == 0 for r in readings if (r.row, r.day) not in done)


def test_only_the_days_of_the_month_are_read():
    image = make_dashboard()
    readings = read_marks(image, dashboard_grid(image), n_days=28)

    assert len(readings) == 12 * 28
    assert max(r.day for r in readings) == 28


def test_a_small_mark_is_uncertain():
    image = make_dashboard()
    x, y = center(row=5, day=10)
    cv2.rectangle(image, (x - 2, y - 2), (x + 2, y + 2), BLACK, -1)  # küçük bir nokta

    readings = read_marks(image, dashboard_grid(image), n_days=31)

    [cell] = [r for r in readings if (r.row, r.day) == (5, 10)]
    assert cell.mark == "uncertain"
