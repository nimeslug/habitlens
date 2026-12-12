from pathlib import Path

import pytest
from sqlalchemy import func, select

from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.models import Cell, Month
from habitlens.seed import DefinitionIn, HabitIn, load_reference_file, seed_reference
from tests.test_sheet_csv import make_csv

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"

FEBRUARY = make_csv(
    28,
    {
        "1,Workout": {1: "x", 2: "?"},
        "2,Coffee": {1: "x", 2: "x"},
        "3,Juggling": {1: "x"},  # örnek tanımlarda yok
        "total,": {1: "3", 3: "?"},
        "sleep,": {1: "7.5", 2: "<5"},
        "note,Discipline": {},
    },
)


@pytest.fixture
def seeded(session):
    seed_reference(session, load_reference_file(EXAMPLE))
    return session


def test_import_creates_the_month_with_rows_cells_and_sleep(seeded):
    report = import_sheet(seeded, parse_sheet_csv(FEBRUARY, 2026, 2))

    assert report.month_created
    assert (report.rows, report.cells, report.sleep) == (3, 6, 2)  # 3 satır x 2 takip edilen gün

    month = seeded.scalar(select(Month).where(Month.year == 2026, Month.month == 2))
    assert month.note == "Discipline"
    assert [row.definition.slug if row.definition else None for row in month.rows] == [
        "exercise",
        "coffee",
        None,
    ]
    first, _, third = month.days[0], month.days[1], month.days[2]
    assert (first.tracking, first.written_total) == ("tracked", 3)
    assert third.tracking == "untracked"
    assert first.sleep.hours == 7.5


def test_unknown_labels_are_reported(seeded):
    report = import_sheet(seeded, parse_sheet_csv(FEBRUARY, 2026, 2))
    assert report.unresolved == [(3, "Juggling")]


def test_importing_twice_does_not_duplicate(seeded):
    sheet = parse_sheet_csv(FEBRUARY, 2026, 2)
    import_sheet(seeded, sheet)
    second = import_sheet(seeded, sheet)

    assert not second.month_created
    assert seeded.scalar(select(func.count()).select_from(Month)) == 1
    assert seeded.scalar(select(func.count()).select_from(Cell)) == 6


def test_reimport_links_rows_that_were_unknown_before(seeded):
    sheet = parse_sheet_csv(FEBRUARY, 2026, 2)
    import_sheet(seeded, sheet)

    # Sonradan "Juggling" için bir tanım eklendi (habits.yaml güncellendi gibi)
    data = load_reference_file(EXAMPLE)
    data.habits.append(HabitIn(slug="juggling", name="Juggling"))
    data.definitions.append(DefinitionIn(slug="juggling", name="Juggling", terms=[["juggling"]]))
    seed_reference(seeded, data)

    report = import_sheet(seeded, sheet)
    assert report.unresolved == []
