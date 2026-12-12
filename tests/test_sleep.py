import datetime as dt

import pytest

from habitlens.domain.sleep import SleepReading, night_of, parse_sleep


@pytest.mark.parametrize(
    ("text", "hours"),
    [
        ("7.5", 7.5),
        ("7,5", 7.5),  # Türkçe ondalık virgülü
        ("10", 10.0),  # en üst çizgi
        ("5", 5.0),  # tam en alt çizgi: kesin 5 saat, sansürlü değil
    ],
)
def test_parse_exact_hours(text, hours):
    assert parse_sleep(text) == SleepReading(hours=hours)


@pytest.mark.parametrize("text", ["<5", " < 5 "])
def test_parse_below_chart(text):
    reading = parse_sleep(text)
    assert reading.below_chart is True
    assert reading.hours is None


@pytest.mark.parametrize("text", ["4.5", "11", "abc", ""])
def test_parse_rejects_values_the_chart_cannot_show(text):
    with pytest.raises(ValueError):
        parse_sleep(text)


def test_below_chart_reading_cannot_have_exact_hours():
    with pytest.raises(ValueError):
        SleepReading(hours=4.0, below_chart=True)


def test_sleep_on_august_1_belongs_to_the_night_of_july_31():
    assert night_of(dt.date(2026, 8, 1)) == (dt.date(2026, 7, 31), dt.date(2026, 8, 1))
