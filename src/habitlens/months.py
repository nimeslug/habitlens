"""Ay kayıtları."""

from sqlalchemy.orm import Session

from habitlens.domain.layout import month_layout
from habitlens.models import Day, Month


def create_month(session: Session, year: int, month: int) -> Month:
    """Yeni bir ay ve ayın tüm günlerini ('pending' durumunda) oluşturur."""
    layout = month_layout(year, month)
    new_month = Month(year=year, month=month)
    new_month.days = [Day(date=date) for date in layout.dates()]
    session.add(new_month)
    session.flush()
    return new_month
