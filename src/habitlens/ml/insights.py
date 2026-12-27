"""Öneri motoru: verideki güçlü örüntüleri, kanıtıyla birlikte öne çıkarmak.

Beş tür içgörü:

* trend    son ay, önceki (en fazla) 3 aya göre belirgin şekilde düştü ya da yükseldi
* weekday  hafta sonu ile hafta içi arasında belirgin fark
* sleep    6 saatten kısa uykudan sonraki günlerde belirgin fark
* pairing  iki alışkanlık aynı ay içinde belirgin şekilde birlikte (ya da ayrı) yapılıyor
* streak   devam eden bir seri, rekoruna yakın ya da rekorda

Bir örüntü sadece iki koşul birlikte sağlanınca gösterilir:
1. Şansla açıklanamaz: test p-değerleri, her tür için Benjamini-Hochberg ile düzeltilir
   ve q <= MAX_Q olmalı (190 çift ya da 20 alışkanlık tek tek denenince "şanslı"
   sonuçlar kaçınılmaz).
2. Önemsenecek kadar büyük: fark en az MIN_DIFFERENCE (15 yüzde puan). Çok veride
   çok küçük farklar da "anlamlı" çıkar; önemli olmazlar.

Hafta günü ve uyku karşılaştırmaları ay içinde yapılır (Cochran-Mantel-Haenszel): kısa
uykular belli aylarda yoğunlaştıysa, o ayların genel düşüklüğü uykuya yazılmasın.

Seriler istatistik değil, olgudur; test edilmez.

Sadece hâlâ takip edilen alışkanlıklar (son ayda verisi olanlar) için öneri yapılır:
bırakılmış bir alışkanlık hakkında "hafta sonu küçük bir hedef koy" demek işe yaramaz.

Bunlar örüntüdür, neden-sonuç değil. Metinler ve "deneme fikirleri" arayüzde yazılır;
burası sadece kanıtı (oranlar, gün sayıları, q-değerleri) üretir.
"""

import datetime as dt
from dataclasses import dataclass

import numpy as np

from habitlens.ml.associations import (
    Table,
    association_rules,
    benjamini_hochberg,
    cochran_mantel_haenszel,
    expected_both,
    fisher_exact,
)
from habitlens.ml.dataset import DayMatrix

MAX_Q = 0.1
MIN_DIFFERENCE = 0.15  # yüzde 15 puan
MIN_GROUP_DAYS = 10  # karşılaştırılan iki grubun her biri en az bu kadar gün
MIN_LIFT_CHANGE = 0.3  # birliktelik: lift >= 1.3 ya da <= 0.7
PER_KIND = 3  # her türden en fazla


@dataclass
class Insight:
    kind: str  # "trend", "weekday", "sleep", "pairing", "streak"
    habit: str
    name: str
    direction: str  # trend: up/down; weekday: weekend_higher/weekend_lower;
    #                 sleep: less/more; pairing: together/apart; streak: record/near_record
    value: float  # odaktaki oran (streak: devam eden seri, gün)
    baseline: float  # karşılaştırma oranı (streak: rekor, gün)
    days: int  # odaktaki gün sayısı
    q_value: float | None  # streak için None
    other: str | None = None  # pairing: ikinci alışkanlık
    other_name: str | None = None

    @property
    def difference(self) -> float:
        return self.value - self.baseline


def _months(matrix: DayMatrix) -> np.ndarray:
    return np.array([d.year * 12 + d.month for d in matrix.dates])


def _significant(candidates: list[tuple[float, Insight]]) -> list[Insight]:
    """BH düzeltmesi, eşikler ve sıralama; candidates: (p-değeri, içgörü)."""
    if not candidates:
        return []
    q_values = benjamini_hochberg([p for p, _ in candidates])
    kept = []
    for q, (_, insight) in zip(q_values, candidates, strict=True):
        insight.q_value = q
        if q <= MAX_Q and abs(insight.difference) >= MIN_DIFFERENCE:
            kept.append(insight)
    kept.sort(key=lambda i: abs(i.difference), reverse=True)
    return kept[:PER_KIND]


def _compare_within_months(
    flag: np.ndarray, outcome: np.ndarray, months: np.ndarray
) -> tuple[float, float, float, int, int, float] | None:
    """flag=1 günlerle flag=0 günleri outcome açısından, ay içinde karşılaştırır.

    Dönüş: (flag günlerinde oran, diğer günlerde oran, CMH p, flag gün sayısı,
    diğer gün sayısı, ay içi sapma: + ise flag günlerinde daha sık). Yetersiz veri: None.
    """
    known = ~np.isnan(flag) & ~np.isnan(outcome)
    flag, outcome, months = flag[known], outcome[known], months[known]
    n_flag, n_other = int(flag.sum()), int((1 - flag).sum())
    if n_flag < MIN_GROUP_DAYS or n_other < MIN_GROUP_DAYS:
        return None
    strata: list[Table] = []
    for month in np.unique(months):
        rows = months == month
        f, o = flag[rows], outcome[rows]
        both = int((f * o).sum())
        strata.append((both, int(f.sum()) - both, int(o.sum()) - both, int(rows.sum())))
    deviation = sum(s[0] for s in strata) - expected_both(strata)
    rate_flag = float(outcome[flag == 1].mean())
    rate_other = float(outcome[flag == 0].mean())
    return rate_flag, rate_other, cochran_mantel_haenszel(strata), n_flag, n_other, deviation


def trends(matrix: DayMatrix) -> list[Insight]:
    """Son ay, önceki en fazla 3 aya göre (Fisher kesin testi)."""
    months = _months(matrix)
    last = months.max()
    candidates = []
    for j, habit in enumerate(matrix.habits):
        column = matrix.values[:, j]
        known = ~np.isnan(column)
        earlier = sorted({m for m in months[known] if m < last})[-3:]
        recent = column[known & (months == last)]
        before = column[known & np.isin(months, earlier)]
        if len(recent) < MIN_GROUP_DAYS or len(before) < 2 * MIN_GROUP_DAYS:
            continue
        a, b = int(recent.sum()), len(recent) - int(recent.sum())
        c, d = int(before.sum()), len(before) - int(before.sum())
        rate, base = recent.mean(), before.mean()
        candidates.append(
            (
                fisher_exact(a, b, c, d),
                Insight(
                    "trend",
                    habit,
                    matrix.names[habit],
                    "up" if rate > base else "down",
                    round(float(rate), 3),
                    round(float(base), 3),
                    len(recent),
                    None,
                ),
            )
        )
    return _significant(candidates)


def weekdays(matrix: DayMatrix) -> list[Insight]:
    """Hafta sonu ile hafta içi, ay içinde karşılaştırılır."""
    weekend = np.array([1.0 if d.weekday() >= 5 else 0.0 for d in matrix.dates])
    months = _months(matrix)
    candidates = []
    for j, habit in enumerate(matrix.habits):
        result = _compare_within_months(weekend, matrix.values[:, j], months)
        if result is None:
            continue
        rate_weekend, rate_weekday, p, n_weekend, _, deviation = result
        if (rate_weekend - rate_weekday) * deviation <= 0:
            continue  # ay içinde yön tersine dönüyor: tutarsız, gösterme
        direction = "weekend_higher" if rate_weekend > rate_weekday else "weekend_lower"
        insight = Insight(
            "weekday",
            habit,
            matrix.names[habit],
            direction,
            round(rate_weekend, 3),
            round(rate_weekday, 3),
            n_weekend,
            None,
        )
        candidates.append((p, insight))
    return _significant(candidates)


def sleep_effects(matrix: DayMatrix, sleep: dict[dt.date, str]) -> list[Insight]:
    """Kısa uykudan (< 6 sa) sonraki günler ile diğer günler, ay içinde."""
    short = np.array(
        [np.nan if d not in sleep else float(sleep[d] == "short") for d in matrix.dates]
    )
    months = _months(matrix)
    candidates = []
    for j, habit in enumerate(matrix.habits):
        result = _compare_within_months(short, matrix.values[:, j], months)
        if result is None:
            continue
        rate_short, rate_other, p, n_short, _, deviation = result
        if (rate_short - rate_other) * deviation <= 0:
            continue
        insight = Insight(
            "sleep",
            habit,
            matrix.names[habit],
            "less" if rate_short < rate_other else "more",
            round(rate_short, 3),
            round(rate_other, 3),
            n_short,
            None,
        )
        candidates.append((p, insight))
    return _significant(candidates)


def pairings(matrix: DayMatrix) -> list[Insight]:
    """Ay içi birliktelik kuralları (CMH, BH zaten uygulanmış); her çift bir kez."""
    seen, result = set(), []
    for rule in association_rules(matrix, max_q=MAX_Q):
        pair = frozenset((rule.habit, rule.then))
        if pair in seen or abs(rule.lift - 1) < MIN_LIFT_CHANGE:
            continue
        if abs(rule.confidence - rule.base_rate) < MIN_DIFFERENCE:
            continue
        seen.add(pair)
        result.append(
            Insight(
                "pairing",
                rule.habit,
                rule.name,
                "together" if rule.lift > 1 else "apart",
                rule.confidence,
                rule.base_rate,
                rule.habit_days,
                rule.q_value,
                rule.then,
                rule.then_name,
            )
        )
    return result[:PER_KIND]


def _runs(values: np.ndarray, dates: list[dt.date]) -> tuple[int, int]:
    """(en uzun seri, son günde biten seri). Seri: art arda takvim günlerinde 'yapıldı'."""
    longest = current = 0
    previous = None
    for value, date in zip(values, dates, strict=True):
        consecutive = previous is not None and (date - previous).days == 1
        if value == 1:  # belirsiz (NaN) ya da yapılmadı seriyi bitirir
            current = current + 1 if consecutive else 1
        else:
            current = 0
        longest = max(longest, current)
        previous = date
    return longest, current


def streaks(matrix: DayMatrix, min_current: int = 3, near: float = 0.5) -> list[Insight]:
    """Son günde hâlâ devam eden ve rekorunun en az yarısına ulaşmış seriler."""
    result = []
    for j, habit in enumerate(matrix.habits):
        longest, current = _runs(matrix.values[:, j], matrix.dates)
        if current < min_current or current < near * longest:
            continue
        result.append(
            Insight(
                "streak",
                habit,
                matrix.names[habit],
                "record" if current >= longest else "near_record",
                float(current),
                float(longest),
                current,
                None,
            )
        )
    result.sort(key=lambda i: (i.direction != "record", -i.value))
    return result[:PER_KIND]


def active_habits(matrix: DayMatrix) -> set[str]:
    """Son ayda (verideki son günün ayında) en az bir günü bilinen alışkanlıklar."""
    months = _months(matrix)
    last = months == months.max()
    known = ~np.isnan(matrix.values[last])
    return {h for j, h in enumerate(matrix.habits) if known[:, j].any()}


def insights(matrix: DayMatrix, sleep: dict[dt.date, str]) -> list[Insight]:
    if len(matrix.dates) < 2 * MIN_GROUP_DAYS:
        return []
    found = [
        *streaks(matrix),
        *trends(matrix),
        *sleep_effects(matrix, sleep),
        *weekdays(matrix),
        *pairings(matrix),
    ]
    active = active_habits(matrix)
    return [i for i in found if i.habit in active and (i.other is None or i.other in active)]


def main() -> None:
    """Önerileri terminalde göster.

    python -m habitlens.ml.insights [--demo]
    """
    import argparse

    from habitlens.config import get_settings
    from habitlens.db import create_db_engine
    from habitlens.demo import demo_settings
    from habitlens.ml.dataset import load_days
    from habitlens.ml.predict import load_sleep

    parser = argparse.ArgumentParser(description="Öneri motoru")
    parser.add_argument("--demo", action="store_true", help="demo veritabanında")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(demo_settings(settings) if args.demo else settings)
    with engine.connect() as connection:
        found = insights(load_days(connection), load_sleep(connection))
    for i in found:
        name = i.name if i.other_name is None else f"{i.name} + {i.other_name}"
        q = "" if i.q_value is None else f"  q={i.q_value:.3g}"
        if i.kind == "streak":
            print(
                f"{i.kind:8} {name:40} {i.direction:15} {i.value:.0f} gün (rekor {i.baseline:.0f})"
            )
        else:
            print(
                f"{i.kind:8} {name:40} {i.direction:15} "
                f"%{i.value * 100:3.0f} vs %{i.baseline * 100:3.0f}  ({i.days} gün){q}"
            )
    print(f"{len(found)} öneri")


if __name__ == "__main__":
    main()
