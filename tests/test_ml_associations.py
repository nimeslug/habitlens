import datetime as dt

import numpy as np
import pytest

from habitlens.demo import load_demo
from habitlens.ml.associations import (
    association_rules,
    benjamini_hochberg,
    cochran_mantel_haenszel,
    fisher_exact,
)
from habitlens.ml.dataset import DayMatrix, load_days
from tests.test_views import EXAMPLE

NAN = np.nan


def matrix(columns: dict[str, list[float]]) -> DayMatrix:
    habits = list(columns)
    n = len(next(iter(columns.values())))
    dates = [dt.date(2026, 1, 1) + dt.timedelta(days=i) for i in range(n)]
    values = np.array([columns[h] for h in habits], dtype=float).T
    return DayMatrix(dates, habits, {h: h.title() for h in habits}, values)


def monthly(months: list[dict[str, list[float]]]) -> DayMatrix:
    """Her sözlük ayrı bir ay (Ocak, Şubat, ...); Şubat da sığsın diye genelde 28 gün."""
    dates, rows = [], []
    for k, columns in enumerate(months):
        habits = list(columns)
        for day, values in enumerate(zip(*columns.values(), strict=True)):
            dates.append(dt.date(2026, k + 1, day + 1))
            rows.append(values)
    return DayMatrix(dates, habits, {h: h.title() for h in habits}, np.array(rows, float))


def month(a_days: int, b_with_a: int, b_without_a: int, days: int = 28) -> dict:
    """a, ayın ilk a_days gününde; b, a'lı günlerin b_with_a'sında, a'sızların b_without_a'sında."""
    a = [1] * a_days + [0] * (days - a_days)
    b = [1] * b_with_a + [0] * (a_days - b_with_a) + [1] * b_without_a
    return {"a": a, "b": b + [0] * (days - len(b))}


def test_habits_done_together_have_a_high_lift():
    # 40 gün: "read" yapılan 20 günün hepsinde "tea" da var; "tea" genelde 25 gün.
    read = [1] * 20 + [0] * 20
    tea = [1] * 20 + [1] * 5 + [0] * 15
    rules = association_rules(matrix({"read": read, "tea": tea}), by_month=False)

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


def test_cmh_matches_statsmodels():
    # statsmodels StratifiedTable.test_null_odds(correction=True) ile aynı değer
    strata = [(8, 2, 3, 20), (5, 5, 1, 15), (9, 1, 4, 18)]
    assert cochran_mantel_haenszel(strata) == pytest.approx(0.0066897, rel=1e-4)


def test_cmh_without_variation_cannot_be_tested():
    # Her ay a hep yapılmış: a'nın b ile ilişkisi hiçbir ayda ölçülemez.
    assert cochran_mantel_haenszel([(10, 0, 0, 10), (4, 6, 0, 10)]) == 1.0


def test_a_good_month_is_not_mistaken_for_an_association():
    # İki "iyi" ayda ikisi de sık, iki "kötü" ayda ikisi de seyrek; ama her ayın
    # içinde birbirlerinden bağımsızlar (a'lı ve a'sız günlerde b aynı oranda).
    good, bad = month(24, 18, 3), month(4, 1, 6)  # iyi: b %75 / %75; kötü: %25 / %25
    days = monthly([good, bad, good, bad])

    pooled = association_rules(days, by_month=False)
    assert pooled and pooled[0].lift > 1.3  # aylar karışınca güçlü bir ilişki görünür
    assert pooled[0].q_value < 0.01

    assert association_rules(days) == []  # ay içinde bakınca ilişki yok


def test_an_association_inside_each_month_is_kept():
    # Her ayda a'lı günlerin çoğunda b var, a'sızlarda nadiren.
    days = monthly([month(14, 12, 2), month(10, 9, 3), month(16, 13, 1)])

    rule = next(r for r in association_rules(days) if (r.habit, r.then) == ("a", "b"))
    assert rule.lift > 1.5
    assert rule.confidence == pytest.approx(34 / 40, abs=1e-3)
    assert rule.lift == pytest.approx(rule.confidence / rule.base_rate, abs=0.01)
    assert rule.q_value < 0.001


def test_with_a_single_month_lift_is_the_classic_lift():
    days = monthly([month(14, 12, 2, days=31)])  # Ocak: 31 gün (en az 30 gerekiyor)
    rule = next(r for r in association_rules(days) if (r.habit, r.then) == ("a", "b"))
    assert rule.lift == rule.pooled_lift


def test_independent_habits_give_no_rule():
    a = [1, 0] * 20
    b = [1, 1, 0, 0] * 10  # a'dan bağımsız: a=1 günlerinin yarısında b=1
    assert association_rules(matrix({"a": a, "b": b})) == []


def test_unknown_days_are_left_out_not_counted_as_not_done():
    read = [1] * 20 + [0] * 20 + [NAN] * 40  # son 40 gün takip edilmedi
    tea = [1] * 20 + [1] * 5 + [0] * 15 + [0] * 40
    rules = association_rules(matrix({"read": read, "tea": tea}), by_month=False)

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
