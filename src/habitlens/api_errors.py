"""Hata analizi: fotoğraf okuyucusunun elle aktarılmış aylarda nerede yanıldığı.

Değerlendirme istek anında çalışır (birkaç ay, ~1 sn). Veriler data/private içinde kalır;
bu uç noktalar sadece kendi bilgisayarındaki API'den görülür.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi import Path as PathParam

from habitlens.config import Settings, get_settings
from habitlens.vision.evaluate import (
    CellInk,
    MarkEvaluation,
    SleepEvaluation,
    evaluate_all,
)
from habitlens.vision.grid import GridError, dashboard_grid
from habitlens.vision.marks import DONE_FROM, NOT_DONE_BELOW
from habitlens.vision.rectify import load_image
from habitlens.vision.sleep_chart import format_reading
from habitlens.vision.vlm import cell_png

router = APIRouter(prefix="/errors", tags=["errors"])
MONTH = re.compile(r"^\d{4}-\d{2}$")  # dosya yoluna girdiği için sıkı kontrol


def private_dir(settings: Annotated[Settings, Depends(get_settings)]) -> Path:
    return settings.data_dir / "private"


PrivateDir = Annotated[Path, Depends(private_dir)]


@dataclass
class ConfusionCell:
    truth: str
    predicted: str
    count: int


@dataclass
class CellError:
    row: int
    label: str
    day: int
    truth: str
    predicted: str
    ink: float


@dataclass
class SleepMiss:
    day: int
    truth: str  # "7.5", "<5" ya da "-"
    predicted: str


@dataclass
class ReaderScore:
    month: str  # "2026-02" ya da toplam için "all"
    cells: int
    coverage: float
    accuracy: float
    precision: float
    recall: float
    confusion: list[ConfusionCell]
    errors: list[CellError]
    sleep_compared: int
    sleep_mae: float
    sleep_bias: float
    sleep_close_enough: float
    sleep_below_agree: int
    sleep_below_mismatch: int
    sleep_missed: int
    sleep_extra: int
    sleep_errors: list[SleepMiss]


@dataclass
class ReaderReport:
    months: list[ReaderScore]
    total: ReaderScore | None
    skipped: list[str]  # değerlendirilemeyen aylar ve sebebi
    inks: list[CellInk]  # bütün hücreler: eşiklerin nereye düştüğünü görmek için
    not_done_below: float
    done_from: float


def _reading(reading) -> str:
    return format_reading(reading) if reading else "-"


def _score(month: str, marks: MarkEvaluation, sleep: SleepEvaluation) -> ReaderScore:
    return ReaderScore(
        month,
        marks.total,
        round(marks.coverage, 6),
        round(marks.accuracy, 6),
        round(marks.precision, 6),
        round(marks.recall, 6),
        [ConfusionCell(t, p, n) for (t, p), n in sorted(marks.confusion.items())],
        [
            CellError(e.row, e.label, e.day, e.truth, e.predicted, round(e.ink, 4))
            for e in marks.errors
        ],
        len(sleep.differences),
        round(sleep.mae, 3),
        round(sleep.bias, 3),
        round(sleep.close_enough, 6),
        sleep.both_below,
        sleep.below_mismatch,
        sleep.missed,
        sleep.extra,
        [SleepMiss(e.day, _reading(e.truth), _reading(e.predicted)) for e in sleep.errors],
    )


@router.get("/reader")
def reader(directory: PrivateDir) -> ReaderReport:
    """Elle aktarılmış her ay için karışıklık matrisi, hatalı hücreler ve uyku farkları."""
    results, skipped = evaluate_all(directory / "sheets", directory / "rectified")
    all_marks, all_sleep = MarkEvaluation(), SleepEvaluation()
    for result in results:
        all_marks.merge(result.marks)
        all_sleep.merge(result.sleep)
    return ReaderReport(
        [_score(r.month, r.marks, r.sleep) for r in results],
        _score("all", all_marks, all_sleep) if results else None,
        skipped,
        [CellInk(c.truth, c.predicted, round(c.ink, 4)) for c in all_marks.inks],
        NOT_DONE_BELOW,
        DONE_FROM,
    )


@router.get("/reader/{month}/cells/{row}/{day}", response_class=Response)
def cell_image(
    month: str,
    row: Annotated[int, PathParam(ge=1, le=12)],
    day: Annotated[int, PathParam(ge=1, le=31)],
    directory: PrivateDir,
) -> Response:
    """Bir hücrenin büyütülmüş görüntüsü: okuyucunun neden yanıldığını görmek için."""
    if not MONTH.match(month):
        raise HTTPException(422, "Ay YYYY-MM biçiminde olmalı")
    path = directory / "rectified" / f"{month}_dashboard.png"
    if not path.exists():
        raise HTTPException(404, "Bu ayın düzleştirilmiş fotoğrafı yok")
    image = load_image(path)
    try:
        box = dashboard_grid(image).cell(row, day)
    except GridError as error:
        raise HTTPException(422, str(error)) from error
    return Response(cell_png(image, box), media_type="image/png")
