"""Fotoğraftan, elle aktarımla aynı biçimde bir CSV taslağı üretir ve kontrol eder.

Okuyucu X'leri ve uyku noktalarını okur; satır etiketlerini (el yazısı) okuyamaz,
onları elle aktarılmış en yakın önceki aydan önerir. Önerilen etiketlerin başında
"?" vardır (ör. "?Workout"): CSV okuyucu bu işaretler kaldırılmadan dosyayı kabul
etmez, böylece kontrol edilmemiş bir etiket yüklenemez.

Aynı işlemler hem komut satırından hem API'den (inceleme arayüzü) kullanılır:

    python -m habitlens.vision.draft make 2026-08
    python -m habitlens.vision.draft check 2026-08
"""

import argparse
import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from habitlens.domain.layout import month_layout
from habitlens.domain.sheet_csv import (
    MARK_SYMBOLS,
    SheetFormatError,
    find_total_mismatches,
    month_from_filename,
    parse_sheet_csv,
)
from habitlens.domain.sleep import SleepReading
from habitlens.vision.grid import PROTOCOL_ROWS, dashboard_grid, sleep_grid
from habitlens.vision.marks import CellReading, draw_marks, read_marks
from habitlens.vision.rectify import load_image, rectify, save_image
from habitlens.vision.sleep_chart import SleepDot, draw_dots, read_sleep

SYMBOLS = {mark: symbol for symbol, mark in MARK_SYMBOLS.items()}  # done -> "x", ...
UNVERIFIED = "?"  # önerilen etiketin başına; tek başına: X'i olan ama etiketi bilinmeyen satır


@dataclass(frozen=True)
class DataPaths:
    """Kişisel verilerin klasörleri (hepsi .gitignore'da)."""

    root: Path = Path("data")

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def sheets(self) -> Path:
        return self.root / "private" / "sheets"

    @property
    def drafts(self) -> Path:
        return self.root / "private" / "drafts"

    def photo(self, year: int, month: int) -> Path:
        return self.raw / f"{year}-{month:02d}.jpg"

    def sheet(self, year: int, month: int) -> Path:
        return self.sheets / f"{year}-{month:02d}.csv"

    def draft(self, year: int, month: int) -> Path:
        return self.drafts / f"{year}-{month:02d}.csv"

    def overlay(self, year: int, month: int) -> Path:
        return self.drafts / f"{year}-{month:02d}.png"


class DraftError(Exception):
    """Taslak oluşturulamıyor (zaten var, ay zaten yüklenmiş, fotoğraf yok)."""


# --- Taslağın tablo hali (arayüzde düzenlenen biçim) ------------------------


@dataclass
class DraftRow:
    row: int
    label: str
    cells: list[str]  # gün başına "x", "" ya da "?"


@dataclass
class DraftTable:
    year: int
    month: int
    rows: list[DraftRow]
    totals: list[str]
    sleep: list[str]
    note: str = ""


def table_to_csv(table: DraftTable) -> str:
    n_days = month_layout(table.year, table.month).n_days
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["row", "label", *range(1, n_days + 1)])
    for row in table.rows:
        writer.writerow([row.row, row.label, *row.cells])
    writer.writerow(["total", "", *table.totals])
    writer.writerow(["sleep", "", *table.sleep])
    writer.writerow(["note", table.note])
    return out.getvalue()


def table_from_csv(text: str, year: int, month: int) -> DraftTable:
    """CSV'yi anlamını kontrol etmeden tabloya çevirir (doğrulanmamış etiketlerle de)."""
    text = text.lstrip("\ufeff")  # Excel'in eklediği BOM karakteri
    first_line = text.splitlines()[0] if text else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    n_days = month_layout(year, month).n_days

    def cells(line: list[str]) -> list[str]:
        values = [v.strip() for v in line[2 : n_days + 2]]
        return values + [""] * (n_days - len(values))

    rows = {n: DraftRow(n, "", [""] * n_days) for n in range(1, PROTOCOL_ROWS + 1)}
    totals, sleep, note = [""] * n_days, [""] * n_days, ""
    for line in list(csv.reader(io.StringIO(text), delimiter=delimiter))[1:]:
        if not line:
            continue
        kind = line[0].strip().lower()
        label = line[1].strip() if len(line) > 1 else ""
        if kind.isdigit() and int(kind) in rows:
            rows[int(kind)] = DraftRow(int(kind), label, cells(line))
        elif kind == "total":
            totals = cells(line)
        elif kind == "sleep":
            sleep = cells(line)
        elif kind == "note":
            note = label
    return DraftTable(year, month, list(rows.values()), totals, sleep, note)


# --- Fotoğraftan taslak ------------------------------------------------------


def round_to_half(hours: float) -> float:
    """Elle aktarımda uyku yarım saat hassasiyetiyle yazılıyor (7, 7.5, 8 ...)."""
    return round(hours * 2) / 2


def format_sleep(reading: SleepReading) -> str:
    if reading.below_chart:
        return "<5"
    return f"{round_to_half(reading.hours):g}"  # 8.0 -> "8", 7.5 -> "7.5"


def previous_labels(sheets_dir: Path, year: int, month: int) -> tuple[str | None, dict[int, str]]:
    """Elle aktarılmış en yakın önceki ayın satır etiketleri: (ay, {satır: etiket})."""
    earlier = []
    for path in sheets_dir.glob("*.csv"):
        try:
            key = month_from_filename(path)
        except SheetFormatError:
            continue
        if key < (year, month):
            earlier.append((key, path))
    if not earlier:
        return None, {}
    (y, m), path = max(earlier)
    sheet = parse_sheet_csv(path.read_text(encoding="utf-8-sig"), y, m)
    return f"{y}-{m:02d}", {row.row_number: row.label for row in sheet.rows}


def build_draft(
    year: int,
    month: int,
    readings: list[CellReading],
    dots: list[SleepDot],
    labels: dict[int, str],
) -> str:
    """Okunan değerlerden CSV metni. Total Points ve not boş bırakılır (el yazısı)."""
    n_days = month_layout(year, month).n_days
    marks = {(r.row, r.day): SYMBOLS[r.mark] for r in readings}
    sleep = {dot.day: format_sleep(dot.reading) for dot in dots}

    rows = []
    for row in range(1, PROTOCOL_ROWS + 1):
        cells = [marks.get((row, day), "") for day in range(1, n_days + 1)]
        label = labels.get(row, "")
        if label or any(cells):  # etiketsiz ve X'siz satır kağıtta kullanılmamıştır
            label = UNVERIFIED + label
        rows.append(DraftRow(row, label, cells))
    sleep_cells = [sleep.get(day, "") for day in range(1, n_days + 1)]
    return table_to_csv(DraftTable(year, month, rows, [""] * n_days, sleep_cells))


@dataclass
class DraftResult:
    readings: list[CellReading]
    dots: list[SleepDot]
    labels: dict[int, str]
    labels_from: str | None


@dataclass
class _PhotoReading:
    readings: list[CellReading]
    dots: list[SleepDot]
    overlay: np.ndarray  # okuyucunun gördükleri: X'ler yeşil kutuda, noktalar kırmızı dairede


def _read_photo(paths: DataPaths, year: int, month: int) -> _PhotoReading:
    """Fotoğrafı okur. RectifyError / GridError: fotoğraf okunamadı."""
    tables = rectify(load_image(paths.photo(year, month)))
    d_grid, s_grid = dashboard_grid(tables.dashboard), sleep_grid(tables.sleep)
    n_days = month_layout(year, month).n_days
    readings = read_marks(tables.dashboard, d_grid, n_days)
    dots = read_sleep(tables.sleep, s_grid, n_days)
    overlay = np.vstack(
        [
            np.pad(draw_marks(tables.dashboard, d_grid, readings), ((0, 0), (0, 20), (0, 0))),
            draw_dots(tables.sleep, dots),
        ]
    )
    return _PhotoReading(readings, dots, overlay)


def create_draft(paths: DataPaths, year: int, month: int) -> DraftResult:
    """Fotoğrafı okuyup taslağı ve yanına okuyucunun gördüklerini gösteren görseli yazar.

    RectifyError / GridError: fotoğraf okunamadı. DraftError: taslak oluşturulmamalı.
    """
    if paths.draft(year, month).exists():
        raise DraftError("Taslak zaten var; yeniden üretmek için önce sil.")
    if paths.sheet(year, month).exists():
        raise DraftError("Bu ay zaten yüklenmiş; taslak gerekmiyor.")
    if not paths.photo(year, month).exists():
        raise DraftError(f"Fotoğraf yok: {paths.photo(year, month)}")

    photo = _read_photo(paths, year, month)
    labels_from, labels = previous_labels(paths.sheets, year, month)

    paths.drafts.mkdir(parents=True, exist_ok=True)
    text = build_draft(year, month, photo.readings, photo.dots, labels)
    paths.draft(year, month).write_text(text, encoding="utf-8")
    save_image(paths.overlay(year, month), photo.overlay)
    return DraftResult(photo.readings, photo.dots, labels, labels_from)


def reopen_draft(paths: DataPaths, year: int, month: int, text: str) -> bool:
    """Yüklenmiş bir ayı (CSV metniyle) yeniden incelemeye açar.

    Fotoğraf varsa okuyucunun görseli de yeniden üretilir; True döner.
    Fotoğraf yoksa ya da okunamıyorsa taslak yine açılır, görsel olmaz; False döner.
    """
    if paths.draft(year, month).exists():
        raise DraftError("Bu ayın zaten açık bir taslağı var.")
    paths.drafts.mkdir(parents=True, exist_ok=True)
    paths.draft(year, month).write_text(text, encoding="utf-8")
    if not paths.photo(year, month).exists():
        return False
    try:
        photo = _read_photo(paths, year, month)
    except ValueError:  # RectifyError, GridError
        return False
    save_image(paths.overlay(year, month), photo.overlay)
    return True


# --- Kontrol -----------------------------------------------------------------


@dataclass
class DraftCheck:
    errors: list[str] = field(default_factory=list)  # yüklemeyi engeller
    warnings: list[str] = field(default_factory=list)  # bilgi: kağıda bakılmalı

    @property
    def ready(self) -> bool:
        return not self.errors


def check_draft(text: str, year: int, month: int) -> DraftCheck:
    """Taslak yüklenebilir mi? Biçim hataları engeller; kağıtla uyuşmazlıklar uyarıdır.

    Uyuşmazlıklar engel değildir: kağıttaki toplamın kendisi yanlış olabilir
    (ör. Şubat 11) ve bu durumda kağıttaki sayı olduğu gibi kaydedilir.
    """
    try:
        sheet = parse_sheet_csv(text, year, month)
    except SheetFormatError as error:
        return DraftCheck(errors=[str(error)])

    result = DraftCheck()
    for row in sheet.rows:
        for day, mark in sorted(row.marks.items()):
            if mark == "uncertain":
                result.warnings.append(
                    f"{row.row_number}. satır ({row.label}), {day}. gün belirsiz"
                )
    for m in find_total_mismatches(sheet):
        result.warnings.append(f"{m.day}. gün: kağıtta toplam {m.written}, taslakta {m.done} X")
    without_total = [
        day for day, d in sheet.days.items() if d.tracking == "tracked" and d.written_total is None
    ]
    if without_total:
        result.warnings.append(f"Toplamı yazılmamış günler: {without_total}")
    return result


# --- Komut satırı -------------------------------------------------------------


def print_rows(labels: dict[int, str], readings: list[CellReading]) -> None:
    """Her satırın etiketi ve X sayısı: kağıtla satır satır karşılaştırmak için."""
    for row, label in labels.items():
        done = sum(r.row == row and r.mark == "done" for r in readings)
        if label or done:
            print(f"  {row:>2} {label or '(etiket yok)':<32} {done:>2} X")


def _make(paths: DataPaths, month_text: str) -> None:
    year, month = month_from_filename(Path(month_text))
    name = f"{year}-{month:02d}"
    try:
        result = create_draft(paths, year, month)
    except (DraftError, ValueError) as error:  # RectifyError ve GridError de ValueError
        print(f"{name}: {error}")
        return

    print(f"{name}: taslak -> {paths.draft(year, month)}")
    print_rows({r: result.labels.get(r, "") for r in range(1, PROTOCOL_ROWS + 1)}, result.readings)
    done = sum(r.mark == "done" for r in result.readings)
    uncertain = [(r.row, r.day) for r in result.readings if r.mark == "uncertain"]
    found = {d.day for d in result.dots}
    missing_sleep = [d for d in range(1, month_layout(year, month).n_days + 1) if d not in found]
    print(f"  {done} X, {len(uncertain)} belirsiz hücre {uncertain or ''}")
    print(f"  {len(result.dots)} uyku kaydı; noktası bulunamayan günler: {missing_sleep or 'yok'}")
    if result.labels_from:
        print(f"  Etiketler {result.labels_from} ayından önerildi; kağıtla karşılaştır")
    else:
        print("  Elle aktarılmış önceki ay yok; etiketleri sen yaz")


def _check(paths: DataPaths, month_text: str) -> None:
    year, month = month_from_filename(Path(month_text))
    path = paths.draft(year, month)
    if not path.exists():
        raise SystemExit(f"Taslak bulunamadı: {path}")
    text = path.read_text(encoding="utf-8-sig")
    result = check_draft(text, year, month)
    if result.ready:
        sheet = parse_sheet_csv(text, year, month)
        readings = [
            CellReading(row.row_number, day, 0.0, mark)
            for row in sheet.rows
            for day, mark in row.marks.items()
        ]
        print_rows({row.row_number: row.label for row in sheet.rows}, readings)
    for message in result.errors:
        print(f"  HATA: {message}")
    for message in result.warnings:
        print(f"  ! {message}")
    if result.ready:
        print(f"{path.name}: yüklenebilir ({len(result.warnings)} uyarı)")
    else:
        print(f"{path.name}: yüklenemez, önce hataları düzelt")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fotoğraftan CSV taslağı üretir.")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("make", help="data/raw/YYYY-MM.jpg'den taslak üretir")
    make.add_argument("months", nargs="+", help="Ay(lar), YYYY-MM biçiminde")
    check = commands.add_parser("check", help="Düzeltilmiş taslağı kontrol eder")
    check.add_argument("month", help="Ay, YYYY-MM biçiminde")
    args = parser.parse_args()

    paths = DataPaths()
    if args.command == "make":
        for month_text in args.months:
            _make(paths, month_text)
    else:
        _check(paths, args.month)


if __name__ == "__main__":
    main()
