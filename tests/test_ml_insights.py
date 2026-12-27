import datetime as dt

import numpy as np
import pytest

from habitlens.demo import load_demo
from habitlens.ml.dataset import DayMatrix, load_days
from habitlens.ml.insights import (
    _runs,
    insights,
    pairings,
    sleep_effects,
    streaks,
    trends,
    weekdays,
)
from habitlens.ml.predict import load_sleep
from tests.test_views import EXAMPLE

START = dt.date(2026, 1, 1)
DAYS = 120  # Ocak-Nisan
DATES = [START + dt.timedelta(days=i) for i in range(DAYS)]
rng = np.random.default_rng(0)


def matrix(columns: dict[str, np.ndarray]) -> DayMatrix:
    habits = list(columns)
    values = np.column_stack([np.asarray(columns[h], dtype=float) for h in habits])
    return DayMatrix(DATES[: len(values)], habits, {h: h.title() for h in habits}, values)


def coin(p: float, n: int = DAYS, seed: int = 0) -> np.ndarray:
    return (np.random.default_rng(seed).random(n) < p).astype(float)


def test_a_drop_in_the_last_month_is_a_trend():
    april = np.array([d.month == 4 for d in DATES])
    read = np.where(april, coin(0.15, seed=1), coin(0.85, seed=2))
    found = trends(matrix({"read": read, "tea": coin(0.5, seed=3)}))

    [trend] = found
    assert (trend.habit, trend.direction) == ("read", "down")
    assert trend.value < 0.3 and trend.baseline > 0.7
    assert trend.days == 30 and trend.q_value < 0.01


def test_weekend_habits():
    weekend = np.array([d.weekday() >= 5 for d in DATES])
    walk = np.where(weekend, coin(0.9, seed=4), coin(0.2, seed=5))
    [insight] = weekdays(matrix({"walk": walk, "tea": coin(0.5, seed=6)}))
    assert insight.direction == "weekend_higher"
    assert insight.value > 0.8 and insight.baseline < 0.3


def test_short_sleep_effect():
    short_days = {d for i, d in enumerate(DATES) if i % 4 == 0}
    sleep = {d: "short" if d in short_days else "medium" for d in DATES}
    gym = np.array([0.0 if d in short_days else 1.0 for d in DATES])
    gym = np.where(coin(0.1, seed=7) == 1, 1 - gym, gym)  # biraz gürültü

    [insight] = sleep_effects(matrix({"gym": gym}), sleep)
    assert insight.direction == "less"
    assert insight.value < 0.3 and insight.baseline > 0.7


def test_a_bad_month_is_not_blamed_on_sleep():
    # Şubat'ta hem kısa uyku çok hem alışkanlık az; ama ay içinde ikisi bağımsız.
    feb = np.array([d.month == 2 for d in DATES])
    sleep = {
        d: "short" if (f and s) or (not f and t) else "medium"
        for d, f, s, t in zip(DATES, feb, coin(0.7, seed=8), coin(0.1, seed=9), strict=True)
    }
    gym = np.where(feb, coin(0.2, seed=10), coin(0.8, seed=11))

    assert sleep_effects(matrix({"gym": gym}), sleep) == []  # yıl boyunca bakınca var gibi


def test_habits_done_together_within_months():
    a = coin(0.5, seed=12)
    b = np.where(coin(0.9, seed=13) == 1, a, 1 - a)  # %90 a ile aynı
    [pair] = pairings(matrix({"a": a, "b": b}))
    assert pair.direction == "together"
    assert {pair.habit, pair.other} == {"a", "b"}


def test_no_advice_about_habits_no_longer_tracked():
    a = coin(0.5, seed=12)
    b = np.where(coin(0.9, seed=13) == 1, a, 1 - a)
    april = np.array([d.month == 4 for d in DATES])
    dropped = np.where(april, np.nan, b)  # b Nisan'da artık takip edilmiyor
    days = matrix({"a": a, "b": dropped})

    assert pairings(days)  # birliktelik var
    assert insights(days, {}) == []  # ama b bırakıldığı için öneri yok


def test_small_differences_are_not_shown_even_if_significant():
    # 2000 gün: 8 puanlık fark istatistiksel olarak anlamlı ama önemsiz.
    dates = [START + dt.timedelta(days=i) for i in range(2000)]
    weekend = np.array([d.weekday() >= 5 for d in dates])
    habit = np.where(weekend, coin(0.58, 2000, 14), coin(0.50, 2000, 15))
    days = DayMatrix(dates, ["h"], {"h": "H"}, habit.reshape(-1, 1))
    assert weekdays(days) == []


def test_streaks_near_or_at_the_record():
    record = np.array([1.0] * 10 + [0.0] * 100 + [1.0] * 8 + [0.0] + [1.0] * 1)
    ongoing = np.array([0.0] * 100 + [1.0] * 20)
    broken = np.array([1.0] * 119 + [0.0])
    found = streaks(matrix({"record": record, "ongoing": ongoing, "broken": broken}))

    assert [(s.habit, s.direction, s.value, s.baseline) for s in found] == [
        ("ongoing", "record", 20.0, 20.0)
    ]  # "record" serisi 1 gün (son gün); "broken" son gün bitti

    near = np.array([1.0] * 10 + [0.0] * 104 + [1.0] * 6)
    [s] = streaks(matrix({"near": near}))
    assert (s.direction, s.value, s.baseline) == ("near_record", 6.0, 10.0)


def test_uncertain_days_and_gaps_break_a_streak():
    values = np.array([1.0] * 5 + [np.nan] + [1.0] * 4)
    assert _runs(values, DATES[:10]) == (5, 4)  # belirsiz gün seriyi böler
    gap = DATES[:5] + DATES[7:12]  # 2 gün takip edilmemiş (veride yok)
    assert _runs(np.ones(10), gap) == (5, 5)


def test_random_habits_give_no_insights():
    columns = {f"h{i}": coin(0.5, seed=20 + i) for i in range(8)}
    found = insights(matrix(columns), {d: "medium" for d in DATES})
    assert [i for i in found if i.kind != "streak"] == []


@pytest.mark.integration
def test_insights_from_the_database(session):
    load_demo(session, EXAMPLE)
    session.flush()
    connection = session.connection()

    found = insights(load_days(connection), load_sleep(connection))

    assert all(i.kind in {"trend", "weekday", "sleep", "pairing", "streak"} for i in found)
