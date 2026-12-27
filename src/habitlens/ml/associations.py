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

Ay etkisi (karıştırıcı değişken): Bir ay çok motive olup her şeyi daha sık yaptıysan,
aralarında gün içinde hiçbir bağ olmayan iki alışkanlık da bütün günler birlikte
sayılınca "birlikte yapılıyor" görünür (Simpson paradoksu). Bu yüzden varsayılan olarak
karşılaştırma ay içinde yapılır:

* beklenen:  her ay kendi oranlarıyla bağımsız olsaydı A ile B'nin birlikte yapılacağı
             gün sayısı -> sum_ay (A günleri x B günleri / gün)
* lift:      gözlenen birlikte gün / beklenen. Tek ay varken klasik lift'e eşittir.
* test:      Cochran-Mantel-Haenszel; 2x2 tabloyu her ay için ayrı kurar, sapmaları
             toplar. Fisher testi ayları ayırmayan (pooled) karşılaştırmada kullanılır.

Lift neden-sonuç söylemez: iki alışkanlık aynı sebepten (ör. iyi bir gün) birlikte
artıyor olabilir.
"""

from dataclasses import dataclass
from math import comb, erfc, sqrt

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
    base_rate: float  # A'dan bağımsız olsaydı beklenen P(B | A); ay içinde hesaplanır
    lift: float  # confidence / base_rate
    pooled_lift: float  # ayları ayırmadan hesaplanan klasik lift (karşılaştırma için)
    p_value: float  # CMH testi (pooled modda Fisher)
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


Table = tuple[int, int, int, int]  # (ikisi de, sadece A, sadece B, gün sayısı)


def expected_both(strata: list[Table]) -> float:
    """A ile B her ay içinde bağımsız olsaydı birlikte yapılacakları beklenen gün sayısı."""
    return sum((both + a) * (both + b) / n for both, a, b, n in strata if n > 0)


def cochran_mantel_haenszel(strata: list[Table]) -> float:
    """Katmanlı (aylara bölünmüş) 2x2 tablolar için CMH testi p-değeri.

    Her katmanda "ikisi de" hücresinin bağımsızlık altındaki beklenen değeri ve varyansı
    hipergeometrik dağılımdan gelir; sapmalar katmanlar boyunca toplanır. İstatistik,
    süreklilik düzeltmesiyle 1 serbestlik dereceli ki-kareye yaklaşır.
    """
    deviation = variance = 0.0
    for both, a_only, b_only, n in strata:
        if n < 2:
            continue  # tek günlük katman bilgi taşımaz
        row1, col1 = both + a_only, both + b_only
        deviation += both - row1 * col1 / n
        variance += row1 * (n - row1) * col1 * (n - col1) / (n * n * (n - 1))
    if variance == 0:
        return 1.0  # hiçbir ayda iki alışkanlık birlikte değişmemiş: test edilemez
    correction = 0.5 if abs(deviation) >= 0.5 else 0.0  # R'daki mantelhaen.test gibi
    statistic = (abs(deviation) - correction) ** 2 / variance
    return erfc(sqrt(statistic / 2))  # ki-kare (1 sd) kuyruk olasılığı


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


def _strata(matrix: DayMatrix, i: int, j: int, by_month: bool) -> list[Table]:
    known = ~np.isnan(matrix.values[:, i]) & ~np.isnan(matrix.values[:, j])
    months = np.array([d.year * 12 + d.month for d in matrix.dates])
    groups = np.unique(months[known]) if by_month else [None]
    strata = []
    for month in groups:
        rows = known if month is None else known & (months == month)
        a, b = matrix.values[rows, i], matrix.values[rows, j]
        both = int((a * b).sum())
        strata.append((both, int(a.sum()) - both, int(b.sum()) - both, len(a)))
    return strata


def association_rules(matrix: DayMatrix, max_q: float = 0.1, by_month: bool = True) -> list[Rule]:
    """Şansla açıklanamayan (q <= max_q) kurallar, en güçlüsü (lift 1'den en uzak) önce.

    by_month=False: ayları ayırmayan klasik analiz (ay etkisine açık).
    """
    tested = {}  # (i, j) -> aylara göre tablolar; i < j
    n_habits = len(matrix.habits)
    for i in range(n_habits):
        for j in range(i + 1, n_habits):
            strata = _strata(matrix, i, j, by_month)
            if sum(t[3] for t in strata) >= MIN_DAYS:
                tested[(i, j)] = strata

    keys = list(tested)
    if by_month:
        p_values = [cochran_mantel_haenszel(tested[k]) for k in keys]
    else:
        p_values = [
            fisher_exact(both, a, b, n - both - a - b)
            for both, a, b, n in (tested[k][0] for k in keys)
        ]
    q_values = dict(zip(keys, benjamini_hochberg(p_values), strict=True))
    p_by_key = dict(zip(keys, p_values, strict=True))

    rules = []
    for (i, j), strata in tested.items():
        if q_values[(i, j)] > max_q:
            continue
        both = sum(t[0] for t in strata)
        days = sum(t[3] for t in strata)
        done = {i: both + sum(t[1] for t in strata), j: both + sum(t[2] for t in strata)}
        expected = expected_both(strata)
        if expected == 0:
            continue
        for first, second in [(i, j), (j, i)]:  # iki yön: güven oranları farklı
            if done[first] < MIN_DONE or done[second] == 0:
                continue
            a, b = matrix.habits[first], matrix.habits[second]
            rules.append(
                Rule(
                    a,
                    matrix.names[a],
                    b,
                    matrix.names[b],
                    days,
                    done[first],
                    round(both / done[first], 3),
                    round(expected / done[first], 3),
                    round(both / expected, 2),
                    round(both * days / (done[i] * done[j]), 2),
                    p_by_key[(i, j)],
                    q_values[(i, j)],
                )
            )
    return sorted(rules, key=lambda r: abs(r.lift - 1), reverse=True)


def main() -> None:
    """Ay içi ve klasik analizi gerçek veride karşılaştırmak için (çıktı sadece terminalde).

    python -m habitlens.ml.associations [--demo] [--pooled]
    """
    import argparse

    from habitlens.config import get_settings
    from habitlens.db import create_db_engine
    from habitlens.demo import demo_settings
    from habitlens.ml.dataset import load_days

    parser = argparse.ArgumentParser(description="Birliktelik kuralları")
    parser.add_argument("--demo", action="store_true", help="demo veritabanında")
    parser.add_argument("--pooled", action="store_true", help="ayları ayırmadan (klasik)")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(demo_settings(settings) if args.demo else settings)
    with engine.connect() as connection:
        rules = association_rules(load_days(connection), by_month=not args.pooled)
    seen = set()
    for r in rules:
        if (pair := frozenset((r.habit, r.then))) in seen:
            continue
        seen.add(pair)
        print(
            f"{r.name:28} -> {r.then_name:28} %{r.confidence * 100:3.0f} "
            f"(beklenen %{r.base_rate * 100:3.0f})  x{r.lift:.2f}  "
            f"[ayırmadan x{r.pooled_lift:.2f}]  q={r.q_value:.3g}  {r.days} gün"
        )
    print(f"{len(seen)} çift")


if __name__ == "__main__":
    main()
