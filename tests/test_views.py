from pathlib import Path

import pytest
from sqlalchemy import text

from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.seed import load_reference_file, seed_reference
from tests.test_sheet_csv import make_csv

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"

# Şubat: 1-2 takip edildi, 3 seyahat, 4-28 henüz gelmedi
FEBRUARY = make_csv(
    28,
    {
        "1,Workout": {1: "x", 2: "?"},
        "2,Coffee": {1: "x", 2: "x"},
        "3,Juggling": {1: "x"},  # tanımı yok: analizlere girmez
        "total,": {1: "3", 3: "?"},
    },
)


@pytest.fixture
def february(session):
    seed_reference(session, load_reference_file(EXAMPLE))
    import_sheet(session, parse_sheet_csv(FEBRUARY, 2026, 2))
    return session


def rows(session, sql):
    return [tuple(row) for row in session.execute(text(sql))]


def test_daily_marks_only_contains_tracked_days(february):
    dates = rows(february, "SELECT DISTINCT date FROM daily_marks ORDER BY date")
    assert [d.day for (d,) in dates] == [1, 2]  # 3 (seyahat) ve 4-28 (gelmedi) yok


def test_monthly_completion_gives_a_range_for_uncertain_cells(february):
    result = rows(
        february,
        "SELECT definition, done, uncertain, tracked_days, rate_min, rate_max "
        "FROM monthly_completion ORDER BY definition",
    )
    assert [(d, done, unc, n, float(lo), float(hi)) for d, done, unc, n, lo, hi in result] == [
        ("coffee", 2, 0, 2, 1.0, 1.0),
        ("exercise", 1, 1, 2, 0.5, 1.0),  # 1 kesin + 1 emin değil
    ]


def test_rows_marked_as_not_tracked_are_left_out(february):
    february.execute(text("UPDATE sheet_rows SET tracked = false WHERE raw_label = 'Coffee'"))
    result = rows(february, "SELECT definition FROM monthly_completion")
    assert result == [("exercise",)]
