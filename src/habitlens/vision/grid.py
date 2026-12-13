"""Düzleştirilmiş tablolarda ızgara çizgilerini bulur.

Düzleştirmeden sonra tablolar sabit boyutta, ama çizgiler her fotoğrafta birkaç piksel
kayabiliyor (kağıt kıvrılması, baskı farkı). Bu yüzden hücre sınırlarını sabit
sayılarla değil, her görüntüde çizgileri yeniden bularak belirliyoruz.

Yöntem: morfolojik açma (opening). Uzun ve ince bir "fırça" ile siyah pikseller
taranır; bu fırçanın tamamen sığmadığı her şey (X'ler, el yazısı, lekeler) silinir,
geriye sadece uzun düz çizgiler kalır.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from habitlens.vision.rectify import SLEEP_SIZE, load_image, save_image

PROTOCOL_ROWS = 12
DAYS = 31

# Beklenen çizgi sayıları (dış çerçeve dahil).
# Dikey: sol kenar, etiket sütununun sağı, 31 gün sütununun sağ kenarları.
COLUMN_LINES = 2 + DAYS
# Alışkanlık tablosu yatay: üst, başlık altı, gün no altı, gün adı altı,
# 12 protokol satırı, Total Points.
DASHBOARD_ROW_LINES = 4 + PROTOCOL_ROWS + 1
# Uyku tablosu yatay: üst, gün no altı, gün adı altı (= 10 saat), 9, 8, 7, 6, 5 saat.
SLEEP_ROW_LINES = 8
TOP_HOURS, BOTTOM_HOURS = 10, 5

MERGE_GAP = 6  # piksel: bundan yakın çizgi parçaları tek çizgi sayılır
EDGE_TOLERANCE = 8  # piksel: kenara bu kadar yakın bulunan çizgi, dış çerçevenin kendisidir


class GridError(ValueError):
    """Izgara çizgileri beklenen sayıda bulunamadı."""


def _binarize(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 10
    )


def _line_positions(binary: np.ndarray, vertical: bool) -> list[int]:
    """Uzun düz çizgilerin konumları (dikey için x'ler, yatay için y'ler)."""
    h, w = binary.shape
    if vertical:
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 3))
    else:
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (w // 4, 1))
    lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
    # Profil: her sütundaki (ya da satırdaki) çizgi pikseli sayısı.
    profile = lines.sum(axis=0 if vertical else 1) / 255
    size = w if vertical else h

    # Yan yana duran dolu sütunları (kalın bir çizgiyi) tek konumda topla.
    groups: list[list[int]] = []
    for i in np.flatnonzero(profile):
        if groups and i - groups[-1][-1] <= MERGE_GAP:
            groups[-1].append(int(i))
        else:
            groups.append([int(i)])
    centers = [round(float(np.average(g, weights=profile[g]))) for g in groups]

    # Dış çerçeve düzleştirmede tam kenara oturuyor ve bazen yarısı kesiliyor;
    # konumunu zaten bildiğimiz için bulunanı atıp kenarı kendimiz ekliyoruz.
    inner = [c for c in centers if EDGE_TOLERANCE < c < size - 1 - EDGE_TOLERANCE]
    return [0, *inner, size - 1]


def _check(name: str, found: list[int], expected: int) -> None:
    if len(found) != expected:
        raise GridError(f"{name}: {expected} çizgi bekleniyordu, {len(found)} bulundu.")


@dataclass(frozen=True)
class Box:
    x0: int
    y0: int
    x1: int
    y1: int


@dataclass(frozen=True)
class DashboardGrid:
    xs: list[int]
    ys: list[int]

    def cell(self, row: int, day: int) -> Box:
        """row: 1-12 protokol satırı, day: 1-31."""
        if not (1 <= row <= PROTOCOL_ROWS and 1 <= day <= DAYS):
            raise ValueError(f"Geçersiz hücre: satır {row}, gün {day}")
        return Box(self.xs[day], self.ys[2 + row], self.xs[day + 1], self.ys[3 + row])

    def total_cell(self, day: int) -> Box:
        return Box(self.xs[day], self.ys[-2], self.xs[day + 1], self.ys[-1])


@dataclass(frozen=True)
class SleepGrid:
    xs: list[int]
    ys: list[int]

    def day_center(self, day: int) -> int:
        return (self.xs[day] + self.xs[day + 1]) // 2

    def hour_lines(self) -> dict[int, int]:
        """Saat -> çizginin y konumu: {10: ..., 9: ..., ..., 5: ...}."""
        hours = range(TOP_HOURS, BOTTOM_HOURS - 1, -1)
        return dict(zip(hours, self.ys[2:], strict=True))


def dashboard_grid(image: np.ndarray) -> DashboardGrid:
    binary = _binarize(image)
    xs = _line_positions(binary, vertical=True)
    ys = _line_positions(binary, vertical=False)
    _check("Alışkanlık tablosu dikey", xs, COLUMN_LINES)
    _check("Alışkanlık tablosu yatay", ys, DASHBOARD_ROW_LINES)
    return DashboardGrid(xs, ys)


def sleep_grid(image: np.ndarray) -> SleepGrid:
    # Alttaki pay şeridini (5 saatin altı) çizgi aramasına katmıyoruz:
    # orada el yazısı not var ve tablonun parçası değil.
    binary = _binarize(image[: SLEEP_SIZE[1]])
    xs = _line_positions(binary, vertical=True)
    ys = _line_positions(binary, vertical=False)
    _check("Uyku tablosu dikey", xs, COLUMN_LINES)
    _check("Uyku tablosu yatay", ys, SLEEP_ROW_LINES)
    return SleepGrid(xs, ys)


def draw(image: np.ndarray, xs: list[int], ys: list[int]) -> np.ndarray:
    """Bulunan çizgileri görüntünün üstüne çizer (gözle kontrol için)."""
    out = image.copy()
    h, w = out.shape[:2]
    for x in xs:
        cv2.line(out, (x, 0), (x, h - 1), (0, 0, 255), 1)
    for y in ys:
        cv2.line(out, (0, y), (w - 1, y), (255, 0, 0), 1)
    return out


RECTIFIED_DIR = Path("data/private/rectified")
OUTPUT_DIR = Path("data/private/grid")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    dashboards = sorted(RECTIFIED_DIR.glob("*_dashboard.png"))
    if not dashboards:
        print(f"Önce: python -m habitlens.vision.rectify  ({RECTIFIED_DIR} boş)")
        return 2
    failed = 0
    for dashboard_path in dashboards:
        month = dashboard_path.name.removesuffix("_dashboard.png")
        sleep_path = RECTIFIED_DIR / f"{month}_sleep.png"
        try:
            dashboard = load_image(dashboard_path)
            sleep = load_image(sleep_path)
            d, s = dashboard_grid(dashboard), sleep_grid(sleep)
        except (GridError, ValueError) as error:
            print(f"HATA  {month}: {error}")
            failed += 1
            continue
        save_image(OUTPUT_DIR / f"{month}_dashboard.png", draw(dashboard, d.xs, d.ys))
        save_image(OUTPUT_DIR / f"{month}_sleep.png", draw(sleep, s.xs, s.ys))
        print(f"Tamam {month}")
    print(f"{len(dashboards) - failed}/{len(dashboards)} ay -> {OUTPUT_DIR}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
