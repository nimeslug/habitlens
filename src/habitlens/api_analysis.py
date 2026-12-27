"""Analiz API'si: web'deki Analiz sayfasının grafikleri için veriler.

Hesapların çoğu zaten SQL view'larında ve ajanın araçlarında var; burada onları
grafiklerin istediği biçimde sunuyoruz. Bağlantı salt-okunurdur.
"""

import datetime as dt
from dataclasses import dataclass

from fastapi import APIRouter
from sqlalchemy import text

from habitlens.agent.tools import call_tool
from habitlens.api_agent import ConnectionDep
from habitlens.ml.associations import Rule, association_rules
from habitlens.ml.dataset import load_days
from habitlens.ml.insights import Insight, insights
from habitlens.ml.predict import Outlook, load_sleep, outlook

router = APIRouter(prefix="/analysis", tags=["analysis"])


@dataclass
class DayView:
    date: dt.date
    tracking: str  # "tracked", "untracked" (ör. seyahat) ya da "pending"
    done: int  # o gün yapılan alışkanlık sayısı
    uncertain: int
    habits: int  # o gün takip edilen alışkanlık (satır) sayısı


@dataclass
class TrendPoint:
    habit: str
    name: str
    year: int
    month: int
    done: int
    tracked_days: int
    rate_min: float
    rate_max: float


@dataclass
class Night:
    date: dt.date  # uyanılan gün
    hours: float | None  # 5 saatin altındaysa kesin değer yok
    below_chart: bool
    band: str  # short, medium, long


@router.get("/days")
def days(connection: ConnectionDep) -> list[DayView]:
    """Takvim ısı haritası: her gün kaç alışkanlık yapıldı."""
    rows = connection.execute(
        text(
            """
            SELECT d.date, d.tracking,
                   count(*) FILTER (WHERE dm.mark = 'done') AS done,
                   count(*) FILTER (WHERE dm.mark = 'uncertain') AS uncertain,
                   count(dm.row_number) AS habits
            FROM days d
            LEFT JOIN daily_marks dm ON dm.date = d.date
            GROUP BY d.date, d.tracking
            ORDER BY d.date
            """
        )
    )
    return [DayView(*row) for row in rows]


@router.get("/trends")
def trends(connection: ConnectionDep) -> list[TrendPoint]:
    """Her alışkanlığın aydan aya oranı."""
    rows = connection.execute(
        text(
            """
            SELECT c.definition, d.name, c.year, c.month, c.done, c.tracked_days,
                   c.rate_min, c.rate_max
            FROM monthly_completion c
            JOIN protocol_definitions d ON d.slug = c.definition
            ORDER BY d.name, c.year, c.month
            """
        )
    )
    return [TrendPoint(*row) for row in rows]


@router.get("/sleep")
def sleep(connection: ConnectionDep) -> list[Night]:
    """Uyku zaman çizelgesi."""
    rows = connection.execute(
        text(
            "SELECT wake_date, hours, below_chart, sleep_band FROM sleep_nights ORDER BY wake_date"
        )
    )
    return [Night(date, None if below else hours, below, band) for date, hours, below, band in rows]


@router.get("/streaks")
def streaks(connection: ConnectionDep) -> list[dict]:
    """Her alışkanlığın en uzun serisi (ajanın longest_streaks aracıyla aynı)."""
    return call_tool(connection, "longest_streaks", {})


@router.get("/sleep-effects")
def sleep_effects(connection: ConnectionDep) -> list[dict]:
    """Kısa geceden sonra hangi alışkanlıklar azalıyor (habits_after_short_sleep aracı)."""
    return call_tool(connection, "habits_after_short_sleep", {})


@router.get("/associations")
def associations(connection: ConnectionDep, limit: int = 20) -> list[Rule]:
    """Aynı gün birlikte (ya da birbirinin yerine) yapılan alışkanlıklar.

    A->B ile B->A aynı lift'e sahip; her çiftin sadece güçlü yönü gösterilir.
    """
    seen, unique = set(), []
    for rule in association_rules(load_days(connection)):
        pair = frozenset((rule.habit, rule.then))
        if pair not in seen:
            seen.add(pair)
            unique.append(rule)
    return unique[:limit]


@router.get("/forecast")
def next_day(connection: ConnectionDep) -> Outlook:
    """Son takip edilen günden sonraki gün için olasılıklar ve modelin güvenilirliği."""
    return outlook(load_days(connection), load_sleep(connection))


@router.get("/insights")
def highlights(connection: ConnectionDep) -> list[Insight]:
    """Şansla açıklanamayacak kadar güçlü ve önemsenecek kadar büyük örüntüler."""
    return insights(load_days(connection), load_sleep(connection))
