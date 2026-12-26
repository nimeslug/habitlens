import datetime as dt

import numpy as np
import pytest

from habitlens.demo import load_demo
from habitlens.ml.associations import association_rules, benjamini_hochberg, fisher_exact
from habitlens.ml.dataset import DayMatrix, load_days
from tests.test_views import EXAMPLE

NAN = np.nan


def matrix(columns: dict[str, list[float]]) -> DayMatrix:
    habits = list(columns)
    n = len(next(iter(columns.values())))
    dates = [dt.date(2026, 1, 1) + dt.timedelta(days=i) for i in range(n)]
    values = np.array([columns[h] for h in habits], dtype=float).T
    return DayMatrix(dates, habits, {h: h.title() for h in habits}, values)


def test_habits_done_together_have_a_high_lift():
    # 40 gün: "read" yapılan 20 günün hepsinde "tea" da var; "tea" genelde 25 gün.
    read = [1] * 20 + [0] * 20
    tea = [1] * 20 + [1] * 5 + [0] * 15
    rules = association_rules(matrix({"read": read, "tea": tea}))

    rule = next(r for r in rules if (r.habit, r.then) == ("read", "tea"))
    assert rule.confidence == 1.0  # read yapılan her gün tea de var
    assert rule.base_rate == 0.625  # tea genel olarak 25/40
    assert rule.lift == 1.6
    assert rule.days == 40 and rule.habit_days == 20
    assert rule.q_value < 0.001  # şansla açıklanamaz


def test_fisher_exact_matches_known_values():
    # Fisher'ın "çay tadımı" deneyi: [[3, 1], [1, 3]] -> iki yönlü p = 0.4857
    assert fisher_exact(3, 1, 1, 3) == pytest.approx(0.4857, abs=1e-4)
    assert fisher_exact(10, 0, 0, 10) == pytest.approx(1.0825e-05, rel=1e-3)


def test_benjamini_hochberg():
    # Bilinen örnek: p = [0.01, 0.04, 0.03, 0.005] -> q = [0.02, 0.04, 0.04, 0.02]
    q = benjamini_hochberg([0.01, 0.04, 0.03, 0.005])
    assert q == pytest.approx([0.02, 0.04, 0.04, 0.02])


def test_independent_habits_give_no_rule():
    a = [1, 0] * 20
    b = [1, 1, 0, 0] * 10  # a'dan bağımsız: a=1 günlerinin yarısında b=1
    assert association_rules(matrix({"a": a, "b": b})) == []


def test_unknown_days_are_left_out_not_counted_as_not_done():
    read = [1] * 20 + [0] * 20 + [NAN] * 40  # son 40 gün takip edilmedi
    tea = [1] * 20 + [1] * 5 + [0] * 15 + [0] * 40
    rules = association_rules(matrix({"read": read, "tea": tea}))

    rule = next(r for r in rules if (r.habit, r.then) == ("read", "tea"))
    assert rule.days == 40  # takip edilmeyen 40 gün hesaba katılmadı
    assert rule.base_rate == 0.625


def test_too_little_data_gives_no_rule():
    read = [1] * 5 + [0] * 25  # sadece 5 gün yapılmış
    tea = [1] * 5 + [0] * 25
    assert association_rules(matrix({"read": read, "tea": tea})) == []


@pytest.mark.integration
def test_day_matrix_from_the_database(session):
    load_demo(session, EXAMPLE)
    session.flush()

    days = load_days(session.connection())

    assert len(days.dates) == 31 + 24 + 31  # takip edilmeyen 4 gün yok
    assert len(days.habits) == 6
    exercise = days.column("exercise")
    assert int(np.nansum(exercise[:31])) == 11  # Ocak: 11 gün
