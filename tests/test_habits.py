import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from habitlens.models import Habit

pytestmark = pytest.mark.integration


def test_can_save_and_read_a_habit(session):
    session.add(Habit(slug="exercise", name="Exercise"))
    session.flush()

    habit = session.scalar(select(Habit).where(Habit.slug == "exercise"))
    assert habit is not None
    assert habit.name == "Exercise"
    assert habit.created_at is not None  # veritabanı doldurdu


def test_slug_must_be_unique(session):
    session.add(Habit(slug="water", name="Water"))
    session.flush()
    session.add(Habit(slug="water", name="Water again"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_each_test_starts_with_an_empty_table(session):
    # Önceki testler 'exercise' ve 'water' ekledi ama geri alındılar.
    assert session.scalar(select(func.count()).select_from(Habit)) == 0
