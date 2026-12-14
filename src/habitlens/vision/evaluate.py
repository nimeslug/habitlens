"""Görüntü okuyucusunu elle aktarılmış aylara karşı ölçer.

Elle aktardığın aylar (data/private/sheets/*.csv) "doğru cevap" (ground truth).
Aynı ayın fotoğrafından okunan X'ler ve uyku noktaları bunlarla karşılaştırılır.

X'ler için:
* Karışıklık matrisi: gerçek sınıf x tahmin edilen sınıf sayıları.
* Kapsama (coverage): okuyucunun kendisinin karar verdiği hücre oranı
  ("uncertain" dediği hücreleri insana bırakıyor).
* Doğruluk: karar verdiği hücrelerde ne kadar haklı.
* "done" için kesinlik (precision) ve duyarlılık (recall).

Uyku için:
* İki tarafta da saat varsa: ortalama mutlak hata (MAE), sapma (bias) ve
  ±0.5 saat içinde kalan okuma oranı.
* "5 saatten az" kayıtlarında uyuşma, kaçırılan ve fazladan bulunan günler.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from habitlens.domain.sheet_csv import (
    MonthSheet,
    SheetFormatError,
    month_from_filename,
    parse_sheet_csv,
)
from habitlens.domain.sleep import SleepReading
from habitlens.vision.grid import DashboardGrid, GridError, dashboard_grid, sleep_grid
from habitlens.vision.marks import CellReading, read_marks
from habitlens.vision.rectify import load_image, save_image
from habitlens.vision.sleep_chart import SleepDot, format_reading, read_sleep

MARKS = ("done", "not_done", "uncertain")
CLOSE_ENOUGH_HOURS = 0.5


@dataclass(frozen=True)
class MarkError:
    row: int
    day: int
    truth: str
    predicted: str
    ink: float


@dataclass
class MarkEvaluation:
    confusion: dict[tuple[str, str], int] = field(default_factory=dict)  # (gerçek, tahmin)
    errors: list[MarkError] = field(default_factory=list)

    def count(self, truth: str, predicted: str) -> int:
        return self.confusion.get((truth, predicted), 0)

    @property
    def total(self) -> int:
        return sum(self.confusion.values())

    @property
    def decided(self) -> int:
        return self.total - sum(self.count(t, "uncertain") for t in MARKS)

    @property
    def coverage(self) -> float:
        return self.decided / self.total if self.total else 0.0

    @property
    def accuracy(self) -> float:
        correct = self.count("done", "done") + self.count("not_done", "not_done")
        return correct / self.decided if self.decided else 0.0

    @property
    def precision(self) -> float:
        """Okuyucunun X dediklerinin ne kadarı gerçekten X?"""
        predicted_done = self.count("done", "done") + self.count("not_done", "done")
        return self.count("done", "done") / predicted_done if predicted_done else 0.0

    @property
    def recall(self) -> float:
        """Gerçek X'lerin ne kadarını buldu?"""
        actual_done = sum(self.count("done", p) for p in MARKS)
        return self.count("done", "done") / actual_done if actual_done else 0.0


def compare_marks(sheet: MonthSheet, readings: list[CellReading]) -> MarkEvaluation:
    """Sadece kağıtta kullanılan satırlar ve takip edilen günler karşılaştırılır."""
    predicted = {(r.row, r.day): r for r in readings}
    result = MarkEvaluation()
    for row in sheet.rows:
        for day, truth in sorted(row.marks.items()):
            if truth == "uncertain":
                continue  # doğru cevabı biz de bilmiyoruz
            reading = predicted[(row.row_number, day)]
            key = (truth, reading.mark)
            result.confusion[key] = result.confusion.get(key, 0) + 1
            if reading.mark != truth:
                result.errors.append(
                    MarkError(row.row_number, day, truth, reading.mark, reading.ink)
                )
    return result


@dataclass(frozen=True)
class SleepError:
    day: int
    truth: SleepReading | None
    predicted: SleepReading | None


@dataclass
class SleepEvaluation:
    differences: list[float] = field(default_factory=list)  # tahmin - gerçek (saat)
    both_below: int = 0
    errors: list[SleepError] = field(default_factory=list)  # büyük farklar + aşağıdakiler
    below_mismatch: int = 0  # biri "<5", diğeri saat
    missed: int = 0  # kağıtta var, okuyucu bulamadı
    extra: int = 0  # okuyucu buldu, kağıtta yok

    @property
    def mae(self) -> float:
        return float(np.mean(np.abs(self.differences))) if self.differences else 0.0

    @property
    def bias(self) -> float:
        return float(np.mean(self.differences)) if self.differences else 0.0

    @property
    def close_enough(self) -> float:
        if not self.differences:
            return 0.0
        return float(np.mean(np.abs(self.differences) <= CLOSE_ENOUGH_HOURS))


def compare_sleep(sheet: MonthSheet, dots: list[SleepDot]) -> SleepEvaluation:
    predicted = {dot.day: dot.reading for dot in dots}
    result = SleepEvaluation()
    for day in sorted(set(sheet.sleep) | set(predicted)):
        truth, guess = sheet.sleep.get(day), predicted.get(day)
        if truth and guess and truth.below_chart and guess.below_chart:
            result.both_below += 1
            continue
        if truth and guess and not truth.below_chart and not guess.below_chart:
            difference = guess.hours - truth.hours
            result.differences.append(difference)
            if abs(difference) > CLOSE_ENOUGH_HOURS:
                result.errors.append(SleepError(day, truth, guess))
            continue
        if truth and guess:
            result.below_mismatch += 1
        elif truth:
            result.missed += 1
        else:
            result.extra += 1
        result.errors.append(SleepError(day, truth, guess))
    return result


def _cell(reading: SleepReading | None) -> str:
    return format_reading(reading) if reading else "-"


def print_report(month: str, marks: MarkEvaluation, sleep: SleepEvaluation) -> None:
    print(f"\n=== {month} ===")
    print(f"X: {marks.total} hücre | kapsama {marks.coverage:.1%} | doğruluk {marks.accuracy:.1%}")
    print(f"   done için kesinlik {marks.precision:.1%}, duyarlılık {marks.recall:.1%}")
    print("   gerçek \\ tahmin    done  not_done  uncertain")
    for truth in ("done", "not_done"):
        counts = "".join(f"{marks.count(truth, p):>10}" for p in MARKS)
        print(f"   {truth:<14}{counts}")
    for e in marks.errors:
        print(
            f"   HATA satır {e.row:>2}, gün {e.day:>2}: "
            f"gerçek {e.truth}, tahmin {e.predicted} (mürekkep {e.ink:.3f})"
        )
    print(
        f"Uyku: {len(sleep.differences)} gün saatle karşılaştırıldı | MAE {sleep.mae:.2f} sa"
        f" | sapma {sleep.bias:+.2f} sa | ±{CLOSE_ENOUGH_HOURS} içinde {sleep.close_enough:.1%}"
    )
    print(
        f"   '<5' uyuşan {sleep.both_below}, uyuşmayan {sleep.below_mismatch}"
        f" | kaçırılan {sleep.missed} | fazladan {sleep.extra}"
    )
    for e in sleep.errors:
        print(f"   FARK gün {e.day:>2}: gerçek {_cell(e.truth)}, okunan {_cell(e.predicted)}")


def draw_errors(image: np.ndarray, grid: DashboardGrid, errors: list[MarkError]) -> np.ndarray:
    """Yanlış okunan hücreler: kırmızı = fazladan X, mavi = kaçırılan X."""
    out = image.copy()
    for e in errors:
        box = grid.cell(e.row, e.day)
        color = (0, 0, 255) if e.truth == "not_done" else (255, 0, 0)
        cv2.rectangle(out, (box.x0 + 1, box.y0 + 1), (box.x1 - 1, box.y1 - 1), color, 3)
    return out


SHEETS_DIR = Path("data/private/sheets")
RECTIFIED_DIR = Path("data/private/rectified")
OUTPUT_DIR = Path("data/private/eval")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    all_marks, all_sleep = MarkEvaluation(), SleepEvaluation()
    evaluated = 0
    for sheet_path in sorted(SHEETS_DIR.glob("*.csv")):
        month = sheet_path.stem
        dashboard_path = RECTIFIED_DIR / f"{month}_dashboard.png"
        sleep_path = RECTIFIED_DIR / f"{month}_sleep.png"
        if not dashboard_path.exists():
            print(f"\n{month}: düzleştirilmiş fotoğraf yok, atlandı")
            continue
        year, month_number = month_from_filename(sheet_path)
        try:
            sheet = parse_sheet_csv(sheet_path.read_text(encoding="utf-8-sig"), year, month_number)
        except SheetFormatError as error:
            print(f"\n{month}: CSV okunamadı: {error}")
            continue
        n_days = len(sheet.days)

        dashboard, sleep_image = load_image(dashboard_path), load_image(sleep_path)
        try:
            grid = dashboard_grid(dashboard)
            dots = read_sleep(sleep_image, sleep_grid(sleep_image), n_days)
        except GridError as error:
            print(f"\n{month}: {error}")
            continue
        marks = compare_marks(sheet, read_marks(dashboard, grid, n_days))
        sleep = compare_sleep(sheet, dots)

        print_report(month, marks, sleep)
        save_image(OUTPUT_DIR / f"{month}.png", draw_errors(dashboard, grid, marks.errors))
        evaluated += 1

        for key, value in marks.confusion.items():
            all_marks.confusion[key] = all_marks.confusion.get(key, 0) + value
        all_marks.errors += marks.errors
        all_sleep.differences += sleep.differences
        all_sleep.both_below += sleep.both_below
        all_sleep.below_mismatch += sleep.below_mismatch
        all_sleep.missed += sleep.missed
        all_sleep.extra += sleep.extra

    if not evaluated:
        print(f"Karşılaştırılacak ay yok: {SHEETS_DIR} ve {RECTIFIED_DIR} dosyalarına bak")
        return 2
    print(f"\n=== TOPLAM ({evaluated} ay) ===")
    print(
        f"X: {all_marks.total} hücre | kapsama {all_marks.coverage:.1%} | "
        f"doğruluk {all_marks.accuracy:.1%} | hata {len(all_marks.errors)}"
    )
    print(f"   done için kesinlik {all_marks.precision:.1%}, duyarlılık {all_marks.recall:.1%}")
    print(
        f"Uyku: MAE {all_sleep.mae:.2f} sa | sapma {all_sleep.bias:+.2f} sa | "
        f"±{CLOSE_ENOUGH_HOURS} içinde {all_sleep.close_enough:.1%} | "
        f"'<5' uyuşan {all_sleep.both_below}, uyuşmayan {all_sleep.below_mismatch} | "
        f"kaçırılan {all_sleep.missed} | fazladan {all_sleep.extra}"
    )
    print(f"Hata görselleri -> {OUTPUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
