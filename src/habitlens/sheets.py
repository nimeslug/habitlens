"""Bir ayın kağıdındaki satırlar ve hücreler."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from habitlens.domain.sleep import SleepReading
from habitlens.label_resolver import resolve_label
from habitlens.models import Cell, Day, Month, SheetRow, SleepRecord

MARKS = ("done", "not_done", "uncertain")


def add_row(session: Session, month: Month, row_number: int, raw_label: str) -> SheetRow:
    """Kağıda bir satır ekler; etiket tanınıyorsa tanımına bağlar, tanınmıyorsa boş bırakır."""
    resolution = resolve_label(session, raw_label)
    row = SheetRow(
        month=month,
        row_number=row_number,
        raw_label=raw_label,
        definition=resolution.definition,
    )
    session.add(row)
    session.flush()
    return row


def set_cell(session: Session, row: SheetRow, day: Day, mark: str) -> Cell:
    """Bir hücrenin işaretini yazar. Hücre zaten varsa günceller (çift kayıt olmaz)."""
    if day.month_id != row.month_id:
        raise ValueError(f"{day.date} günü bu satırın ayına ait değil")
    if mark not in MARKS:
        raise ValueError(f"Geçersiz işaret: {mark!r}. Seçenekler: {', '.join(MARKS)}")

    cell = session.scalar(select(Cell).where(Cell.row_id == row.id, Cell.day_id == day.id))
    if cell is None:
        cell = Cell(row=row, day=day, mark=mark)
        session.add(cell)
    else:
        cell.mark = mark
    session.flush()
    return cell


def record_sleep(session: Session, day: Day, reading: SleepReading) -> SleepRecord:
    """Bir günün uykusunu yazar. Kayıt zaten varsa günceller (çift kayıt olmaz)."""
    record = day.sleep or SleepRecord(day=day)
    record.hours = reading.hours
    record.below_chart = reading.below_chart
    session.add(record)
    session.flush()
    return record
