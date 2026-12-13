import cv2
import pytest

from habitlens.domain.sleep import SleepReading
from habitlens.vision.grid import sleep_grid
from habitlens.vision.sleep_chart import read_sleep, y_to_hours
from tests.test_grid import BLACK, SLEEP_XS, SLEEP_YS, make_sleep

# Saat çizgileri: SLEEP_YS[2:] = 10, 9, 8, 7, 6, 5 saat
HOUR_Y = dict(zip([10, 9, 8, 7, 6, 5], SLEEP_YS[2:], strict=True))
BOTTOM = HOUR_Y[5]


def center_x(day):
    return (SLEEP_XS[day] + SLEEP_XS[day + 1]) // 2


@pytest.mark.parametrize(
    ("y", "hours"),
    [
        (HOUR_Y[10], 10.0),
        (HOUR_Y[10] - 5, 10.0),  # üst çizginin üstü: en fazla 10
        (HOUR_Y[8], 8.0),
        ((HOUR_Y[8] + HOUR_Y[7]) / 2, 7.5),
        (HOUR_Y[5], 5.0),
        (BOTTOM + 3, 5.0),  # alt çizgiye çok yakın: hâlâ 5 saat
        (BOTTOM + 10, None),  # alt çizginin altı: 5 saatten az
    ],
)
def test_y_to_hours(y, hours):
    result = y_to_hours(y, HOUR_Y)
    if hours is None:
        assert result is None
    else:
        assert result == pytest.approx(hours)


def make_chart(points):
    """points: {gün: y}. Noktaları kağıttaki gibi çizer ve ince bir çizgiyle birleştirir."""
    page = make_sleep()
    coords = [(center_x(day), y) for day, y in sorted(points.items())]
    for a, b in zip(coords, coords[1:], strict=False):
        cv2.line(page, a, b, BLACK, 2)
    for x, y in coords:
        cv2.circle(page, (x, y), 4, BLACK, -1)
    return page


def test_dots_are_read_as_hours():
    # make_sleep alt şeride (1-16. günlerin altı) kalın bir karalama koyuyor;
    # noktaları ondan uzak günlere çiziyoruz, karalama ayrı testte.
    page = make_chart(
        {
            20: HOUR_Y[8],
            21: (HOUR_Y[8] + HOUR_Y[7]) // 2,
            22: HOUR_Y[5],
            23: BOTTOM + 18,
        }
    )

    dots = read_sleep(page, sleep_grid(page), n_days=31)

    assert [d.day for d in dots] == [20, 21, 22, 23]
    assert dots[0].reading.hours == pytest.approx(8.0, abs=0.1)
    assert dots[1].reading.hours == pytest.approx(7.5, abs=0.1)
    assert dots[2].reading.hours == pytest.approx(5.0, abs=0.1)
    assert dots[3].reading == SleepReading(hours=None, below_chart=True)


def test_scribble_below_the_chart_is_not_a_dot():
    # Mayıs'taki karalanmış not gibi: grafiğin altında büyük, koyu bir şekil.
    page = make_sleep()

    assert read_sleep(page, sleep_grid(page), n_days=31) == []
