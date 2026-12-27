"""Gün tipleri: benzer günleri k-means ile gruplamak (denetimsiz öğrenme).

Her gün bir vektör:
* sürekli takip edilen alışkanlıklar (1 yapıldı / 0 yapılmadı)
* o gün takip edilen bütün alışkanlıkların yapılma oranı (genel tempo)
* uyku: kısa (< 6 sa) ve uzun (>= 8 sa) gece göstergeleri

Neden sadece "sürekli takip edilen" alışkanlıklar? Alışkanlık listesi aydan aya değişti.
Sadece birkaç ay takip edilen bir alışkanlığı da katsaydık, k-means günleri "hangi
alışkanlık listesinin olduğu aya ait" diye gruplardı; bulduğumuz şey gün tipi değil
dönem olurdu. Günlerin en az COVERAGE kadarında bilinen alışkanlıklar kullanılır;
bunlardaki az sayıdaki boşluk alışkanlığın ortalamasıyla doldurulur.

Kaç grup? k = 2..6 denenir; silhouette skoru en yüksek olan seçilir. Silhouette her gün
için "kendi grubuna, en yakın diğer gruptan ne kadar yakın" sorusunu -1..1 arasında
cevaplar (Kaufman ve Rousseeuw'nun kaba ölçeği: > 0,5 güçlü, 0,25-0,5 zayıf yapı,
< 0,25 belirgin bir yapı yok).

Küçük gruplar: Veri 0/1'lerden oluştuğu için birebir aynı günler çok. k büyüyünce
k-means birkaç "tuhaf" günü kendi minik grubuna ayırır; o minik grup kusursuz derecede
sıkı olduğu için silhouette yükselir, ama 3 günlük bir "gün tipi" bir şey anlatmaz. Bu
yüzden her grubun günlerin en az MIN_SHARE kadarını kapsadığı k'lar arasından seçilir;
eşitlikte küçük k (daha basit açıklama) kazanır.

Kararlı mı? k-means rastgele başlangıçla çalışır. Farklı başlangıçlar farklı gruplar
veriyorsa, bulunan "tipler" verinin değil şansın ürünüdür. Bu yüzden aynı k ile
STABILITY_RUNS kez, her seferinde tek başlangıçla çalıştırılır ve sonuçların birbirine
benzerliği düzeltilmiş Rand indeksiyle (ARI; 1 = aynı gruplama, 0 = şans düzeyi) ölçülür.
"""

import datetime as dt
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

from habitlens.ml.dataset import DayMatrix

COVERAGE = 0.7  # alışkanlık, günlerin en az %70'inde bilinmeli
K_RANGE = range(2, 7)
STABILITY_RUNS = 20
MIN_DAYS = 30
MIN_SHARE = 0.05  # her gün tipi günlerin en az %5'i
SEED = 0


@dataclass
class DayFeatures:
    dates: list[dt.date]
    names: list[str]  # sütun adları (okunaklı)
    keys: list[str]  # sütun kodları: alışkanlık slug'ı, "overall", "short_sleep", "long_sleep"
    values: np.ndarray  # (gün, sütun); hepsi 0-1 arası


def day_features(matrix: DayMatrix, sleep: dict[dt.date, str]) -> DayFeatures:
    known = ~np.isnan(matrix.values)
    keep = [j for j in range(len(matrix.habits)) if known[:, j].mean() >= COVERAGE]
    habits = matrix.values[:, keep].copy()
    for column in range(habits.shape[1]):  # az sayıdaki boşluk: alışkanlığın ortalaması
        missing = np.isnan(habits[:, column])
        habits[missing, column] = np.nanmean(habits[:, column])

    with np.errstate(all="ignore"):  # hiç bilinmeyen gün yok ama yine de güvenli
        overall = np.nanmean(matrix.values, axis=1)
    bands = [sleep.get(d) for d in matrix.dates]
    short = np.array([np.nan if b is None else float(b == "short") for b in bands])
    long_ = np.array([np.nan if b is None else float(b == "long") for b in bands])
    extra = np.column_stack([overall, short, long_])
    for column in range(extra.shape[1]):
        missing = np.isnan(extra[:, column])
        if missing.all():
            extra[:, column] = 0.0  # hiç uyku kaydı yok
        else:
            extra[missing, column] = np.nanmean(extra[:, column])

    slugs = [matrix.habits[j] for j in keep]
    return DayFeatures(
        list(matrix.dates),
        [matrix.names[s] for s in slugs] + ["Genel tempo", "Kısa uyku", "Uzun uyku"],
        slugs + ["overall", "short_sleep", "long_sleep"],
        np.column_stack([habits, extra]),
    )


@dataclass
class Trait:
    key: str
    name: str
    value: float  # bu gün tipinde ortalama (oran)
    overall: float  # bütün günlerde ortalama


@dataclass
class DayType:
    id: int
    days: int
    share: float
    traits: list[Trait]  # genelden en çok ayrılanlar önce
    weekdays: list[int]  # pazartesi..pazar gün sayıları
    months: dict[str, int]  # "2026-03" -> gün sayısı


@dataclass
class Clustering:
    features: list[str]  # kullanılan sütunlar
    silhouettes: dict[int, float]  # k -> skor
    k: int  # her grubu yeterince büyük olan k'lar içinde en yüksek silhouette
    allowed: list[int]  # her grubu günlerin en az MIN_SHARE'i olan k'lar
    silhouette: float
    structure: str  # "strong", "weak", "none"
    stability: float  # tek başlangıçlı çalıştırmalar arasında ortalama ARI
    types: list[DayType]
    labels: dict[dt.date, int]  # gün -> tip


def structure(silhouette: float) -> str:
    return "strong" if silhouette > 0.5 else "weak" if silhouette >= 0.25 else "none"


def stability(x: np.ndarray, k: int, runs: int = STABILITY_RUNS) -> float:
    labels = [KMeans(k, n_init=1, random_state=SEED + run).fit_predict(x) for run in range(runs)]
    scores = [adjusted_rand_score(a, b) for a, b in combinations(labels, 2)]
    return round(float(np.mean(scores)), 3)


def _describe(features: DayFeatures, labels: np.ndarray) -> list[DayType]:
    overall = features.values.mean(axis=0)
    types = []
    for cluster in range(labels.max() + 1):
        rows = labels == cluster
        means = features.values[rows].mean(axis=0)
        traits = [
            Trait(key, name, round(float(m), 3), round(float(o), 3))
            for key, name, m, o in zip(features.keys, features.names, means, overall, strict=True)
        ]
        traits.sort(key=lambda t: abs(t.value - t.overall), reverse=True)
        dates = [d for d, keep in zip(features.dates, rows, strict=True) if keep]
        weekdays = [sum(d.weekday() == w for d in dates) for w in range(7)]
        months: dict[str, int] = {}
        for d in dates:
            months[f"{d.year}-{d.month:02d}"] = months.get(f"{d.year}-{d.month:02d}", 0) + 1
        types.append(
            DayType(
                cluster, int(rows.sum()), round(float(rows.mean()), 3), traits, weekdays, months
            )
        )
    # Tipleri genel tempoya göre sırala: 0 = en yoğun günler
    types.sort(key=lambda t: -next(tr.value for tr in t.traits if tr.key == "overall"))
    return types


def cluster_days(matrix: DayMatrix, sleep: dict[dt.date, str]) -> Clustering | None:
    if len(matrix.dates) < MIN_DAYS:
        return None
    features = day_features(matrix, sleep)
    x = features.values
    silhouettes, allowed = {}, []
    for k in K_RANGE:
        labels = KMeans(k, n_init=10, random_state=SEED).fit_predict(x)
        silhouettes[k] = round(float(silhouette_score(x, labels)), 3)
        if np.bincount(labels).min() >= MIN_SHARE * len(x):
            allowed.append(k)
    if not allowed:
        return None  # her k'da minik gruplar var: anlamlı gün tipi yok
    k = max(allowed, key=lambda k: (silhouettes[k], -k))
    labels = KMeans(k, n_init=10, random_state=SEED).fit_predict(x)
    types = _describe(features, labels)

    # Etiketleri sıralı tiplere göre yeniden numarala (0 = en yoğun)
    renumber = {t.id: new for new, t in enumerate(types)}
    for new, t in enumerate(types):
        t.id = new
    return Clustering(
        features.names,
        silhouettes,
        k,
        allowed,
        silhouettes[k],
        structure(silhouettes[k]),
        stability(x, k),
        types,
        {d: renumber[int(c)] for d, c in zip(features.dates, labels, strict=True)},
    )


def main() -> None:
    """Gün tiplerini terminalde göster.

    python -m habitlens.ml.cluster [--demo]
    """
    import argparse

    from habitlens.config import get_settings
    from habitlens.db import create_db_engine
    from habitlens.demo import demo_settings
    from habitlens.ml.dataset import load_days
    from habitlens.ml.predict import load_sleep

    parser = argparse.ArgumentParser(description="Gün tipleri")
    parser.add_argument("--demo", action="store_true", help="demo veritabanında")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(demo_settings(settings) if args.demo else settings)
    with engine.connect() as connection:
        result = cluster_days(load_days(connection), load_sleep(connection))
    if result is None:
        print("Yeterli gün yok.")
        return

    print("Özellikler:", ", ".join(result.features))
    print(
        "Silhouette:",
        "  ".join(
            f"k={k}: {s:.2f}{'' if k in result.allowed else '*'}"
            for k, s in result.silhouettes.items()
        ),
        " (* minik grup var, seçilemez)",
    )
    print(
        f"Seçilen k={result.k}  silhouette={result.silhouette:.2f} ({result.structure})  "
        f"kararlılık (ARI)={result.stability:.2f}"
    )
    days = "Pzt Sal Çar Per Cum Cmt Paz".split()
    for t in result.types:
        print(f"\nTip {t.id}: {t.days} gün (%{t.share * 100:.0f})")
        for trait in t.traits[:4]:
            value, overall = trait.value * 100, trait.overall * 100
            print(f"  {trait.name:28} %{value:3.0f}  (genelde %{overall:3.0f})")
        print("  Günler: " + "  ".join(f"{d} {n}" for d, n in zip(days, t.weekdays, strict=True)))
        print("  Aylar:  " + "  ".join(f"{m[5:]}:{n}" for m, n in sorted(t.months.items())))


if __name__ == "__main__":
    main()
