import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from habitlens.agent.tools import TOOLS, ToolError, call_tool, read_only
from habitlens.demo import load_demo
from habitlens.rag import index
from tests.test_rag import FakeEmbedder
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


def test_month_without_a_year_uses_the_latest_one(connection):
    with_year = call_tool(connection, "month_completion", {"year": 2026, "month": 3})

    assert call_tool(connection, "month_completion", {"month": 3}) == with_year


def test_habit_history_and_streaks(connection):
    history = call_tool(connection, "habit_history", {"habit": "exercise"})
    streaks = call_tool(connection, "longest_streaks", {"habit": "exercise"})

    assert [h["month"] for h in history] == [1, 2, 3]
    assert len(streaks) == 1 and streaks[0]["days"] >= 2
    json.dumps(streaks)  # tarihler metne çevrilmiş olmalı


def test_optional_arguments_can_be_omitted(connection):
    assert len(call_tool(connection, "sleep_summary", {})) == 3
    assert len(call_tool(connection, "sleep_summary", {"year": 2026, "month": 2})) == 1
    assert call_tool(connection, "habits_after_short_sleep", {})
    assert call_tool(connection, "short_sleep_after_habits", {"habit": "coffee"})


def test_habits_after_short_sleep_is_computed_in_sql(connection):
    rows = call_tool(connection, "habits_after_short_sleep", {})

    differences = [r["difference"] for r in rows]
    assert differences == sorted(differences)  # en büyük düşüş en üstte
    # Kahve için elle hesapla: view'daki kısa gece satırı ile diğer gecelerin toplamı
    bands = connection.execute(
        text("SELECT sleep_band, days, done FROM habits_by_sleep WHERE definition = 'coffee'")
    ).all()
    short = [(days, done) for band, days, done in bands if band == "short"]
    other = [(days, done) for band, days, done in bands if band != "short"]
    after_short = sum(d for _, d in short) / sum(n for n, _ in short)
    after_other = sum(d for _, d in other) / sum(n for n, _ in other)

    coffee = next(r for r in rows if r["habit"] == "coffee")
    assert coffee["short_days"] == sum(n for n, _ in short)
    assert coffee["difference"] == pytest.approx(100 * (after_short - after_other), abs=1)
    for row in rows:  # yön kelimeyle de söyleniyor; model işareti yorumlamak zorunda değil
        if row["difference"] <= -5:
            assert row["effect"] == "done less after short sleep"


def test_short_sleep_after_habits_compares_done_and_not_done(connection):
    rows = call_tool(connection, "short_sleep_after_habits", {"habit": "exercise"})

    assert len(rows) == 1
    row = rows[0]
    expected = row["short_percent_after_done"] - row["short_percent_after_not_done"]
    assert row["difference"] == pytest.approx(expected, abs=1)
    assert row["effect"] in {
        "fewer short nights after doing it",
        "more short nights after doing it",
        "about the same",
    }


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("drop_tables", {}, "Unknown tool"),
        ("month_completion", {"year": 2026, "month": 13}, "Invalid arguments"),
        ("month_completion", {"year": 2025, "month": 1}, "Months with data: 2026-01, 2026-02"),
        ("month_completion", {"month": 7}, "No data for month 07 in any year"),
        ("habit_history", {"habit": "flying"}, "Unknown habit 'flying'"),
    ],
)
def test_bad_calls_explain_what_went_wrong(connection, name, arguments, message):
    with pytest.raises(ToolError, match=message):
        call_tool(connection, name, arguments)


def test_read_only_connection_cannot_write(engine):
    with read_only(engine) as connection, pytest.raises(DBAPIError, match="read-only"):
        connection.execute(text("CREATE TABLE should_not_exist (id int)"))


def test_semantic_search_needs_an_embedder(connection):
    with pytest.raises(ToolError, match="Unknown tool 'search_notes'"):
        call_tool(connection, "search_notes", {"query": "rest"})


def test_search_notes_and_habits_by_meaning(session, connection):
    embedder = FakeEmbedder()  # kelime torbası: ortak kelimeler = yakın anlam
    index(session, embedder)

    notes = call_tool(connection, "search_notes", {"query": "a plan to rest"}, embedder)
    habits = call_tool(connection, "find_habits", {"query": "workout"}, embedder)

    assert notes[0]["month"] == "2026-01"
    assert notes[0]["note"] == "Rest is part of the plan."
    assert habits[0]["habit"] == "exercise"
