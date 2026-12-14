"""Elle aktarılmış bir ay kağıdını CSV dosyasından okur (veritabanına dokunmaz).

Dosya adı ayı belirler: 2026-02.csv. Biçim kağıdın kendisine benzer:

    row,label,1,2,3,...,28
    1,Workout,x,,x,...
    2,Coffee,x,?,x,...
    total,,6,3,?,...
    sleep,,7.5,<5,,...
    note,Discipline. Never give up.

* Hücre: x = yapıldı, boş = yapılmadı, ? = emin değilim
* Etiket "?" ile başlıyorsa doğrulanmamış bir öneridir (ör. fotoğraftan üretilen taslak);
  dosya ancak bu işaretler kaldırılınca okunur.
* total: kağıttaki Total Points. "?" yazılan gün takip edilmemiş sayılır (ör. seyahat).
* sleep: saat (7.5 ya da 7,5) veya grafiğin altı için <5. Boş = kayıt yok.
* Hiçbir bilgi olmayan gün (X yok, toplam yok, uyku yok) "henüz gelmedi" (pending) sayılır.
  Takip edilip hiçbir şey yapılmamış bir gün için toplam satırına 0 yaz.

Türkçe Excel'in kaydettiği ";" ayraçlı ve BOM'lu dosyalar da okunur.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from habitlens.domain.layout import month_layout
from habitlens.domain.sleep import SleepReading, parse_sleep

MARK_SYMBOLS = {"x": "done", "": "not_done", "?": "uncertain"}
_FILENAME = re.compile(r"^(\d{4})-(\d{2})$")


class SheetFormatError(ValueError):
    """CSV dosyası beklenen biçimde değil."""


@dataclass
class RowData:
    row_number: int
    label: str
    marks: dict[int, str] = field(default_factory=dict)  # gün -> done / not_done / uncertain


@dataclass
class DayData:
    tracking: str  # tracked / untracked / pending
    written_total: int | None = None


@dataclass
class MonthSheet:
    year: int
    month: int
    rows: list[RowData]
    days: dict[int, DayData]
    sleep: dict[int, SleepReading]
    note: str | None = None


def month_from_filename(path: Path) -> tuple[int, int]:
    match = _FILENAME.match(path.stem)
    if not match:
        raise SheetFormatError(f"Dosya adı YYYY-MM.csv biçiminde olmalı: {path.name}")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise SheetFormatError(f"Geçersiz ay: {path.name}")
    return year, month


def parse_sheet_csv(text: str, year: int, month: int) -> MonthSheet:
    text = text.lstrip("\ufeff")  # Excel'in eklediği BOM karakteri
    first_line = text.splitlines()[0] if text else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    lines = list(csv.reader(io.StringIO(text), delimiter=delimiter))

    n_days = month_layout(year, month).n_days
    expected_header = ["row", "label", *(str(d) for d in range(1, n_days + 1))]
    header = [cell.strip().lower() for cell in lines[0]] if lines else []
    if header != expected_header:
        raise SheetFormatError(
            f"Başlık satırı 'row,label,1,...,{n_days}' olmalı ({year}-{month:02d} ayı {n_days} gün)"
        )

    raw_rows: list[tuple[int, str, list[str]]] = []
    totals = [""] * n_days
    sleep_cells = [""] * n_days
    note = None

    for line_no, line in enumerate(lines[1:], start=2):
        if not any(cell.strip() for cell in line):
            continue  # boş satır
        line = line + [""] * (n_days + 2 - len(line))  # eksik hücreleri boş say
        kind, label, values = line[0].strip().lower(), line[1].strip(), line[2 : n_days + 2]
        values = [v.strip() for v in values]
        if kind == "total":
            totals = values
        elif kind == "sleep":
            sleep_cells = values
        elif kind == "note":
            note = label or None
        elif kind.isdigit() and 1 <= int(kind) <= 12:
            if label:  # etiketi boş satır kağıtta kullanılmamış demektir
                raw_rows.append((int(kind), label, values))
        else:
            raise SheetFormatError(f"{line_no}. satır anlaşılamadı: ilk hücre {line[0]!r}")

        unverified = [str(row_number) for row_number, label, _ in raw_rows if label.startswith("?")]
    if unverified:
        raise SheetFormatError(
            f"Doğrulanmamış etiket, satır {', '.join(unverified)}: "
            "kağıtla karşılaştır, sonra baştaki '?' işaretini kaldır"
        )

    # Uyku
    sleep: dict[int, SleepReading] = {}
    for day, value in enumerate(sleep_cells, start=1):
        if value:
            try:
                sleep[day] = parse_sleep(value)
            except ValueError as error:
                raise SheetFormatError(f"Uyku, {day}. gün: {error}") from None

    # Günlerin durumu
    days: dict[int, DayData] = {}
    for day in range(1, n_days + 1):
        total = totals[day - 1]
        has_marks = any(values[day - 1] for _, _, values in raw_rows)
        if total == "?":
            if has_marks:
                raise SheetFormatError(f"{day}. gün takip edilmemiş ('?') ama işaret var")
            days[day] = DayData("untracked")
        elif total:
            if not total.isdigit():
                raise SheetFormatError(f"Toplam, {day}. gün: sayı ya da '?' olmalı: {total!r}")
            days[day] = DayData("tracked", int(total))
        elif has_marks or day in sleep:
            days[day] = DayData("tracked")
        else:
            days[day] = DayData("pending")

    # Hücreler: sadece takip edilen günler
    rows = []
    for row_number, label, values in raw_rows:
        row = RowData(row_number, label)
        for day in range(1, n_days + 1):
            if days[day].tracking != "tracked":
                continue
            symbol = values[day - 1].lower()
            if symbol not in MARK_SYMBOLS:
                raise SheetFormatError(
                    f"{row_number}. satır ({label}), {day}. gün: {values[day - 1]!r} "
                    "anlaşılamadı. x, ? ya da boş olmalı"
                )
            row.marks[day] = MARK_SYMBOLS[symbol]
        rows.append(row)

    return MonthSheet(year, month, rows, days, sleep, note)


@dataclass
class TotalMismatch:
    day: int
    written: int
    done: int
    uncertain: int


def find_total_mismatches(sheet: MonthSheet) -> list[TotalMismatch]:
    """Kağıttaki Total Points ile X sayısı uyuşmayan günler.

    Emin olunmayan (?) hücreler yüzünden X sayısı bir aralıktır: en az "done" kadar,
    en çok "done + uncertain" kadar. Yazılı toplam bu aralığın dışındaysa uyuşmazlık vardır.
    """
    mismatches = []
    for day, data in sorted(sheet.days.items()):
        if data.tracking != "tracked" or data.written_total is None:
            continue
        marks = [row.marks.get(day) for row in sheet.rows]
        done, uncertain = marks.count("done"), marks.count("uncertain")
        if not done <= data.written_total <= done + uncertain:
            mismatches.append(TotalMismatch(day, data.written_total, done, uncertain))
    return mismatches


def make_template(year: int, month: int) -> str:
    """Bir ay için boş CSV şablonu: 12 satır, total, sleep ve note."""
    n_days = month_layout(year, month).n_days
    empty_days = [""] * n_days
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["row", "label", *range(1, n_days + 1)])
    for row_number in range(1, 13):
        writer.writerow([row_number, "", *empty_days])
    writer.writerow(["total", "", *empty_days])
    writer.writerow(["sleep", "", *empty_days])
    writer.writerow(["note", ""])
    return out.getvalue()
