"""Elle aktarılmış ay kağıtlarını (CSV) veritabanına yükler.

Kullanım:
    python -m habitlens.import_sheet template 2026-02     # boş şablon oluşturur
    python -m habitlens.import_sheet load data/private/sheets/2026-02.csv

Yükleme idempotenttir: aynı dosya tekrar yüklenirse kayıtlar güncellenir, çoğalmaz.
"""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from habitlens.domain.sheet_csv import (
    MonthSheet,
    SheetFormatError,
    TotalMismatch,
    find_total_mismatches,
    make_template,
    month_from_filename,
    parse_sheet_csv,
)
from habitlens.label_resolver import resolve_label
from habitlens.models import Month
from habitlens.months import create_month
from habitlens.sheets import add_row, record_sleep, set_cell

SHEETS_DIR = Path("data/private/sheets")


@dataclass
class ImportReport:
    month_created: bool = False
    rows: int = 0
    cells: int = 0
    sleep: int = 0
    unresolved: list[tuple[int, str]] = field(default_factory=list)  # (satır, etiket)
    mismatches: list[TotalMismatch] = field(default_factory=list)


def import_sheet(session: Session, sheet: MonthSheet) -> ImportReport:
    report = ImportReport(mismatches=find_total_mismatches(sheet))

    month = session.scalar(
        select(Month).where(Month.year == sheet.year, Month.month == sheet.month)
    )
    if month is None:
        month = create_month(session, sheet.year, sheet.month)
        report.month_created = True
    month.note = sheet.note

    days = {day.date.day: day for day in month.days}
    for number, data in sheet.days.items():
        days[number].tracking = data.tracking
        days[number].written_total = data.written_total

    existing_rows = {row.row_number: row for row in month.rows}
    for row_data in sheet.rows:
        row = existing_rows.get(row_data.row_number)
        if row is None:
            row = add_row(session, month, row_data.row_number, row_data.label)
        elif row.raw_label != row_data.label or row.definition is None:
            row.raw_label = row_data.label
            row.definition = resolve_label(session, row_data.label).definition
        if row.definition is None:
            report.unresolved.append((row.row_number, row.raw_label))
        report.rows += 1

        for day_number, mark in row_data.marks.items():
            set_cell(session, row, days[day_number], mark)
            report.cells += 1

    for day_number, reading in sheet.sleep.items():
        record_sleep(session, days[day_number], reading)
        report.sleep += 1

    session.flush()
    return report


def _template(month_text: str) -> None:
    year, month = month_from_filename(Path(month_text))
    path = SHEETS_DIR / f"{year}-{month:02d}.csv"
    if path.exists():
        raise SystemExit(f"Dosya zaten var, üzerine yazılmadı: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(make_template(year, month), encoding="utf-8")
    print(f"Şablon oluşturuldu: {path}")


def _load(path: Path) -> None:
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine

    try:
        year, month = month_from_filename(path)
        sheet = parse_sheet_csv(path.read_text(encoding="utf-8-sig"), year, month)
    except FileNotFoundError:
        raise SystemExit(f"Dosya bulunamadı: {path}") from None
    except SheetFormatError as error:
        raise SystemExit(f"{path.name}: {error}") from None

    with Session(create_db_engine(get_settings())) as session, session.begin():
        report = import_sheet(session, sheet)

    status = "yeni ay" if report.month_created else "güncellendi"
    print(
        f"{year}-{month:02d} ({status}): {report.rows} satır, {report.cells} hücre, "
        f"{report.sleep} uyku kaydı."
    )
    for row_number, label in report.unresolved:
        print(f"  ! {row_number}. satır tanınmadı: {label!r} (habits.yaml'a yazım ekle)")
    for m in report.mismatches:
        extra = f" + {m.uncertain} emin değil" if m.uncertain else ""
        print(f"  ! {m.day}. gün: kağıtta toplam {m.written}, sayılan {m.done} X{extra}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ay kağıtlarını CSV'den yükler.")
    commands = parser.add_subparsers(dest="command", required=True)
    template = commands.add_parser("template", help="Boş şablon oluşturur")
    template.add_argument("month", help="Ay, YYYY-MM biçiminde (ör. 2026-02)")
    load = commands.add_parser("load", help="Bir CSV dosyasını yükler")
    load.add_argument("path", type=Path)
    args = parser.parse_args()

    if args.command == "template":
        _template(args.month)
    else:
        _load(args.path)


if __name__ == "__main__":
    main()
