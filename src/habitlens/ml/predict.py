"""Tahmin modeli: bir sonraki gün bir alışkanlığın yapılma olasılığı.

Her alışkanlık için ayrı bir lojistik regresyon. Bir gün için özellikler sadece o güne
kadar bilinenlerden gelir (gelecekten bilgi sızmaz):

* yesterday          dün bu alışkanlık yapıldı mı (1/0)
* last_7_days        son 7 günde yapılma oranı
* yesterday_overall  dün takip edilen alışkanlıkların kaçta kaçı yapıldı (genel tempo)
* short_sleep        o sabah 6 saatten az uyuyarak mı uyanıldı (1/0)
* long_sleep         8 saat ya da daha fazla mı (1/0)
* mon ... sun        haftanın günü

Bilinmeyen değerler (takip edilmeyen dün, kaydı olmayan uyku) eğitim ortalamasıyla
doldurulur. Uyku saat olarak değil grup olarak giriyor: "5 saatten az" kayıtlarının kesin
değeri yok (bkz. sleep_nights görünümü).

Değerlendirme (rolling origin): her ay, sadece ondan önceki aylarla eğitilen modelle
tahmin edilir; tıpkı gerçek kullanımdaki gibi. Rastgele bölmek geleceği geçmişe sızdırırdı.
Ölçü Brier skoru: tahmin edilen olasılık ile gerçekleşen (1/0) arasındaki farkın karesinin
ortalaması; 0 mükemmel, her güne 0,5 demek 0,25. Model iki basit tahminle karşılaştırılır:

* ortalama    eğitim dönemindeki yapılma oranı (her güne aynı olasılık)
* son 7 gün   son 7 gündeki yapılma oranı

beceri (skill) = 1 - Brier(model) / Brier(ortalama). 0'dan büyükse model ortalamadan
iyidir; 0'a yakın ya da eksi ise bu alışkanlık, bu özelliklerle tahmin edilemiyor demektir.
"""

import datetime as dt
from dataclasses import dataclass

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import Connection, text

from habitlens.ml.dataset import DayMatrix

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
FEATURES = [
    "yesterday",
    "last_7_days",
    "yesterday_overall",
    "short_sleep",
    "long_sleep",
    *WEEKDAYS,
]
# Düzenlileştirme (L2): büyük alpha katsayıları sıfıra, tahmini ortalamaya doğru çeker.
# ~50-300 günle 12 özellik öğrenirken aşırı uyumu (overfitting) frenler; demo verisinde
# (rastgele) alpha=1 ortalamadan %17 kötüydü, alpha=10 ile fark %5'e indi.
# (scikit-learn 1.10'dan önce bu C=1/alpha parametresiydi.)
ALPHA = 10.0
MIN_TRAIN_DAYS = 50  # bundan az günle eğitilen model değerlendirilmez
MIN_EACH_CLASS = 5  # hem "yapıldı" hem "yapılmadı" en az bu kadar gün olmalı


def load_sleep(connection: Connection) -> dict[dt.date, str]:
    """Uyanılan gün -> uyku grubu ("short", "medium", "long")."""
    rows = connection.execute(text("SELECT wake_date, sleep_band FROM sleep_nights")).all()
    return {row.wake_date: row.sleep_band for row in rows}


class Features:
    """Gün x alışkanlık için özellik vektörleri; sadece geçmiş günlere bakar."""

    def __init__(self, matrix: DayMatrix, sleep: dict[dt.date, str]):
        self.matrix = matrix
        self.sleep = sleep
        self.row = {date: i for i, date in enumerate(matrix.dates)}

    def _value(self, date: dt.date, j: int) -> float:
        i = self.row.get(date)
        return np.nan if i is None else self.matrix.values[i, j]

    def vector(self, date: dt.date, j: int) -> np.ndarray:
        yesterday = date - dt.timedelta(days=1)
        week = [self._value(date - dt.timedelta(days=k), j) for k in range(1, 8)]
        known_week = [v for v in week if not np.isnan(v)]
        i = self.row.get(yesterday)
        overall = np.nan
        if i is not None and not np.all(np.isnan(self.matrix.values[i])):
            overall = float(np.nanmean(self.matrix.values[i]))
        band = self.sleep.get(date)
        weekday = [1.0 if date.weekday() == k else 0.0 for k in range(7)]
        return np.array(
            [
                self._value(yesterday, j),
                np.mean(known_week) if known_week else np.nan,
                overall,
                np.nan if band is None else float(band == "short"),
                np.nan if band is None else float(band == "long"),
                *weekday,
            ]
        )

    def examples(self, j: int) -> tuple[list[dt.date], np.ndarray, np.ndarray]:
        """Alışkanlığın bilindiği bütün günler: tarihler, özellikler (X), sonuç (y)."""
        days = [
            d for i, d in enumerate(self.matrix.dates) if not np.isnan(self.matrix.values[i, j])
        ]
        if not days:
            return [], np.empty((0, len(FEATURES))), np.empty(0)
        x = np.array([self.vector(d, j) for d in days])
        y = np.array([self.matrix.values[self.row[d], j] for d in days])
        return days, x, y


def make_model() -> Pipeline:
    # keep_empty_features: eğitimde hiç bilinmeyen bir özellik (ör. uyku kaydı yok)
    # atılmasın; sütun sırası açıklamalar için sabit kalmalı.
    return make_pipeline(
        SimpleImputer(strategy="mean", keep_empty_features=True),
        StandardScaler(),
        LogisticRegression(alpha=ALPHA, max_iter=1000),
    )


def recency_weights(dates: list[dt.date], half_life: float | None) -> np.ndarray | None:
    """Yakın günlere daha çok ağırlık: half_life gün önceki bir gün, son günün yarısı kadar.

    Alışkanlıklar zamanla değişir (yeni bir düzen, bırakılan bir alışkanlık); eski
    ayları yenilerle eşit saymak modeli geçmişte tutar. None: hepsi eşit.
    """
    if half_life is None or not dates:
        return None
    last = max(dates)
    return np.array([0.5 ** ((last - d).days / half_life) for d in dates])


def fit(x: np.ndarray, y: np.ndarray, dates: list[dt.date], half_life: float | None) -> Pipeline:
    weights = recency_weights(dates, half_life)
    return make_model().fit(x, y, logisticregression__sample_weight=weights)


def trainable(y: np.ndarray) -> bool:
    return len(y) >= MIN_TRAIN_DAYS and min(y.sum(), len(y) - y.sum()) >= MIN_EACH_CLASS


def brier(p: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean((p - y) ** 2))


@dataclass
class HabitEvaluation:
    habit: str
    name: str
    days: int  # tahmin edilen (test) gün sayısı
    brier_model: float
    brier_average: float  # her güne eğitim ortalaması
    brier_recent: float  # her güne son 7 günün oranı
    skill: float  # 1 - model / ortalama


@dataclass
class Evaluation:
    habits: list[HabitEvaluation]
    overall: HabitEvaluation  # bütün alışkanlıkların tahminleri birlikte


def _month(date: dt.date) -> int:
    return date.year * 12 + date.month


def _summary(habit: str, name: str, p, average, recent, y) -> HabitEvaluation:
    model, base = brier(p, y), brier(average, y)
    return HabitEvaluation(
        habit,
        name,
        len(y),
        round(model, 4),
        round(base, 4),
        round(brier(recent, y), 4),
        round(1 - model / base, 3) if base > 0 else 0.0,
    )


HALF_LIFE = None  # gün; None = bütün geçmiş eşit ağırlıkta


def evaluate(
    matrix: DayMatrix, sleep: dict[dt.date, str], half_life: float | None = HALF_LIFE
) -> Evaluation:
    """Her ayı, sadece önceki aylarla eğitilmiş modelle tahmin eder."""
    features = Features(matrix, sleep)
    results, everything = [], []
    for j, habit in enumerate(matrix.habits):
        dates, x, y = features.examples(j)
        months = np.array([_month(d) for d in dates])
        p, average, recent, truth = [], [], [], []
        for month in np.unique(months):
            train, test = months < month, months == month
            if not trainable(y[train]):
                continue
            train_dates = [d for d, keep in zip(dates, train, strict=True) if keep]
            model = fit(x[train], y[train], train_dates, half_life)
            base = y[train].mean()
            p.extend(model.predict_proba(x[test])[:, 1])
            average.extend([base] * test.sum())
            last_7 = x[test, FEATURES.index("last_7_days")]
            recent.extend(np.where(np.isnan(last_7), base, last_7))
            truth.extend(y[test])
        if truth:
            arrays = [np.array(a) for a in (p, average, recent, truth)]
            results.append(_summary(habit, matrix.names[habit], *arrays))
            everything.append(arrays)
    if not everything:
        return Evaluation([], _summary("all", "Hepsi", *([np.zeros(1)] * 3), np.zeros(1)))
    merged = [np.concatenate(parts) for parts in zip(*everything, strict=True)]
    results.sort(key=lambda r: r.skill, reverse=True)
    return Evaluation(results, _summary("all", "Hepsi", *merged))


# --- Bir sonraki gün için tahmin ve açıklama --------------------------------------

FACTOR_GROUPS = {  # özellik -> açıklamadaki grup
    "yesterday": "yesterday",
    "last_7_days": "last_7_days",
    "yesterday_overall": "yesterday_overall",
    "short_sleep": "sleep",
    "long_sleep": "sleep",
    **{day: "weekday" for day in WEEKDAYS},
}


@dataclass
class Factor:
    factor: str  # "yesterday", "last_7_days", "yesterday_overall", "sleep", "weekday"
    effect: float  # log-odds katkısı; + olasılığı artırır, - azaltır
    value: float | None  # dün 1/0, oranlar 0-1, haftanın günü 0=pazartesi; None: bilinmiyor


@dataclass
class Forecast:
    habit: str
    name: str
    date: dt.date
    probability: float
    average: float  # bu alışkanlığın genel yapılma oranı (karşılaştırma için)
    factors: list[Factor]  # en etkiliden başlayarak


def explain(model: Pipeline, x: np.ndarray) -> list[Factor]:
    """Her özellik grubunun tahmine katkısı (ortalama bir güne göre, log-odds).

    Lojistik regresyonda log-odds = sabit + toplam(katsayı x standartlaştırılmış değer).
    Standartlaştırılmış değer eğitim ortalamasından sapma olduğu için her terim, o
    özelliğin tahmini "ortalama bir günden" ne kadar uzaklaştırdığını gösterir.
    """
    imputer, scaler, regression = model.steps[0][1], model.steps[1][1], model.steps[2][1]
    z = scaler.transform(imputer.transform(x.reshape(1, -1)))[0]
    totals: dict[str, float] = {}
    for name, coefficient, value in zip(FEATURES, regression.coef_[0], z, strict=True):
        group = FACTOR_GROUPS[name]
        totals[group] = totals.get(group, 0.0) + float(coefficient * value)

    def raw(name: str) -> float | None:
        value = x[FEATURES.index(name)]
        return None if np.isnan(value) else round(float(value), 3)

    weekday = [x[FEATURES.index(day)] for day in WEEKDAYS]
    values = {
        "yesterday": raw("yesterday"),
        "last_7_days": raw("last_7_days"),
        "yesterday_overall": raw("yesterday_overall"),
        "sleep": None,  # grup (kısa/orta/uzun) sayı değil; açıklamada etkisi yeterli
        "weekday": float(np.argmax(weekday)),
    }
    factors = [Factor(g, round(effect, 3), values[g]) for g, effect in totals.items()]
    return sorted(factors, key=lambda f: abs(f.effect), reverse=True)


def forecast(
    matrix: DayMatrix, sleep: dict[dt.date, str], half_life: float | None = HALF_LIFE
) -> list[Forecast]:
    """Son takip edilen günden sonraki gün için, son ayda takip edilen alışkanlıklar."""
    if not matrix.dates:
        return []
    features = Features(matrix, sleep)
    last = matrix.dates[-1]
    target = last + dt.timedelta(days=1)
    last_month = np.array([_month(d) == _month(last) for d in matrix.dates])
    results = []
    for j, habit in enumerate(matrix.habits):
        if np.all(np.isnan(matrix.values[last_month, j])):
            continue  # artık takip edilmiyor
        dates, x, y = features.examples(j)
        if not trainable(y):
            continue
        model = fit(x, y, dates, half_life)
        vector = features.vector(target, j)
        results.append(
            Forecast(
                habit,
                matrix.names[habit],
                target,
                round(float(model.predict_proba(vector.reshape(1, -1))[0, 1]), 3),
                round(float(y.mean()), 3),
                explain(model, vector),
            )
        )
    return sorted(results, key=lambda f: f.probability, reverse=True)


# --- Analiz sayfası için: tahmin + o alışkanlıkta modelin güvenilirliği ------------

GOOD_SKILL = 0.10  # ortalamadan en az %10 iyi: "güvenilir"
WEAK_SKILL = 0.02  # %2-10: "zayıf"; altı: tahmin edilemiyor


def reliability(skill: float | None) -> str:
    if skill is None:
        return "unknown"  # değerlendirmeye yetecek geçmiş yok
    return "good" if skill >= GOOD_SKILL else "weak" if skill >= WEAK_SKILL else "none"


@dataclass
class HabitOutlook:
    habit: str
    name: str
    probability: float
    average: float
    factors: list[Factor]  # en etkili iki faktör
    skill: float | None  # değerlendirmedeki beceri
    reliability: str  # "good", "weak", "none", "unknown"


@dataclass
class Outlook:
    date: dt.date | None  # tahmin edilen gün
    skill: float  # bütün alışkanlıklarda modelin ortalamaya göre becerisi
    tested_days: int
    habits: list[HabitOutlook]


def outlook(matrix: DayMatrix, sleep: dict[dt.date, str]) -> Outlook:
    evaluation = evaluate(matrix, sleep)
    skills = {r.habit: r.skill for r in evaluation.habits}
    order = {"good": 0, "weak": 1, "unknown": 2, "none": 3}
    habits = [
        HabitOutlook(
            f.habit,
            f.name,
            f.probability,
            f.average,
            f.factors[:2],
            skills.get(f.habit),
            reliability(skills.get(f.habit)),
        )
        for f in forecast(matrix, sleep)
    ]
    habits.sort(key=lambda h: (order[h.reliability], -h.probability))
    return Outlook(
        forecast_date(matrix),
        evaluation.overall.skill,
        evaluation.overall.days,
        habits,
    )


def forecast_date(matrix: DayMatrix) -> dt.date | None:
    return matrix.dates[-1] + dt.timedelta(days=1) if matrix.dates else None


def main() -> None:
    """Değerlendirme ve yarın için tahmin (çıktı sadece terminalde).

    python -m habitlens.ml.predict [--demo] [--half-life 60]
    """
    import argparse

    from habitlens.config import get_settings
    from habitlens.db import create_db_engine
    from habitlens.demo import demo_settings
    from habitlens.ml.dataset import load_days

    parser = argparse.ArgumentParser(description="Tahmin modeli")
    parser.add_argument("--demo", action="store_true", help="demo veritabanında")
    parser.add_argument("--half-life", type=float, help="yakın günlere ağırlık (gün)")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(demo_settings(settings) if args.demo else settings)
    with engine.connect() as connection:
        matrix, sleep = load_days(connection), load_sleep(connection)

    result = evaluate(matrix, sleep, args.half_life)
    print(f"{'Alışkanlık':28} {'gün':>5} {'model':>7} {'ortalama':>9} {'son 7':>7} {'beceri':>7}")
    for r in [*result.habits, result.overall]:
        print(
            f"{r.name:28} {r.days:5} {r.brier_model:7.3f} {r.brier_average:9.3f} "
            f"{r.brier_recent:7.3f} {r.skill:+7.1%}"
        )
    print()
    for f in forecast(matrix, sleep, args.half_life):
        top = f.factors[0]
        print(
            f"{f.date} {f.name:28} %{f.probability * 100:3.0f} (genelde %{f.average * 100:3.0f})"
            f"  en etkili: {top.factor} {top.effect:+.2f}"
        )


if __name__ == "__main__":
    main()
