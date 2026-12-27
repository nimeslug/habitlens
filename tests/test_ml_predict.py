import datetime as dt

import numpy as np
import pytest

from habitlens.demo import load_demo
from habitlens.ml.dataset import DayMatrix, load_days
from habitlens.ml.predict import (
    FEATURES,
    Features,
    evaluate,
    forecast,
    load_sleep,
    outlook,
    reliability,
)
from tests.test_views import EXAMPLE

NAN = np.nan
START = dt.date(2026, 1, 5)  # pazartesi


def matrix(columns: dict[str, list[float]], start: dt.date = START) -> DayMatrix:
    habits = list(columns)
    n = len(next(iter(columns.values())))
    dates = [start + dt.timedelta(days=i) for i in range(n)]
    values = np.array([columns[h] for h in habits], dtype=float).T
    return DayMatrix(dates, habits, {h: h.title() for h in habits}, values)


def feature(vector: np.ndarray, name: str) -> float:
    return vector[FEATURES.index(name)]


def test_features_only_look_at_the_past():
    days = matrix({"read": [1, 0, 1, 1, NAN, 1, 0, 1, 1], "tea": [1, 1, 0, 0, 1, 1, 1, 1, 0]})
    features = Features(days, {START + dt.timedelta(days=8): "short"})

    v = features.vector(START + dt.timedelta(days=8), 0)  # 9. gün, read
    assert feature(v, "yesterday") == 1  # 8. gün
    assert feature(v, "last_7_days") == pytest.approx(4 / 6)  # 2.-8. gün, belirsiz gün hariç
    assert feature(v, "yesterday_overall") == 1.0  # dün ikisi de yapılmış
    assert feature(v, "short_sleep") == 1 and feature(v, "long_sleep") == 0
    assert feature(v, "tue") == 1  # 9. gün salı

    # Bugünün değeri değişince bugünün özellikleri değişmez (sızıntı yok).
    days.values[8, 0] = 0
    assert np.array_equal(Features(days, {}).vector(START + dt.timedelta(days=8), 0)[:3], v[:3])


def test_unknown_yesterday_and_sleep_are_missing_not_zero():
    days = matrix({"read": [1, NAN, 1]})
    v = Features(days, {}).vector(START + dt.timedelta(days=2), 0)
    assert np.isnan(feature(v, "yesterday"))
    assert np.isnan(feature(v, "short_sleep"))
    # Hiç takip edilmeyen bir günden sonra (veride yok) dün de bilinmiyor.
    v = Features(days, {}).vector(START + dt.timedelta(days=10), 0)
    assert np.isnan(feature(v, "yesterday")) and np.isnan(feature(v, "yesterday_overall"))


def weekly_pattern(weeks: int) -> list[float]:
    return [1.0 if day in (0, 2, 4) else 0.0 for _ in range(weeks) for day in range(7)]


def test_a_weekday_pattern_is_learned():
    days = matrix({"gym": weekly_pattern(20)})  # pazartesi, çarşamba, cuma; 20 hafta

    result = evaluate(days, {})
    gym = result.habits[0]
    assert gym.days > 50  # ilk ~2 ay sadece eğitim için
    assert gym.skill > 0.8  # neredeyse kusursuz
    assert gym.brier_model < gym.brier_recent  # son 7 gün haftanın gününü bilemez


def test_streaks_are_learned_from_yesterday():
    rng = np.random.default_rng(0)
    values, state = [], 1.0
    for _ in range(150):  # %90 ihtimalle dünü tekrar eder: uzun seriler
        state = state if rng.random() < 0.9 else 1 - state
        values.append(state)

    habit = evaluate(matrix({"walk": values}), {}).habits[0]
    assert habit.skill > 0.3


def test_random_habits_are_not_predictable():
    rng = np.random.default_rng(1)
    coin = list((rng.random(200) < 0.5).astype(float))

    habit = evaluate(matrix({"coin": coin}), {}).habits[0]
    assert habit.skill < 0.05  # dürüst sonuç: modelin ortalamaya üstünlüğü yok


def test_recent_days_weigh_more_when_habits_change():
    # 120 gün %80 yapılıyor, sonra bırakılıyor (%10); haftanın günü deseni yok.
    rng = np.random.default_rng(2)
    values = list((rng.random(120) < 0.8).astype(float)) + list(
        (rng.random(90) < 0.1).astype(float)
    )
    days = matrix({"run": values})

    equal = evaluate(days, {}).habits[0]
    recent = evaluate(days, {}, half_life=30).habits[0]
    assert recent.brier_model < equal.brier_model


def test_too_little_history_is_not_evaluated():
    result = evaluate(matrix({"read": [1.0, 0.0] * 20}), {})  # 40 gün
    assert result.habits == []


def test_forecast_for_the_next_day_explains_itself():
    days = matrix({"gym": weekly_pattern(12)})  # son gün pazar
    [gym] = forecast(days, {})

    assert gym.date == START + dt.timedelta(days=12 * 7)  # pazartesi
    assert gym.probability > 0.8  # pazartesi hep yapılıyor
    assert gym.average == pytest.approx(3 / 7, abs=0.001)
    assert gym.factors[0].factor == "weekday" and gym.factors[0].effect > 0
    assert gym.factors[0].value == 0  # pazartesi
    yesterday = next(f for f in gym.factors if f.factor == "yesterday")
    assert yesterday.value == 0  # pazar yapılmadı


def test_outlook_puts_reliable_habits_first():
    rng = np.random.default_rng(3)
    coin = list((rng.random(12 * 7) < 0.5).astype(float))
    result = outlook(matrix({"coin": coin, "gym": weekly_pattern(12)}), {})

    assert result.date == START + dt.timedelta(days=12 * 7)
    assert [h.habit for h in result.habits] == ["gym", "coin"]
    assert result.habits[0].reliability == "good"
    assert result.habits[1].reliability == "none"
    assert len(result.habits[0].factors) == 2


def test_reliability_levels():
    assert reliability(0.25) == "good"
    assert reliability(0.05) == "weak"
    assert reliability(-0.1) == "none"
    assert reliability(None) == "unknown"


def test_forecast_skips_habits_no_longer_tracked():
    old = [1.0, 0.0, 0.0] * 30 + [NAN] * 31  # son ay takip edilmemiş
    days = matrix({"old": old, "gym": weekly_pattern(18)[:121]}, start=dt.date(2026, 1, 1))
    assert [f.habit for f in forecast(days, {})] == ["gym"]


@pytest.mark.integration
def test_demo_habits_are_random_so_the_model_cannot_beat_the_average(session):
    load_demo(session, EXAMPLE)
    session.flush()
    connection = session.connection()

    result = evaluate(load_days(connection), load_sleep(connection))

    assert result.habits  # Mart, Ocak+Şubat ile tahmin edildi
    assert result.overall.skill < 0.1  # demo verisi rastgele üretildi
