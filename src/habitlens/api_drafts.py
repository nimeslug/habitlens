"""Taslak inceleme API'si: fotoğraftan taslak üret, düzelt, kontrol et, yükle.

Komut satırındaki `python -m habitlens.vision.draft` ile aynı işlemler; inceleme
arayüzü (web/) bunları kullanır.
"""

from dataclasses import dataclass
from typing import Annotated

import cv2
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from habitlens.config import get_settings
from habitlens.deps import SessionDep
from habitlens.domain.sheet_csv import SheetFormatError, month_from_filename, parse_sheet_csv
from habitlens.export_sheet import MonthNotFound, export_sheet
from habitlens.import_sheet import import_sheet
from habitlens.models import Month
from habitlens.vision.draft import (
    DataPaths,
    DraftCheck,
    DraftError,
    DraftTable,
    check_draft,
    create_draft,
    reopen_draft,
    table_from_csv,
    table_to_csv,
)
from habitlens.vision.rectify import save_image

router = APIRouter(prefix="/drafts", tags=["drafts"])


def get_paths() -> DataPaths:
    """Veri klasörleri. Testlerde geçici bir klasörle değiştirilir."""
    return DataPaths(get_settings().data_dir)


PathsDep = Annotated[DataPaths, Depends(get_paths)]


@dataclass
class PhotoStatus:
    year: int
    month: int
    status: str  # "new": sadece fotoğraf, "draft": inceleniyor, "loaded": yüklenmiş
    photo: bool  # fotoğrafı var mı (yüklenmiş bir ayın fotoğrafı kaybolmuş olabilir)


@dataclass
class DraftView:
    table: DraftTable
    check: DraftCheck
    image: bool  # okuyucunun görseli var mı


@dataclass
class AcceptResult:
    rows: int
    cells: int
    sleep: int
    unresolved: list[str]  # hiçbir alışkanlığa bağlanamayan etiketler


def _read(paths: DataPaths, year: int, month: int) -> str:
    path = paths.draft(year, month)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{year}-{month:02d} için taslak yok")
    return path.read_text(encoding="utf-8-sig")


def _view(paths: DataPaths, text: str, year: int, month: int) -> DraftView:
    return DraftView(
        table_from_csv(text, year, month),
        check_draft(text, year, month),
        image=paths.overlay(year, month).exists(),
    )


def _months_in(folder, pattern: str) -> set[tuple[int, int]]:
    found = set()
    for path in folder.glob(pattern):
        try:
            found.add(month_from_filename(path))
        except SheetFormatError:
            continue  # YYYY-MM biçiminde olmayan dosyalar
    return found


@router.get("")
def list_photos(paths: PathsDep, session: SessionDep) -> list[PhotoStatus]:
    """Fotoğrafı ya da kaydı olan her ay ve inceleme durumu."""
    photos = _months_in(paths.raw, "*.jpg")
    drafts = _months_in(paths.drafts, "*.csv")
    sheets = _months_in(paths.sheets, "*.csv")
    loaded = {(y, m) for y, m in session.execute(select(Month.year, Month.month))}

    result = []
    for year, month in sorted(photos | drafts | sheets | loaded):
        key = (year, month)
        if key in drafts:
            status = "draft"
        elif key in sheets or key in loaded:
            status = "loaded"
        else:
            status = "new"
        result.append(PhotoStatus(year, month, status, photo=key in photos))
    return result


MAX_PHOTO_BYTES = 25 * 1024 * 1024  # telefon fotoğrafları için bol bol yeter


@router.put("/{year}/{month}/photo")
async def upload_photo(
    year: int, month: int, request: Request, paths: PathsDep, session: SessionDep
) -> PhotoStatus:
    """Ayın fotoğrafını yükler; varsa eskisinin yerine geçer.

    İsteğin gövdesi resim dosyasının kendisidir (JPEG, PNG, ...). Resim JPEG olarak
    kaydedilir; telefonun yön bilgisi (EXIF) uygulanır, yan çekilmiş fotoğraf düzelir.
    """
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise HTTPException(status_code=422, detail="Geçersiz ay")
    if paths.draft(year, month).exists():
        raise HTTPException(
            status_code=409,
            detail="Bu ayın açık bir taslağı var; önce onu onayla ya da sil.",
        )
    body = await request.body()
    if len(body) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Fotoğraf çok büyük (en fazla 25 MB)")
    image = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(
            status_code=422,
            detail="Resim okunamadı. JPEG ya da PNG yükle (iPhone'un HEIC biçimi okunamıyor).",
        )
    paths.raw.mkdir(parents=True, exist_ok=True)
    save_image(paths.photo(year, month), image)
    return next(p for p in list_photos(paths, session) if (p.year, p.month) == (year, month))


@router.post("/{year}/{month}", status_code=201)
def make_draft(year: int, month: int, paths: PathsDep) -> DraftView:
    """Fotoğrafı okuyup taslak üretir."""
    try:
        create_draft(paths, year, month)
    except DraftError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError as error:  # RectifyError, GridError: fotoğraf okunamadı
        raise HTTPException(status_code=422, detail=str(error)) from None
    return _view(paths, _read(paths, year, month), year, month)


@router.post("/{year}/{month}/reopen", status_code=201)
def reopen(year: int, month: int, paths: PathsDep, session: SessionDep) -> DraftView:
    """Yüklenmiş bir ayı yeniden incelemeye açar.

    Kaynak, onaylanmış CSV dosyası; dosya kaybolduysa veritabanındaki kayıt.
    Onaylanınca veritabanı ve CSV güncellenir.
    """
    sheet = paths.sheet(year, month)
    if sheet.exists():
        text = sheet.read_text(encoding="utf-8-sig")
    else:
        try:
            text = export_sheet(session, year, month)
        except MonthNotFound as error:
            raise HTTPException(status_code=404, detail=str(error)) from None
    try:
        reopen_draft(paths, year, month, text)
    except DraftError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    return _view(paths, text, year, month)


@router.get("/{year}/{month}")
def get_draft(year: int, month: int, paths: PathsDep) -> DraftView:
    return _view(paths, _read(paths, year, month), year, month)


@router.put("/{year}/{month}")
def save_draft(year: int, month: int, table: DraftTable, paths: PathsDep) -> DraftView:
    """Düzeltilmiş tabloyu kaydeder ve yeniden kontrol eder."""
    _read(paths, year, month)  # taslak yoksa 404
    if (table.year, table.month) != (year, month):
        raise HTTPException(status_code=422, detail="Tablonun ayı adresle uyuşmuyor")
    text = table_to_csv(table)
    paths.draft(year, month).write_text(text, encoding="utf-8")
    return _view(paths, text, year, month)


@router.get("/{year}/{month}/image")
def get_overlay(year: int, month: int, paths: PathsDep) -> FileResponse:
    """Okuyucunun gördükleri: X'ler yeşil kutuda, uyku noktaları kırmızı dairede."""
    path = paths.overlay(year, month)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Görsel yok")
    return FileResponse(path, media_type="image/png")


@router.delete("/{year}/{month}", status_code=204)
def delete_draft(year: int, month: int, paths: PathsDep) -> None:
    """Taslağı siler (ör. fotoğraf yeniden çekildiğinde baştan üretmek için)."""
    _read(paths, year, month)
    paths.draft(year, month).unlink()
    paths.overlay(year, month).unlink(missing_ok=True)


@router.post("/{year}/{month}/accept")
def accept_draft(year: int, month: int, paths: PathsDep, session: SessionDep) -> AcceptResult:
    """Taslağı onaylar: veritabanına yükler ve elle aktarılmış aylara taşır."""
    text = _read(paths, year, month)
    check = check_draft(text, year, month)
    if not check.ready:
        raise HTTPException(status_code=422, detail=check.errors)

    report = import_sheet(session, parse_sheet_csv(text, year, month))
    session.commit()
    # Dosyalar ancak yükleme başarılı olunca taşınır.
    paths.sheets.mkdir(parents=True, exist_ok=True)
    paths.draft(year, month).replace(paths.sheet(year, month))
    paths.overlay(year, month).unlink(missing_ok=True)
    return AcceptResult(
        rows=report.rows,
        cells=report.cells,
        sleep=report.sleep,
        unresolved=[f"{row}. satır: {label}" for row, label in report.unresolved],
    )
