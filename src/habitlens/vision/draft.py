"""Fotoğraftan, elle aktarımla aynı biçimde bir CSV taslağı üretir.

Okuyucu X'leri ve uyku noktalarını okur; satır etiketlerini (el yazısı) okuyamaz,
onları elle aktarılmış en yakın önceki aydan önerir. Önerilen etiketlerin başında
"?" vardır (ör. "?Workout"): CSV okuyucu bu işaretler kaldırılmadan dosyayı kabul
etmez, böylece kontrol edilmemiş bir etiket yüklenemez. Taslak bir insan tarafından
kontrol edilip düzeltildikten sonra data/private/sheets/ klasörüne taşınır ve
mevcut içe aktarma komutuyla yüklenir:

    python -m habitlens.vision.draft make 2026-08
    (taslağı ve yanındaki görseli kontrol et, kağıttaki Total Points'i yaz)
    python -m habitlens.vision.draft check 2026-08
    Move-Item data/private/drafts/2026-08.csv data/private/sheets/
    python -m habitlens.import_sheet load data/private/sheets/2026-08.csv
"""

import argparse
import csv
import io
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
from habitlens.vision.grid import PROTOCOL_ROWS, GridError, dashboard_grid, sleep_grid
from habitlens.vision.marks import CellReading, draw_marks, read_marks
from habitlens.vision.rectify import RectifyError, load_image, rectify, save_image
from habitlens.vision.sleep_chart import SleepDot, draw_dots, read_sleep

SYMBOLS = {mark: symbol for symbol, mark in MARK_SYMBOLS.items()}  # done -> "x", ...
UNVERIFIED = "?"  # önerilen etiketin başına; tek başına: X'i olan ama etiketi bilinmeyen satır

RAW_DIR = Path("data/raw")
SHEETS_DIR = Path("data/private/sheets")
DRAFTS_DIR = Path("data/private/drafts")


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

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["row", "label", *range(1, n_days + 1)])
    for row in range(1, PROTOCOL_ROWS + 1):
        cells = [marks.get((row, day), "") for day in range(1, n_days + 1)]
        label = labels.get(row, "")
        if label or any(cells):  # etiketsiz ve X'siz satır kağıtta kullanılmamıştır
            label = UNVERIFIED + label
        writer.writerow([row, label, *cells])
    writer.writerow(["total", "", *([""] * n_days)])
    writer.writerow(["sleep", "", *(sleep.get(day, "") for day in range(1, n_days + 1))])
    writer.writerow(["note", ""])
    return out.getvalue()


def print_rows(labels: dict[int, str], readings: list[CellReading]) -> None:
    """Her satırın etiketi ve X sayısı: kağıtla satır satır karşılaştırmak için."""
    for row, label in labels.items():
        done = sum(r.row == row and r.mark == "done" for r in readings)
        if label or done:
            print(f"  {row:>2} {label or '(etiket yok)':<32} {done:>2} X")


def _make(month_text: str) -> None:
    year, month = month_from_filename(Path(month_text))
    name = f"{year}-{month:02d}"
    draft_path = DRAFTS_DIR / f"{name}.csv"
    if draft_path.exists():
        print(f"{name}: taslak zaten var, üzerine yazılmadı ({draft_path}). Silip tekrar dene.")
        return
    if (SHEETS_DIR / f"{name}.csv").exists():
        print(f"{name}: bu ay zaten elle aktarılmış ({SHEETS_DIR}), taslak gerekmiyor.")
        return
    try:
        tables = rectify(load_image(RAW_DIR / f"{name}.jpg"))
        d_grid, s_grid = dashboard_grid(tables.dashboard), sleep_grid(tables.sleep)
    except (RectifyError, GridError) as error:
        print(f"{name}: {error}")
        return

    n_days = month_layout(year, month).n_days
    readings = read_marks(tables.dashboard, d_grid, n_days)
    dots = read_sleep(tables.sleep, s_grid, n_days)
    source, labels = previous_labels(SHEETS_DIR, year, month)

    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    draft_path.write_text(build_draft(year, month, readings, dots, labels), encoding="utf-8")
    overlay = np.vstack(
        [
            np.pad(draw_marks(tables.dashboard, d_grid, readings), ((0, 0), (0, 20), (0, 0))),
            draw_dots(tables.sleep, dots),
        ]
    )
    save_image(DRAFTS_DIR / f"{name}.png", overlay)

    print(f"{name}: taslak -> {draft_path}")
    print_rows({row: labels.get(row, "") for row in range(1, PROTOCOL_ROWS + 1)}, readings)
    done = sum(r.mark == "done" for r in readings)
    uncertain = [(r.row, r.day) for r in readings if r.mark == "uncertain"]
    missing_sleep = [day for day in range(1, n_days + 1) if day not in {d.day for d in dots}]
    print(f"  {done} X, {len(uncertain)} belirsiz hücre {uncertain or ''}")
    print(f"  {len(dots)} uyku kaydı; noktası bulunamayan günler: {missing_sleep or 'yok'}")
    if source:
        print(f"  Etiketler {source} ayından önerildi; kağıtla karşılaştır")
    else:
        print("  Elle aktarılmış önceki ay yok; etiketleri sen yaz")


def _check(month_text: str) -> None:
    year, month = month_from_filename(Path(month_text))
    path = DRAFTS_DIR / f"{year}-{month:02d}.csv"
    try:
        sheet = parse_sheet_csv(path.read_text(encoding="utf-8-sig"), year, month)
    except FileNotFoundError:
        raise SystemExit(f"Taslak bulunamadı: {path}") from None
    except SheetFormatError as error:
        raise SystemExit(f"{path.name}: {error}") from None

    readings = [
        CellReading(row.row_number, day, 0.0, mark)
        for row in sheet.rows
        for day, mark in row.marks.items()
    ]
    print_rows({row.row_number: row.label for row in sheet.rows}, readings)
    problems = 0
    for row in sheet.rows:
        for day, mark in sorted(row.marks.items()):
            if mark == "uncertain":
                print(f"  ! {row.row_number}. satır ({row.label}), {day}. gün belirsiz (?)")
                problems += 1
    for m in find_total_mismatches(sheet):
        print(f"  ! {m.day}. gün: kağıtta toplam {m.written}, taslakta {m.done} X")
        problems += 1
    without_total = [
        day for day, d in sheet.days.items() if d.tracking == "tracked" and d.written_total is None
    ]
    if without_total:
        print(f"  Toplamı yazılmamış günler: {without_total}")
    print(f"{path.name}: {problems} sorun" + (" — yüklemeye hazır" if not problems else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="Fotoğraftan CSV taslağı üretir.")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("make", help="data/raw/YYYY-MM.jpg'den taslak üretir")
    make.add_argument("months", nargs="+", help="Ay(lar), YYYY-MM biçiminde")
    check = commands.add_parser("check", help="Düzeltilmiş taslağı kontrol eder")
    check.add_argument("month", help="Ay, YYYY-MM biçiminde")
    args = parser.parse_args()

    if args.command == "make":
        for month_text in args.months:
            _make(month_text)
    else:
        _check(args.month)


if __name__ == "__main__":
    main()
