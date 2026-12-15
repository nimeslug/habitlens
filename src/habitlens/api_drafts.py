"""Taslak inceleme API'si: fotoğraftan taslak üret, düzelt, kontrol et, yükle.

Komut satırındaki `python -m habitlens.vision.draft` ile aynı işlemler; inceleme
arayüzü (web/) bunları kullanır.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from habitlens.config import get_settings
from habitlens.deps import SessionDep
from habitlens.domain.sheet_csv import SheetFormatError, month_from_filename, parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.vision.draft import (
    DataPaths,
    DraftCheck,
    DraftError,
    DraftTable,
    check_draft,
    create_draft,
    table_from_csv,
    table_to_csv,
)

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


@dataclass
class DraftView:
    table: DraftTable
    check: DraftCheck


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


def _view(text: str, year: int, month: int) -> DraftView:
    return DraftView(table_from_csv(text, year, month), check_draft(text, year, month))


@router.get("")
def list_photos(paths: PathsDep) -> list[PhotoStatus]:
    """Fotoğrafı olan aylar ve her birinin inceleme durumu."""
    result = []
    for photo in sorted(paths.raw.glob("*.jpg")):
        try:
            year, month = month_from_filename(photo)
        except SheetFormatError:
            continue  # YYYY-MM.jpg biçiminde olmayan dosyalar
        if paths.sheet(year, month).exists():
            status = "loaded"
        elif paths.draft(year, month).exists():
            status = "draft"
        else:
            status = "new"
        result.append(PhotoStatus(year, month, status))
    return result


@router.post("/{year}/{month}", status_code=201)
def make_draft(year: int, month: int, paths: PathsDep) -> DraftView:
    """Fotoğrafı okuyup taslak üretir."""
    try:
        create_draft(paths, year, month)
    except DraftError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError as error:  # RectifyError, GridError: fotoğraf okunamadı
        raise HTTPException(status_code=422, detail=str(error)) from None
    return _view(_read(paths, year, month), year, month)


@router.get("/{year}/{month}")
def get_draft(year: int, month: int, paths: PathsDep) -> DraftView:
    return _view(_read(paths, year, month), year, month)


@router.put("/{year}/{month}")
def save_draft(year: int, month: int, table: DraftTable, paths: PathsDep) -> DraftView:
    """Düzeltilmiş tabloyu kaydeder ve yeniden kontrol eder."""
    _read(paths, year, month)  # taslak yoksa 404
    if (table.year, table.month) != (year, month):
        raise HTTPException(status_code=422, detail="Tablonun ayı adresle uyuşmuyor")
    text = table_to_csv(table)
    paths.draft(year, month).write_text(text, encoding="utf-8")
    return _view(text, year, month)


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
