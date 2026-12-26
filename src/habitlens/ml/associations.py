"""Birliktelik kuralları: hangi alışkanlıklar aynı gün birlikte yapılıyor?

Market sepeti analizindeki ("ekmek alan süt de alıyor") yöntemin aynısı; sepet yerine
gün, ürün yerine alışkanlık. A -> B kuralı için, ikisinin de takip edildiği günlerde:

* güven (confidence):  A yapılan günlerin kaçında B de yapılmış -> P(B | A)
* taban (base rate):   B'nin genel olarak yapılma oranı -> P(B)
* lift:                güven / taban. 1 = bağımsız; 1.3 = A yapılan günlerde B %30 daha
                       sık; 0.7 = %30 daha seyrek.

Şans eseri mi? 300 günde lift 1.15 tesadüf olabilir. Her çift için Fisher'ın kesin testi
(2x2 tablo) bir p-değeri verir. 20 alışkanlıkta 190 çift test edildiği için, hiçbir
ilişki olmasa bile %5 eşikte ~10 çift "anlamlı" çıkardı (çoklu karşılaştırma sorunu).
Bu yüzden Benjamini-Hochberg düzeltmesiyle q-değeri hesaplanır: q < 0.1 olan kuralların
beklenen en fazla %10'u yanlış alarmdır.

Lift neden-sonuç söylemez: iki alışkanlık aynı sebepten (ör. iyi bir gün) birlikte
artıyor olabilir.
"""

from dataclasses import dataclass
from math import comb

import numpy as np

from habitlens.ml.dataset import DayMatrix

MIN_DAYS = 30  # iki alışkanlığın birlikte takip edildiği en az gün
MIN_DONE = 10  # A'nın yapıldığı en az gün: güven oranı az veriden hesaplanmasın


@dataclass
class Rule:
    habit: str  # A
    name: str
    then: str  # B
    then_name: str
    days: int  # ikisinin de takip edildiği gün
    habit_days: int  # A'nın yapıldığı gün
    confidence: float  # P(B | A)
    base_rate: float  # P(B)
    lift: float
    p_value: float  # Fisher'ın kesin testi
    q_value: float  # Benjamini-Hochberg ile düzeltilmiş


def fisher_exact(a: int, b: int, c: int, d: int) -> float:
    """2x2 tablo [[a, b], [c, d]] için iki yönlü Fisher kesin testi p-değeri.

    Satır ve sütun toplamları sabitken, gözlenen tablo kadar ya da daha olasılıksız
    bütün tabloların olasılıkları toplanır (hipergeometrik dağılım).
    """
    row1, col1, n = a + b, a + c, a + b + c + d
    total = comb(n, row1)

    def probability(x: int) -> float:
        return comb(col1, x) * comb(n - col1, row1 - x) / total

    observed = probability(a)
    low, high = max(0, row1 - (n - col1)), min(row1, col1)
    p = sum(
        probability(x)
        for x in range(low, high + 1)
        if probability(x) <= observed * (1 + 1e-9)  # kayan nokta payı
    )
    return min(1.0, p)


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Çoklu test düzeltmesi: her p-değeri için q-değeri (aynı sırada)."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    q = [0.0] * m
    smallest = 1.0
    for rank in range(m, 0, -1):  # büyükten küçüğe: q, p'lerle birlikte artan kalmalı
        i = order[rank - 1]
        smallest = min(smallest, p_values[i] * m / rank)
        q[i] = smallest
    return q


def association_rules(matrix: DayMatrix, max_q: float = 0.1) -> list[Rule]:
    """Şansla açıklanamayan (q <= max_q) kurallar, en güçlüsü (lift 1'den en uzak) önce."""
    tables = {}  # (i, j) -> (both, a_only, b_only, neither); i < j
    n_habits = len(matrix.habits)
    for i in range(n_habits):
        for j in range(i + 1, n_habits):
            known = ~np.isnan(matrix.values[:, i]) & ~np.isnan(matrix.values[:, j])
            a, b = matrix.values[known, i], matrix.values[known, j]
            both = int((a * b).sum())
            tables[(i, j)] = (both, int(a.sum()) - both, int(b.sum()) - both, len(a))

    tested = {key: t for key, t in tables.items() if t[3] >= MIN_DAYS}
    keys = list(tested)
    p_values = [
        fisher_exact(both, a_only, b_only, days - both - a_only - b_only)
        for both, a_only, b_only, days in tested.values()
    ]
    q_values = dict(zip(keys, benjamini_hochberg(p_values), strict=True))
    p_by_key = dict(zip(keys, p_values, strict=True))

    rules = []
    for (i, j), (both, a_only, b_only, days) in tested.items():
        if q_values[(i, j)] > max_q:
            continue
        done = {i: both + a_only, j: both + b_only}
        for first, second in [(i, j), (j, i)]:  # iki yön: güven oranları farklı
            if done[first] < MIN_DONE or done[second] == 0:
                continue
            confidence = both / done[first]
            base_rate = done[second] / days
            a, b = matrix.habits[first], matrix.habits[second]
            rules.append(
                Rule(
                    a,
                    matrix.names[a],
                    b,
                    matrix.names[b],
                    days,
                    done[first],
                    round(confidence, 3),
                    round(base_rate, 3),
                    round(confidence / base_rate, 2),
                    p_by_key[(i, j)],
                    q_values[(i, j)],
                )
            )
    return sorted(rules, key=lambda r: abs(r.lift - 1), reverse=True)
