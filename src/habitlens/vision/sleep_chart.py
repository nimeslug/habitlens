"""Uyku grafiğindeki noktaları saate çevirir.

Grafikte her gün için bir nokta var ve noktalar çizgiyle birleştirilmiş. Noktalar,
ızgara çizgilerinden ve birleştirme çizgisinden daha kalın. Bu farkı kullanıyoruz:
küçük, yuvarlak bir fırçayla morfolojik açma yapınca ince çizgiler siliniyor,
geriye sadece noktalar kalıyor.

Bir noktanın saati, iki saat çizgisi arasındaki konumundan doğrusal olarak hesaplanır
(7 ile 8 çizgisinin tam ortası = 7.5 saat). En alt çizginin (5 saat) altındaki nokta
"5 saatten az" demektir; kesin değeri yoktur.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from habitlens.domain.layout import month_layout
from habitlens.domain.sheet_csv import month_from_filename
from habitlens.domain.sleep import CHART_MAX_HOURS, CHART_MIN_HOURS, SleepReading
from habitlens.vision.grid import GridError, SleepGrid, binarize, sleep_grid
from habitlens.vision.rectify import load_image, save_image

DOT_SIZE = 5  # piksel: yuvarlak fırçanın çapı; 2-3 px'lik çizgiler bundan ince
MIN_DOT_AREA = 20  # piksel: bundan küçük kalıntılar nokta sayılmaz
COLUMN_PADDING = 3  # piksel: gün sütununun kenarlarındaki dikey çizgilerden uzak dur
LINE_TOLERANCE = 4  # piksel: alt çizgiye bu kadar yakın nokta tam 5 saat sayılır
BELOW_SEARCH = 45  # piksel: alt çizginin ne kadar altına kadar nokta aranır
MAX_BELOW_DOT_HEIGHT = 16  # piksel: aşağıda bundan uzun şekiller nokta değil (yazı, karalama)


@dataclass(frozen=True)
class Blob:
    x: int
    y: int
    height: int
    touches_edge: bool  # aranan bölgenin sol, sağ ya da alt kenarına değiyor mu


@dataclass(frozen=True)
class SleepDot:
    day: int
    x: int
    y: int
    reading: SleepReading


def dot_mask(image: np.ndarray) -> np.ndarray:
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (DOT_SIZE, DOT_SIZE))
    return cv2.morphologyEx(binarize(image), cv2.MORPH_OPEN, kernel)


def y_to_hours(y: float, hour_lines: dict[int, int]) -> float | None:
    """Görüntüdeki y konumunu saate çevirir; alt çizginin altındaysa None."""
    lines = sorted(hour_lines.items(), key=lambda item: item[1])  # yukarıdan aşağıya
    if y <= lines[0][1]:
        return CHART_MAX_HOURS
    for (h0, y0), (h1, y1) in zip(lines, lines[1:], strict=False):
        if y <= y1:
            return h0 + (h1 - h0) * (y - y0) / (y1 - y0)
    if y <= lines[-1][1] + LINE_TOLERANCE:
        return CHART_MIN_HOURS
    return None


def _largest_blob(mask: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> Blob | None:
    region = mask[y0:y1, x0:x1]
    count, _, stats, centroids = cv2.connectedComponentsWithStats(region)
    if count <= 1:  # 0 numaralı bileşen arka plan
        return None
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[i, cv2.CC_STAT_AREA] < MIN_DOT_AREA:
        return None
    left, top, width, height = stats[i, :4]
    cx, cy = centroids[i]
    region_h, region_w = region.shape
    return Blob(
        x=round(cx) + x0,
        y=round(cy) + y0,
        height=int(height),
        touches_edge=bool(left == 0 or left + width >= region_w or top + height >= region_h),
    )


def read_sleep(image: np.ndarray, grid: SleepGrid, n_days: int) -> list[SleepDot]:
    """Noktası bulunan günlerin uykusu (noktası olmayan gün listede yer almaz)."""
    mask = dot_mask(image)
    lines = grid.hour_lines()
    top, bottom = lines[10], lines[5]
    dots = []
    for day in range(1, n_days + 1):
        x0, x1 = grid.xs[day] + COLUMN_PADDING, grid.xs[day + 1] - COLUMN_PADDING
        # Önce grafiğin içine bak; nokta yoksa alt çizginin altına.
        blob = _largest_blob(mask, x0, x1, top - 3, bottom + LINE_TOLERANCE)
        if blob is None:
            blob = _largest_blob(mask, x0, x1, bottom + LINE_TOLERANCE, bottom + BELOW_SEARCH)
            # Aşağıda not yazısı ve karalamalar var. Gerçek bir nokta küçüktür ve gün
            # sütununun içinde kalır; sütun kenarına değen şekil komşu sütunlara taşan
            # bir yazı ya da karalamadır.
            if blob and (blob.height > MAX_BELOW_DOT_HEIGHT or blob.touches_edge):
                blob = None
        if blob is None:
            continue
        hours = y_to_hours(blob.y, lines)
        if hours is None:
            reading = SleepReading(hours=None, below_chart=True)
        else:
            reading = SleepReading(hours=round(hours, 2))
        dots.append(SleepDot(day, blob.x, blob.y, reading))
    return dots


def format_reading(reading: SleepReading) -> str:
    return "<5" if reading.below_chart else f"{reading.hours:.1f}"


def draw_dots(image: np.ndarray, dots: list[SleepDot]) -> np.ndarray:
    """Bulunan noktaları kırmızı, '5 saatten az' olanları mor daireyle gösterir."""
    out = image.copy()
    for dot in dots:
        color = (255, 0, 255) if dot.reading.below_chart else (0, 0, 255)
        cv2.circle(out, (dot.x, dot.y), 7, color, 2)
    return out


RECTIFIED_DIR = Path("data/private/rectified")
OUTPUT_DIR = Path("data/private/sleep")


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    paths = sorted(RECTIFIED_DIR.glob("*_sleep.png"))
    if not paths:
        print(f"Önce: python -m habitlens.vision.rectify  ({RECTIFIED_DIR} boş)")
        return 2
    for path in paths:
        month = path.name.removesuffix("_sleep.png")
        layout = month_layout(*month_from_filename(Path(month)))
        image = load_image(path)
        try:
            grid = sleep_grid(image)
        except GridError as error:
            print(f"{month} HATA: {error}")
            continue
        dots = {dot.day: dot for dot in read_sleep(image, grid, layout.n_days)}
        values = [
            format_reading(dots[day].reading) if day in dots else "."
            for day in range(1, layout.n_days + 1)
        ]
        print(f"{month}  {' '.join(values)}")
        save_image(OUTPUT_DIR / f"{month}.png", draw_dots(image, list(dots.values())))
    print(f"'.' = nokta bulunamadı. Görseller -> {OUTPUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
