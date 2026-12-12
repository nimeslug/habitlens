from pathlib import Path

import pytest
from sqlalchemy import text

from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.seed import load_reference_file, seed_reference
from tests.test_sheet_csv import make_csv

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"

# 3 Şubat: seyahat (takip yok)
# Workout: 4-5 yapıldı, 6 emin değil, 7-8 yapıldı
# Coffee : 1-2 yapıldı, 4 yapıldı
FEBRUARY = make_csv(
    28,
    {
        "1,Workout": {4: "x", 5: "x", 6: "?", 7: "x", 8: "x"},
        "2,Coffee": {1: "x", 2: "x", 4: "x"},
        "total,": {3: "?"},
    },
)


@pytest.fixture
def february(session):
    seed_reference(session, load_reference_file(EXAMPLE))
    import_sheet(session, parse_sheet_csv(FEBRUARY, 2026, 2))
    return session


def streaks(session, definition):
    result = session.execute(
        text(
            "SELECT extract(day FROM start_date)::int, length FROM streaks "
            "WHERE definition = :d ORDER BY start_date"
        ),
        {"d": definition},
    )
    return [tuple(row) for row in result]


def test_uncertain_cell_breaks_a_streak(february):
    assert streaks(february, "exercise") == [(4, 2), (7, 2)]


def test_untracked_day_breaks_a_streak(february):
    assert streaks(february, "coffee") == [(1, 2), (4, 1)]


def test_longest_streak_prefers_the_earliest_on_ties(february):
    row = february.execute(
        text("SELECT length, start_date FROM longest_streaks WHERE definition = 'exercise'")
    ).one()
    assert (row.length, row.start_date.day) == (2, 4)
