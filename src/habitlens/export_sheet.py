"""Veritabanındaki bir ayı, elle aktarımla aynı biçimde CSV'ye geri yazar.

İçe aktarmanın (import_sheet) tersi. İki işe yarar:
* Kaybolan ya da bozulan bir CSV'yi veritabanından yeniden üretmek (yedek).
* Yüklenmiş bir ayı inceleme ekranında yeniden açmak.

    python -m habitlens.export_sheet 2026-07
"""

import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from habitlens.config import get_settings
from habitlens.db import create_db_engine
from habitlens.domain.sheet_csv import MARK_SYMBOLS, SheetFormatError, month_from_filename
from habitlens.models import Month
from habitlens.vision.draft import DataPaths, DraftRow, DraftTable, table_to_csv

SYMBOLS = {mark: symbol for symbol, mark in MARK_SYMBOLS.items()}  # done -> "x", ...


class MonthNotFound(LookupError):
    """Bu ay veritabanında yok."""


def export_sheet(session: Session, year: int, month: int) -> str:
    db_month = session.scalar(select(Month).where(Month.year == year, Month.month == month))
    if db_month is None:
        raise MonthNotFound(f"{year}-{month:02d} veritabanında yok")
    days = sorted(db_month.days, key=lambda d: d.date)
    index = {day.id: i for i, day in enumerate(days)}

    rows = []
    for row in sorted(db_month.rows, key=lambda r: r.row_number):
        cells = [""] * len(days)
        for cell in row.cells:
            cells[index[cell.day_id]] = SYMBOLS[cell.mark]
        rows.append(DraftRow(row.row_number, row.raw_label, cells))

    def total(day) -> str:
        if day.tracking == "untracked":
            return "?"  # takip edilmeyen gün (ör. seyahat) böyle yazılıyor
        return "" if day.written_total is None else str(day.written_total)

    def sleep(day) -> str:
        if day.sleep is None:
            return ""
        return "<5" if day.sleep.below_chart else f"{day.sleep.hours:g}"

    table = DraftTable(
        year=year,
        month=month,
        rows=rows,
        totals=[total(d) for d in days],
        sleep=[sleep(d) for d in days],
        note=db_month.note or "",
    )
    return table_to_csv(table)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Kullanım: python -m habitlens.export_sheet YYYY-MM")
    try:
        year, month = month_from_filename(Path(sys.argv[1]))
    except SheetFormatError as error:
        raise SystemExit(str(error)) from None

    paths = DataPaths(get_settings().data_dir)
    target = paths.sheet(year, month)
    if target.exists():
        raise SystemExit(f"{target} zaten var; üzerine yazılmadı.")
    with Session(create_db_engine(get_settings())) as session:
        try:
            text = export_sheet(session, year, month)
        except MonthNotFound as error:
            raise SystemExit(str(error)) from None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"Yazıldı: {target}")


if __name__ == "__main__":
    main()
