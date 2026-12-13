"""Alışkanlık tablosunun hücrelerinde X olup olmadığını okur.

İlk sürüm kasıtlı olarak basit: hücrenin içindeki mürekkep oranına bakıyoruz.
Gerçek fotoğraflarda bu oran iki gruba net ayrılıyor: boş hücreler %1'in altında,
X'li hücreler çoğunlukla %12'nin üstünde. Aradaki boşluğa düşen hücreleri tahmin
etmek yerine "uncertain" olarak işaretleyip insana bırakıyoruz.

Eşikler sadece geliştirme aylarına (Ocak, Mart–Mayıs, Ağustos–Ekim) bakılarak seçildi.
Elle aktarılan Şubat, Temmuz ve Kasım test için ayrıldı; başarıyı onlarla ölçeceğiz.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from habitlens.domain.layout import month_layout
from habitlens.domain.sheet_csv import month_from_filename
from habitlens.vision.grid import (
    PROTOCOL_ROWS,
    Box,
    DashboardGrid,
    GridError,
    binarize,
    dashboard_grid,
)
from habitlens.vision.rectify import load_image, save_image

CELL_MARGIN = 5  # piksel: hücre kenarındaki ızgara çizgilerini ölçüme katmamak için
NOT_DONE_BELOW = 0.03  # mürekkep oranı bunun altındaysa boş
DONE_FROM = 0.08  # bundan itibaren X; arası belirsiz

COLORS = {"done": (0, 160, 0), "uncertain": (0, 140, 255)}  # BGR: yeşil, turuncu


@dataclass(frozen=True)
class CellReading:
    row: int
    day: int
    ink: float
    mark: str


def ink_ratio(binary: np.ndarray, box: Box, margin: int = CELL_MARGIN) -> float:
    """Hücrenin iç kısmındaki mürekkep piksellerinin oranı (0-1)."""
    inner = binary[box.y0 + margin : box.y1 - margin, box.x0 + margin : box.x1 - margin]
    return float(inner.mean() / 255)


def classify(ink: float) -> str:
    if ink < NOT_DONE_BELOW:
        return "not_done"
    if ink >= DONE_FROM:
        return "done"
    return "uncertain"


def read_marks(image: np.ndarray, grid: DashboardGrid, n_days: int) -> list[CellReading]:
    """Ayın günleri için her protokol hücresini okur ("-" sütunları atlanır)."""
    binary = binarize(image)
    readings = []
    for row in range(1, PROTOCOL_ROWS + 1):
        for day in range(1, n_days + 1):
            ink = ink_ratio(binary, grid.cell(row, day))
            readings.append(CellReading(row, day, round(ink, 3), classify(ink)))
    return readings


def draw_marks(image: np.ndarray, grid: DashboardGrid, readings: list[CellReading]) -> np.ndarray:
    """X bulunan hücreleri yeşil, belirsizleri turuncu çerçeveyle gösterir."""
    out = image.copy()
    for r in readings:
        if r.mark in COLORS:
            box = grid.cell(r.row, r.day)
            thickness = 3 if r.mark == "uncertain" else 2
            cv2.rectangle(
                out, (box.x0 + 2, box.y0 + 2), (box.x1 - 2, box.y1 - 2), COLORS[r.mark], thickness
            )
    return out


RECTIFIED_DIR = Path("data/private/rectified")
OUTPUT_DIR = Path("data/private/marks")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    paths = sorted(RECTIFIED_DIR.glob("*_dashboard.png"))
    if not paths:
        print(f"Önce: python -m habitlens.vision.rectify  ({RECTIFIED_DIR} boş)")
        return 2
    print("Ay       X   boş  belirsiz")
    for path in paths:
        month = path.name.removesuffix("_dashboard.png")
        layout = month_layout(*month_from_filename(Path(month)))
        image = load_image(path)
        try:
            grid = dashboard_grid(image)
        except GridError as error:
            print(f"{month} HATA: {error}")
            continue
        readings = read_marks(image, grid, layout.n_days)
        counts = {m: sum(r.mark == m for r in readings) for m in ("done", "not_done", "uncertain")}
        print(f"{month} {counts['done']:4} {counts['not_done']:5} {counts['uncertain']:9}")
        for r in readings:
            if r.mark == "uncertain":
                print(f"         belirsiz: satır {r.row}, gün {r.day} (mürekkep {r.ink:.3f})")
        save_image(OUTPUT_DIR / f"{month}.png", draw_marks(image, grid, readings))
    print(f"Görseller -> {OUTPUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
