"""Hücreleri bir görsel dil modeline (VLM) okutup kural tabanlı okuyucuyla karşılaştırır.

Deney sorusu: Kağıttaki X'leri mürekkep oranı eşiği mi, yoksa resim anlayan bir dil
modeli mi daha iyi okuyor?

Karşılaştırmanın adil olması için:
* Aynı hücreler: ikisi de aynı ızgarayı ve aynı hücre kutularını kullanır; sadece
  "X var mı?" kararını veren değişir.
* Aynı doğru cevaplar: elle aktarılmış test ayları (Şubat, Temmuz, Kasım). Okuyucunun
  eşikleri bu aylara bakılmadan seçilmişti; diğer aylar okuyucunun taslağından
  incelendiği için onun hatalarına benzeyebilir ve karşılaştırmayı onun lehine eğer.
* Aynı ölçüler: kapsama, doğruluk, kesinlik, duyarlılık ve süre.
* Modele "emin değilim" (UNSURE) seçeneği de verilir: cevabı zorlamak, bilmediğini
  söylemesini engeller ve uydurmaya iter.

    python -m habitlens.vision.vlm 2026-02 2026-07 2026-11
    python -m habitlens.vision.vlm 2026-02 --rows 3      # hızlı deneme: ilk 3 satır

Fotoğraflar ve sonuçlar data/private altında kalır; model bilgisayarda çalışır.
"""

import argparse
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np
from ollama import Client

from habitlens.domain.sheet_csv import month_from_filename, parse_sheet_csv
from habitlens.vision.evaluate import MarkEvaluation, compare_marks
from habitlens.vision.grid import PROTOCOL_ROWS, Box, DashboardGrid, dashboard_grid
from habitlens.vision.marks import CellReading, read_marks
from habitlens.vision.rectify import load_image

PROMPT = (
    "This image is one cell of a paper habit tracker. Is there a handwritten X mark "
    "in it? Answer with exactly one word: X, EMPTY or UNSURE."
)
ANSWERS = {"X": "done", "EMPTY": "not_done"}  # başka her cevap: uncertain
CROP_MARGIN = 3  # piksel: ızgara çizgilerini kesmek için
SCALE = 4  # hücreler ~34 px; model küçük resimlerde zorlanmasın diye büyüt

SHEETS_DIR = Path("data/private/sheets")
RECTIFIED_DIR = Path("data/private/rectified")
OUTPUT_DIR = Path("data/private/eval")


def cell_png(image: np.ndarray, box: Box) -> bytes:
    """Hücrenin içini kesip büyütür ve PNG olarak döndürür."""
    crop = image[
        box.y0 + CROP_MARGIN : box.y1 - CROP_MARGIN, box.x0 + CROP_MARGIN : box.x1 - CROP_MARGIN
    ]
    crop = cv2.resize(crop, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
    ok, png = cv2.imencode(".png", crop)
    if not ok:
        raise ValueError("Hücre PNG'ye çevrilemedi")
    return png.tobytes()


def parse_answer(text: str) -> str:
    """Modelin cevabını işarete çevirir. Beklenmeyen her cevap: uncertain."""
    words = text.strip().strip(".").upper().split()
    return ANSWERS.get(words[0], "uncertain") if words else "uncertain"


class VlmMarkReader:
    def __init__(self, client: Client, model: str):
        self.client = client
        self.model = model

    def ask(self, png: bytes) -> str:
        response = self.client.chat(
            model=self.model,
            messages=[{"role": "user", "content": PROMPT, "images": [png]}],
            think=False,
            options={"temperature": 0, "num_predict": 5},  # tekrarlanabilir ve kısa
        )
        return response.message.content or ""

    def read(
        self, image: np.ndarray, grid: DashboardGrid, n_days: int, rows: int = PROTOCOL_ROWS
    ) -> list[CellReading]:
        readings = []
        for row in range(1, rows + 1):
            for day in range(1, n_days + 1):
                mark = parse_answer(self.ask(cell_png(image, grid.cell(row, day))))
                readings.append(CellReading(row, day, -1.0, mark))  # ink: VLM'de yok
        return readings


@dataclass
class Score:
    reader: str
    cells: int
    coverage: float
    accuracy: float
    precision: float
    recall: float
    errors: int
    seconds: float


def score(reader: str, evaluation: MarkEvaluation, seconds: float) -> Score:
    return Score(
        reader,
        evaluation.total,
        round(evaluation.coverage, 4),
        round(evaluation.accuracy, 4),
        round(evaluation.precision, 4),
        round(evaluation.recall, 4),
        len(evaluation.errors),
        round(seconds, 1),
    )


def table(scores: list[Score]) -> str:
    lines = [
        "| Okuyucu | Hücre | Kapsama | Doğruluk | Kesinlik | Duyarlılık | Hata | Süre |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in scores:
        lines.append(
            f"| {s.reader} | {s.cells} | {s.coverage:.1%} | {s.accuracy:.1%} | "
            f"{s.precision:.1%} | {s.recall:.1%} | {s.errors} | {s.seconds:.0f} sn |"
        )
    return "\n".join(lines)


def main() -> None:
    from habitlens.config import get_settings

    parser = argparse.ArgumentParser(description="Kural tabanlı okuyucu ile VLM karşılaştırması")
    parser.add_argument("months", nargs="+", help="YYYY-MM; elle aktarılmış test ayları")
    parser.add_argument("--model", help="Ollama model adı (varsayılan: ayarlardaki)")
    parser.add_argument("--rows", type=int, default=PROTOCOL_ROWS, help="ilk kaç satır okunsun")
    args = parser.parse_args()

    settings = get_settings()
    model = args.model or settings.ollama_model
    vlm = VlmMarkReader(Client(host=settings.ollama_host), model)
    totals = {"kural": MarkEvaluation(), model: MarkEvaluation()}
    seconds = {"kural": 0.0, model: 0.0}
    details = []

    for name in args.months:
        year, month = month_from_filename(Path(name))
        sheet = parse_sheet_csv(
            (SHEETS_DIR / f"{name}.csv").read_text(encoding="utf-8-sig"), year, month
        )
        sheet.rows = [r for r in sheet.rows if r.row_number <= args.rows]
        n_days = len(sheet.days)
        image = load_image(RECTIFIED_DIR / f"{name}_dashboard.png")
        grid = dashboard_grid(image)

        start = time.perf_counter()
        rule = compare_marks(sheet, read_marks(image, grid, n_days))
        rule_seconds = time.perf_counter() - start
        start = time.perf_counter()
        print(f"{name}: VLM {args.rows * n_days} hücre okuyor…", flush=True)
        model_eval = compare_marks(sheet, vlm.read(image, grid, n_days, args.rows))
        model_seconds = time.perf_counter() - start

        print(table([score("kural", rule, rule_seconds), score(model, model_eval, model_seconds)]))
        for reader, evaluation, took in [
            ("kural", rule, rule_seconds),
            (model, model_eval, model_seconds),
        ]:
            for key, value in evaluation.confusion.items():
                totals[reader].confusion[key] = totals[reader].confusion.get(key, 0) + value
            totals[reader].errors += evaluation.errors
            seconds[reader] += took
        details.append(
            {
                "month": name,
                "vlm_errors": [asdict(e) for e in model_eval.errors],
                "rule_errors": [asdict(e) for e in rule.errors],
            }
        )

    print(f"\n=== TOPLAM ({len(args.months)} ay) ===")
    print(table([score(reader, totals[reader], seconds[reader]) for reader in totals]))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / f"vlm-{model.replace(':', '-')}.json"
    target.write_text(json.dumps(details, indent=2) + "\n", encoding="utf-8")
    print(f"Hatalar: {target}")


if __name__ == "__main__":
    main()
