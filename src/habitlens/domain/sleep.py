"""Uyku grafiğinin kuralları.

Kağıttaki grafik 10 saat (en üst çizgi) ile 5 saat (en alt çizgi) arasını gösterir.
En alt çizginin altına konan nokta "5 saatten az" demektir; kesin değer bilinmez.
İstatistikte bu tür veriye sansürlü (censored) veri denir.

Ayın d. gününe konan nokta, (d-1) -> d gecesinin uykusudur.
"""

import datetime as dt
from dataclasses import dataclass

CHART_MIN_HOURS = 5.0
CHART_MAX_HOURS = 10.0


@dataclass(frozen=True)
class SleepReading:
    hours: float | None  # kesin değer; grafiğin altındaysa None
    below_chart: bool = False  # True: 5 saatten az, kesin değer bilinmiyor

    def __post_init__(self) -> None:
        if self.below_chart:
            if self.hours is not None:
                raise ValueError("Grafiğin altındaki bir uykunun kesin saati olamaz")
        elif self.hours is None or not CHART_MIN_HOURS <= self.hours <= CHART_MAX_HOURS:
            raise ValueError(
                f"Uyku {CHART_MIN_HOURS:g}-{CHART_MAX_HOURS:g} saat arasında olmalı "
                f"(daha azı için '<5' yaz): {self.hours}"
            )


def parse_sleep(text: str) -> SleepReading:
    """Elle girilen uyku değerini okur: '7.5' ya da '7,5' -> 7.5 saat; '<5' -> 5 saatten az."""
    value = text.replace(" ", "").replace(",", ".")
    if value == "<5":
        return SleepReading(hours=None, below_chart=True)
    try:
        hours = float(value)
    except ValueError:
        raise ValueError(f"Uyku değeri okunamadı: {text!r}") from None
    return SleepReading(hours=hours)


def night_of(wake_date: dt.date) -> tuple[dt.date, dt.date]:
    """Bir uyku kaydının ait olduğu gece: (yatılan gün, uyanılan gün)."""
    return wake_date - dt.timedelta(days=1), wake_date
