"""HabitLens web API'si.

Veritabanındaki ayları ve analizleri JSON olarak sunar. İleride inceleme arayüzü
(Adım 18) ve yapay zeka ajanı bu API üzerinden çalışacak.

Çalıştırmak için:
    uvicorn habitlens.api:app --reload
Belgeler (otomatik): http://127.0.0.1:8000/docs
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text

from habitlens.api_agent import router as agent_router
from habitlens.api_analysis import router as analysis_router
from habitlens.api_drafts import router as drafts_router
from habitlens.api_errors import router as errors_router
from habitlens.deps import SessionDep
from habitlens.models import Day, Month

app = FastAPI(title="HabitLens", version="0.1.0")
app.include_router(drafts_router)
app.include_router(agent_router)
app.include_router(analysis_router)
app.include_router(errors_router)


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
    definition: str  # tanımın kodu (slug), ör. "water_gt_2l"
    name: str  # okunaklı adı, ör. "Over 2 L water"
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
            "SELECT c.definition, d.name, c.done, c.uncertain, c.tracked_days, "
            "c.rate_min, c.rate_max "
            "FROM monthly_completion c "
            "JOIN protocol_definitions d ON d.slug = c.definition "
            "WHERE c.year = :year AND c.month = :month "
            "ORDER BY d.name"
        ),
        {"year": year, "month": month},
    ).mappings()
    return [Completion(**row) for row in rows]
