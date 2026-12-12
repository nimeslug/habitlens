import datetime as dt

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from habitlens.models import Day, Month
from habitlens.months import create_month

pytestmark = pytest.mark.integration


def test_create_month_adds_all_days_as_pending(session):
    february = create_month(session, 2026, 2)

    assert len(february.days) == 28
    assert february.days[0].date == dt.date(2026, 2, 1)
    assert february.days[-1].date == dt.date(2026, 2, 28)
    assert {day.tracking for day in february.days} == {"pending"}


def test_same_month_cannot_be_created_twice(session):
    create_month(session, 2026, 3)
    with pytest.raises(IntegrityError):
        create_month(session, 2026, 3)


def test_month_number_must_be_between_1_and_12(session):
    session.add(Month(year=2026, month=13))
    with pytest.raises(IntegrityError):
        session.flush()


def test_tracking_only_accepts_known_values(session):
    january = create_month(session, 2026, 1)
    january.days[0].tracking = "maybe"
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_travel_gap_is_recorded_as_untracked(session):
    november = create_month(session, 2026, 11)
    for day in november.days[9:18]:  # 10-18 Kasım
        day.tracking = "untracked"
        day.untracked_reason = "travel"
    session.flush()

    untracked = session.scalars(select(Day).where(Day.tracking == "untracked")).all()
    assert [d.date.day for d in untracked] == list(range(10, 19))


def test_deleting_a_month_deletes_its_days(session):
    april = create_month(session, 2026, 4)
    session.delete(april)
    session.flush()
    assert session.scalar(select(func.count()).select_from(Day)) == 0
