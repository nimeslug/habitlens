"""Analizler için gün x alışkanlık matrisi.

Her satır takip edilen bir gün, her sütun bir alışkanlık:
    1   = yapıldı
    0   = yapılmadı
    NaN = bilinmiyor: o gün o alışkanlık takip edilmiyordu ya da işaret belirsizdi

Bilinmeyeni 0 saymak ("yapılmadı") analizleri sessizce bozar; örneğin Nisan'da hiç
takip edilmeyen bir alışkanlık Nisan'da "hep yapılmamış" görünürdü.
"""

import datetime as dt
from dataclasses import dataclass

import numpy as np
from sqlalchemy import Connection, text


@dataclass
class DayMatrix:
    dates: list[dt.date]
    habits: list[str]  # tanım kodları (slug)
    names: dict[str, str]  # slug -> okunaklı ad
    values: np.ndarray  # (gün sayısı, alışkanlık sayısı); 1, 0 ya da NaN

    def column(self, habit: str) -> np.ndarray:
        return self.values[:, self.habits.index(habit)]


def load_days(connection: Connection) -> DayMatrix:
    rows = connection.execute(
        text(
            """
            SELECT dm.date, dm.definition, d.name, dm.mark
            FROM daily_marks dm
            JOIN protocol_definitions d ON d.slug = dm.definition
            ORDER BY dm.date, d.name
            """
        )
    ).all()
    dates = sorted({row.date for row in rows})
    names = {row.definition: row.name for row in rows}
    habits = sorted(names, key=lambda slug: names[slug])
    values = np.full((len(dates), len(habits)), np.nan)
    day_index = {date: i for i, date in enumerate(dates)}
    habit_index = {slug: j for j, slug in enumerate(habits)}
    for row in rows:
        # Takip edilen satırda boş hücre "yapılmadı" olarak kaydedilir; belirsiz: NaN.
        mark = {"done": 1.0, "not_done": 0.0, None: 0.0}.get(row.mark, np.nan)
        values[day_index[row.date], habit_index[row.definition]] = mark
    return DayMatrix(dates, habits, names, values)
