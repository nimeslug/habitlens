"""Takip formu şablonunun takvimi.

Şablonda her ay 31 gün sütunu vardır. Ay daha kısaysa fazla sütunlar "-" ile kapatılır.
"""

import calendar
import datetime as dt
from dataclasses import dataclass

TEMPLATE_COLUMNS = 31
WEEKDAY_ABBR = ("M", "T", "W", "Th", "F", "Sa", "Su")  # Pazartesi'den Pazar'a


@dataclass(frozen=True)
class MonthLayout:
    year: int
    month: int
    n_days: int

    def date(self, day: int) -> dt.date:
        return dt.date(self.year, self.month, day)

    def dates(self) -> list[dt.date]:
        """Ayın tüm günleri, 1'den son güne."""
        return [self.date(day) for day in range(1, self.n_days + 1)]

    def expected_header(self) -> list[str]:
        """31 sütunluk beklenen gün kısaltmaları; kullanılmayan sütunlar '-'."""
        header = []
        for column in range(1, TEMPLATE_COLUMNS + 1):
            if column <= self.n_days:
                header.append(WEEKDAY_ABBR[self.date(column).weekday()])
            else:
                header.append("-")
        return header


def month_layout(year: int, month: int) -> MonthLayout:
    _, n_days = calendar.monthrange(year, month)
    return MonthLayout(year, month, n_days)
