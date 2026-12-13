"""Fotoğraftaki iki tabloyu (alışkanlıklar ve uyku) bulur ve düzleştirir.

Fotoğraf hiçbir zaman tam karşıdan çekilmez: kağıt biraz döner, eğilir, uzaklaşır.
Bu modül her tablonun dört köşesini bulur ve perspektif dönüşümüyle tabloyu
sabit boyutlu, dik bir görüntüye çevirir. Sonraki adımlar (ızgara, X tespiti, uyku
noktaları) hep bu düz görüntülerle çalışır; böylece "gün 5" her fotoğrafta aynı
piksel aralığına düşer.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

# (genişlik, yükseklik) piksel. Gerçek fotoğraflardaki ortalama oranlara göre seçildi.
DASHBOARD_SIZE = (1200, 520)
SLEEP_SIZE = (1220, 175)

# Uyku tablosunun alt kenarı 5 saat çizgisi. "5 saatten az" noktaları bu çizginin
# altına, yani tablonun dışına konuyor; onları kaybetmemek için alta pay bırakılır.
SLEEP_BOTTOM_MARGIN = 60

MIN_AREA_FRACTION = 0.05  # bir tablo fotoğrafın en az %5'ini kaplamalı
BORDER_TOLERANCE = 3  # piksel: tablo fotoğraf kenarına bu kadar yakınsa kesilmiş say
ASPECT_TOLERANCE = 0.15  # beklenen en/boy oranından en fazla %15 sapma


class RectifyError(ValueError):
    """Fotoğraftan tablolar güvenilir şekilde çıkarılamadı."""


@dataclass(frozen=True)
class Rectified:
    dashboard: np.ndarray
    sleep: np.ndarray


def load_image(path: Path) -> np.ndarray:
    # cv2.imread Windows'ta Türkçe karakterli yollarda başarısız olabiliyor;
    # dosyayı önce bayt olarak okuyup sonra çözmek her yolda çalışır.
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise RectifyError(f"Görüntü okunamadı: {path}")
    return image


def order_corners(points: np.ndarray) -> np.ndarray:
    """Noktalardan dört köşeyi seçer: sol üst, sağ üst, sağ alt, sol alt.

    Sol üst köşede x + y en küçük, sağ altta en büyüktür.
    Sağ üstte x - y en büyük, sol altta en küçüktür.
    Kağıt hafif döndüğünde de doğru çalışır (45 dereceye yaklaşınca bozulur).
    """
    p = points.reshape(-1, 2).astype(np.float32)
    total = p.sum(axis=1)
    diff = p[:, 0] - p[:, 1]
    return np.array([p[total.argmin()], p[diff.argmax()], p[total.argmax()], p[diff.argmin()]])


def _touches_border(contour: np.ndarray, width: int, height: int) -> bool:
    p = contour.reshape(-1, 2)
    t = BORDER_TOLERANCE
    return bool(
        (p[:, 0] <= t).any()
        or (p[:, 1] <= t).any()
        or (p[:, 0] >= width - 1 - t).any()
        or (p[:, 1] >= height - 1 - t).any()
    )


def _aspect(corners: np.ndarray) -> float:
    tl, tr, br, bl = corners
    width = (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)) / 2
    height = (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2
    return float(width / height)


def find_tables(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Alışkanlık ve uyku tablolarının köşelerini döndürür (üstteki önce)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # Uyarlamalı eşik: her pikseli kendi çevresinin ortalamasıyla karşılaştırır.
    # Fotoğrafın bir köşesi gölgede, diğeri aydınlık olsa da çizgiler seçilir.
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 10
    )
    # RETR_EXTERNAL: sadece en dıştaki şekiller. Tablonun iç çizgileri ve X'ler,
    # tablonun dış çerçevesinin içinde kaldığı için ayrı şekil olarak gelmez.
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = gray.shape
    largest = sorted(contours, key=cv2.contourArea, reverse=True)[:2]

    if len(largest) < 2 or any(
        cv2.contourArea(c) < MIN_AREA_FRACTION * width * height for c in largest
    ):
        raise RectifyError("İki tablo bulunamadı. Formun tamamı fotoğrafta görünüyor mu?")

    for contour in largest:
        if _touches_border(contour, width, height):
            raise RectifyError(
                "Tablolardan biri fotoğrafın kenarına değiyor, yani kesilmiş olabilir. "
                "Formun tamamı kadraja girecek şekilde yeniden çekin."
            )

    # Üstteki (y'si küçük olan) alışkanlık tablosu, alttaki uyku tablosu.
    top, bottom = sorted(largest, key=lambda c: cv2.boundingRect(c)[1])
    dashboard, sleep = order_corners(top), order_corners(bottom)

    for name, corners, (w, h) in [
        ("Alışkanlık", dashboard, DASHBOARD_SIZE),
        ("Uyku", sleep, SLEEP_SIZE),
    ]:
        expected = w / h
        if abs(_aspect(corners) - expected) > ASPECT_TOLERANCE * expected:
            raise RectifyError(f"{name} tablosunun şekli beklenenden farklı.")

    return dashboard, sleep


def warp(
    image: np.ndarray, corners: np.ndarray, size: tuple[int, int], bottom_margin: int = 0
) -> np.ndarray:
    """Dört köşeyi verilen boyuttaki dikdörtgene taşır.

    bottom_margin > 0 ise tablonun alt kenarının altındaki şerit de alınır.
    """
    w, h = size
    target = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    matrix = cv2.getPerspectiveTransform(corners.astype(np.float32), target)
    return cv2.warpPerspective(image, matrix, (w, h + bottom_margin), borderValue=(255, 255, 255))


def rectify(image: np.ndarray) -> Rectified:
    dashboard, sleep = find_tables(image)
    return Rectified(
        dashboard=warp(image, dashboard, DASHBOARD_SIZE),
        sleep=warp(image, sleep, SLEEP_SIZE, bottom_margin=SLEEP_BOTTOM_MARGIN),
    )


RAW_DIR = Path("data/raw")
OUTPUT_DIR = Path("data/private/rectified")


def save_image(path: Path, image: np.ndarray) -> None:
    # load_image ile aynı sebep: Windows yollarında güvenli yazma.
    ok, encoded = cv2.imencode(path.suffix, image)
    if not ok:
        raise RectifyError(f"Görüntü kaydedilemedi: {path}")
    encoded.tofile(str(path))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    # Argüman verilmezse data/raw içindeki tüm fotoğraflar işlenir.
    # (PowerShell *.jpg gibi kalıpları Python'a açmadan iletir; bu yüzden klasörü biz tarıyoruz.)
    paths = [Path(a) for a in args] if args else sorted(RAW_DIR.glob("*.jpg"))
    if not paths:
        print(f"Fotoğraf bulunamadı: {RAW_DIR}")
        return 2
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    failed = 0
    for path in paths:
        try:
            result = rectify(load_image(path))
        except RectifyError as error:
            print(f"HATA  {path.name}: {error}")
            failed += 1
            continue
        save_image(OUTPUT_DIR / f"{path.stem}_dashboard.png", result.dashboard)
        save_image(OUTPUT_DIR / f"{path.stem}_sleep.png", result.sleep)
        print(f"Tamam {path.name}")
    print(f"{len(paths) - failed}/{len(paths)} fotoğraf düzleştirildi -> {OUTPUT_DIR}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
