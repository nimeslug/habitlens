import pytest
from fastapi.testclient import TestClient

from habitlens.api import app
from habitlens.api_agent import get_read_only_connection
from habitlens.demo import load_demo
from tests.test_views import EXAMPLE

pytestmark = pytest.mark.integration


@pytest.fixture
def client(session):
    load_demo(session, EXAMPLE)  # Ocak-Mart 2026, 6 alışkanlık, Şubat'ta 4 gün seyahat
    session.flush()
    app.dependency_overrides[get_read_only_connection] = session.connection
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_days_for_the_calendar(client):
    days = client.get("/analysis/days").json()

    assert len(days) == 31 + 28 + 31
    feb_10 = next(d for d in days if d["date"] == "2026-02-10")
    assert feb_10 == {
        "date": "2026-02-10",
        "tracking": "untracked",
        "done": 0,
        "uncertain": 0,
        "habits": 0,
    }
    tracked = [d for d in days if d["tracking"] == "tracked"]
    assert all(d["habits"] == 6 for d in tracked)
    assert all(0 <= d["done"] <= 6 for d in tracked)


def test_trends_have_every_habit_and_month(client):
    points = client.get("/analysis/trends").json()

    assert len(points) == 6 * 3
    exercise = [p for p in points if p["habit"] == "exercise"]
    assert [(p["month"], p["done"], p["tracked_days"]) for p in exercise] == [
        (1, 11, 31),
        (2, 16, 24),
        (3, 13, 31),
    ]


def test_sleep_nights(client):
    nights = client.get("/analysis/sleep").json()

    assert len(nights) == 31 + 24 + 31
    below = [n for n in nights if n["below_chart"]]
    assert all(n["hours"] is None and n["band"] == "short" for n in below)


def test_streaks_and_sleep_effects(client):
    streaks = client.get("/analysis/streaks").json()
    effects = client.get("/analysis/sleep-effects").json()

    assert streaks[0]["name"] == "Coffee" and streaks[0]["days"] == 15
    assert effects[0]["effect"] == "done less after short sleep"


def test_associations_list_each_pair_once(client):
    rules = client.get("/analysis/associations").json()

    pairs = [frozenset((r["habit"], r["then"])) for r in rules]
    assert len(pairs) == len(set(pairs))
    for rule in rules:
        assert rule["lift"] == pytest.approx(rule["confidence"] / rule["base_rate"], abs=0.01)


def test_forecast_is_for_the_day_after_the_last_tracked_day(client):
    result = client.get("/analysis/forecast").json()

    assert result["date"] == "2026-04-01"  # demo: Ocak-Mart
    assert {h["reliability"] for h in result["habits"]} <= {"good", "weak", "none", "unknown"}
    for habit in result["habits"]:
        assert 0 <= habit["probability"] <= 1
        assert len(habit["factors"]) == 2


def test_insights_carry_their_evidence(client):
    found = client.get("/analysis/insights").json()

    streak = next(i for i in found if i["kind"] == "streak")  # demo: Coffee, Mart sonu
    assert streak["habit"] == "coffee"
    assert streak["value"] <= streak["baseline"]
    assert streak["q_value"] is None
