import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from habitlens.agent.tools import TOOLS, ToolError, call_tool, read_only
from habitlens.demo import load_demo
from tests.test_views import EXAMPLE

pytestmark = pytest.mark.integration


@pytest.fixture
def connection(session):
    """Demo verisi (sabit tohumlu sentetik 3 ay) yüklenmiş bir bağlantı."""
    load_demo(session, EXAMPLE)
    session.flush()
    return session.connection()


def test_every_tool_has_a_description_and_a_json_schema():
    for tool in TOOLS.values():
        assert tool.description
        assert tool.parameters()["type"] == "object"


def test_list_habits(connection):
    habits = call_tool(connection, "list_habits", {})

    assert {h["habit"] for h in habits} >= {"coffee", "exercise", "water_gt_2l"}
    assert all(h["months_with_data"] == 3 for h in habits)


def test_list_months_shows_untracked_days(connection):
    months = call_tool(connection, "list_months", {})

    assert [(m["month"], m["tracked_days"], m["untracked_days"]) for m in months] == [
        (1, 31, 0),
        (2, 24, 4),
        (3, 31, 0),
    ]


def test_month_completion(connection):
    rows = call_tool(connection, "month_completion", {"year": 2026, "month": 3})

    coffee = next(r for r in rows if r["habit"] == "coffee")
    assert coffee == {
        "habit": "coffee",
        "name": "Coffee",
        "done": 26,
        "uncertain": 0,
        "tracked_days": 31,
        "rate_min": 0.839,
        "rate_max": 0.839,
    }
    json.dumps(rows)  # sonuç JSON'a çevrilebilmeli (Decimal ya da tarih kalmamalı)


def test_habit_history_and_streaks(connection):
    history = call_tool(connection, "habit_history", {"habit": "exercise"})
    streaks = call_tool(connection, "longest_streaks", {"habit": "exercise"})

    assert [h["month"] for h in history] == [1, 2, 3]
    assert len(streaks) == 1 and streaks[0]["days"] >= 2
    json.dumps(streaks)  # tarihler metne çevrilmiş olmalı


def test_optional_arguments_can_be_omitted(connection):
    assert len(call_tool(connection, "sleep_summary", {})) == 3
    assert len(call_tool(connection, "sleep_summary", {"year": 2026, "month": 2})) == 1
    assert call_tool(connection, "habits_by_sleep", {})
    assert call_tool(connection, "sleep_after_habits", {"habit": "coffee"})


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("drop_tables", {}, "Unknown tool"),
        ("month_completion", {"year": 2026, "month": 13}, "Invalid arguments"),
        ("month_completion", {"year": 2025, "month": 1}, "No data for 2025-01"),
        ("habit_history", {"habit": "flying"}, "Unknown habit 'flying'"),
    ],
)
def test_bad_calls_explain_what_went_wrong(connection, name, arguments, message):
    with pytest.raises(ToolError, match=message):
        call_tool(connection, name, arguments)


def test_read_only_connection_cannot_write(engine):
    with read_only(engine) as connection, pytest.raises(DBAPIError, match="read-only"):
        connection.execute(text("CREATE TABLE should_not_exist (id int)"))
