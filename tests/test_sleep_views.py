import datetime as dt
from pathlib import Path

import pytest
from sqlalchemy import text

from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.seed import load_reference_file, seed_reference
from tests.test_sheet_csv import make_csv

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"

#            1 Şubat   2 Şubat   3 Şubat   4 Şubat
# Uyku       <5        7         8         5.5
# Grup       short     medium    long      short
# Workout    x         x         -         -
FEBRUARY = make_csv(
    28,
    {
        "1,Workout": {1: "x", 2: "x"},
        "sleep,": {1: "<5", 2: "7", 3: "8", 4: "5.5"},
    },
)


@pytest.fixture
def february(session):
    seed_reference(session, load_reference_file(EXAMPLE))
    import_sheet(session, parse_sheet_csv(FEBRUARY, 2026, 2))
    return session


def test_sleep_nights_have_bands_and_the_previous_night(february):
    rows = february.execute(
        text("SELECT wake_date, night_start, sleep_band FROM sleep_nights ORDER BY wake_date")
    ).all()
    assert [(r.wake_date.day, r.night_start, r.sleep_band) for r in rows] == [
        (1, dt.date(2026, 1, 31), "short"),  # "5 saatten az" da kısa uyku
        (2, dt.date(2026, 2, 1), "medium"),
        (3, dt.date(2026, 2, 2), "long"),
        (4, dt.date(2026, 2, 3), "short"),
    ]


def test_habits_by_sleep_uses_the_night_before(february):
    rows = february.execute(
        text(
            "SELECT sleep_band, days, done FROM habits_by_sleep "
            "WHERE definition = 'exercise' ORDER BY sleep_band"
        )
    ).all()
    assert [tuple(r) for r in rows] == [("long", 1, 0), ("medium", 1, 1), ("short", 2, 1)]


def test_sleep_after_habits_uses_the_night_after(february):
    # 1 ve 2 Şubat yapıldı -> sonraki geceler 7 ve 8 saat (kısa yok)
    # 3 Şubat yapılmadı   -> sonraki gece 5.5 saat (kısa)
    # 4 Şubat'ın sonraki gecesi kayıtlı değil -> dahil edilmez
    rows = february.execute(
        text(
            "SELECT mark, days, short_nights FROM sleep_after_habits "
            "WHERE definition = 'exercise' ORDER BY mark"
        )
    ).all()
    assert [tuple(r) for r in rows] == [("done", 2, 0), ("not_done", 1, 1)]
