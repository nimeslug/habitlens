from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from habitlens.models import Cell, SheetRow
from habitlens.months import create_month
from habitlens.seed import load_reference_file, seed_reference
from habitlens.sheets import add_row, set_cell

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"


@pytest.fixture
def january(session):
    """Örnek tanımlar yüklenmiş, Ocak 2026 oluşturulmuş bir veritabanı."""
    seed_reference(session, load_reference_file(EXAMPLE))
    return create_month(session, 2026, 1)


def test_row_label_is_linked_to_its_definition(session, january):
    row = add_row(session, january, 1, "Workout")
    assert row.definition.slug == "exercise"
    assert row.tracked is True


def test_unknown_label_leaves_row_unlinked(session, january):
    row = add_row(session, january, 1, "Juggling")
    assert row.definition is None  # kullanıcı onayı bekliyor


def test_row_number_is_unique_within_a_month(session, january):
    add_row(session, january, 1, "Workout")
    with pytest.raises(IntegrityError):
        add_row(session, january, 1, "Coffee")


def test_same_definition_cannot_appear_twice_in_a_month(session, january):
    add_row(session, january, 1, "Workout")
    with pytest.raises(IntegrityError):
        add_row(session, january, 2, "Exercise")  # ikisi de 'exercise'


def test_set_cell_creates_then_updates(session, january):
    row = add_row(session, january, 1, "Workout")
    first_day = january.days[0]

    set_cell(session, row, first_day, "uncertain")
    set_cell(session, row, first_day, "done")

    cells = session.scalars(select(Cell)).all()
    assert [(c.day.date.day, c.mark) for c in cells] == [(1, "done")]


def test_invalid_mark_is_rejected(session, january):
    row = add_row(session, january, 1, "Workout")
    with pytest.raises(ValueError, match="Geçersiz işaret"):
        set_cell(session, row, january.days[0], "maybe")


def test_day_must_belong_to_the_rows_month(session, january):
    february = create_month(session, 2026, 2)
    row = add_row(session, january, 1, "Workout")
    with pytest.raises(ValueError, match="ayına ait değil"):
        set_cell(session, row, february.days[0], "done")


def test_deleting_a_month_deletes_its_rows_and_cells(session, january):
    row = add_row(session, january, 1, "Workout")
    set_cell(session, row, january.days[0], "done")

    session.delete(january)
    session.flush()

    assert session.scalar(select(func.count()).select_from(SheetRow)) == 0
    assert session.scalar(select(func.count()).select_from(Cell)) == 0
