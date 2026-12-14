"""HabitLens web API'si.

Veritabanındaki ayları ve analizleri JSON olarak sunar. İleride inceleme arayüzü
(Adım 18) ve yapay zeka ajanı bu API üzerinden çalışacak.

Çalıştırmak için:
    uvicorn habitlens.api:app --reload
Belgeler (otomatik): http://127.0.0.1:8000/docs
"""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from habitlens.config import get_settings
from habitlens.db import create_db_engine
from habitlens.models import Day, Month

app = FastAPI(title="HabitLens", version="0.1.0")


@lru_cache
def get_engine() -> Engine:
    """Uygulama boyunca tek bir bağlantı havuzu."""
    return create_db_engine(get_settings())


def get_session() -> Iterator[Session]:
    """Her istek için bir oturum; istek bitince kapanır. Testlerde değiştirilir."""
    with Session(get_engine()) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


class Health(BaseModel):
    status: str
    database: str


class MonthSummary(BaseModel):
    year: int
    month: int
    tracked_days: int
    untracked_days: int
    pending_days: int


class Completion(BaseModel):
    definition: str
    done: int
    uncertain: int
    tracked_days: int
    rate_min: float
    rate_max: float


@app.get("/health")
def health(session: SessionDep) -> Health:
    """Uygulama ve veritabanı ayakta mı?"""
    session.execute(text("SELECT 1"))
    return Health(status="ok", database="ok")


@app.get("/months")
def list_months(session: SessionDep) -> list[MonthSummary]:
    """Yüklenmiş aylar ve günlerinin takip durumu."""

    def days(tracking: str):
        return func.count(Day.id).filter(Day.tracking == tracking)

    rows = session.execute(
        select(Month.year, Month.month, days("tracked"), days("untracked"), days("pending"))
        .join(Day, Day.month_id == Month.id)
        .group_by(Month.id)
        .order_by(Month.year, Month.month)
    ).all()
    return [
        MonthSummary(
            year=year,
            month=month,
            tracked_days=tracked,
            untracked_days=untracked,
            pending_days=pending,
        )
        for year, month, tracked, untracked, pending in rows
    ]


@app.get("/months/{year}/{month}/completion")
def month_completion(year: int, month: int, session: SessionDep) -> list[Completion]:
    """Bir ayda her tanımın tamamlanma oranı (monthly_completion view'ı)."""
    exists = session.scalar(select(Month.id).where(Month.year == year, Month.month == month))
    if exists is None:
        raise HTTPException(status_code=404, detail=f"{year}-{month:02d} yüklenmemiş")
    rows = session.execute(
        text(
            "SELECT definition, done, uncertain, tracked_days, rate_min, rate_max "
            "FROM monthly_completion WHERE year = :year AND month = :month "
            "ORDER BY definition"
        ),
        {"year": year, "month": month},
    ).mappings()
    return [Completion(**row) for row in rows]
