import datetime as dt

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from habitlens.domain.sleep import parse_sleep
from habitlens.models import SleepRecord
from habitlens.months import create_month
from habitlens.sheets import record_sleep

pytestmark = pytest.mark.integration


@pytest.fixture
def august(session):
    return create_month(session, 2026, 8)


def test_sleep_is_stored_on_the_wake_up_day(session, august):
    record = record_sleep(session, august.days[0], parse_sleep("7.5"))

    assert record.hours == 7.5
    assert record.day.date == dt.date(2026, 8, 1)
    assert record.night_start == dt.date(2026, 7, 31)
    assert august.days[0].sleep is record


def test_below_chart_is_stored_without_exact_hours(session, august):
    record = record_sleep(session, august.days[0], parse_sleep("<5"))
    assert (record.hours, record.below_chart) == (None, True)


def test_recording_twice_updates_the_same_record(session, august):
    day = august.days[0]
    record_sleep(session, day, parse_sleep("6"))
    record_sleep(session, day, parse_sleep("8"))

    assert session.scalar(select(func.count()).select_from(SleepRecord)) == 1
    assert day.sleep.hours == 8


def test_database_rejects_hours_outside_the_chart(session, august):
    # Kod kontrolünü atlayıp doğrudan yazmayı dene: veritabanı yine de engellemeli.
    session.add(SleepRecord(day=august.days[0], hours=3.0))
    with pytest.raises(IntegrityError):
        session.flush()


def test_deleting_a_month_deletes_its_sleep_records(session, august):
    record_sleep(session, august.days[0], parse_sleep("7"))
    session.delete(august)
    session.flush()
    assert session.scalar(select(func.count()).select_from(SleepRecord)) == 0
