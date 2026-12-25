import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from habitlens.api import app
from habitlens.api_drafts import get_paths
from habitlens.deps import get_session
from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.seed import load_reference_file, seed_reference
from habitlens.vision.draft import DataPaths
from habitlens.vision.rectify import save_image
from tests.test_draft import make_photo
from tests.test_sheet_csv import make_csv
from tests.test_views import EXAMPLE

pytestmark = pytest.mark.integration


@pytest.fixture
def paths(tmp_path):
    paths = DataPaths(tmp_path)
    paths.raw.mkdir(parents=True)
    save_image(paths.photo(2026, 3), make_photo())  # 2. satırın tek günlerinde X
    return paths


@pytest.fixture
def client(session, paths):
    seed_reference(session, load_reference_file(EXAMPLE))
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_paths] = lambda: paths
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_photos_are_listed_with_their_status(client, paths):
    save_image(paths.photo(2026, 4), make_photo())
    paths.sheets.mkdir(parents=True)
    paths.sheet(2026, 4).write_text("", encoding="utf-8")
    paths.sheet(2026, 5).write_text("", encoding="utf-8")  # fotoğrafı kaybolmuş bir ay

    assert client.get("/drafts").json() == [
        {"year": 2026, "month": 3, "status": "new", "photo": True},
        {"year": 2026, "month": 4, "status": "loaded", "photo": True},
        {"year": 2026, "month": 5, "status": "loaded", "photo": False},
    ]


def test_create_a_draft_from_the_photo(client):
    response = client.post("/drafts/2026/3")

    assert response.status_code == 201
    view = response.json()
    row_2 = view["table"]["rows"][1]
    assert row_2["label"] == "?"
    assert [d for d, c in enumerate(row_2["cells"], start=1) if c == "x"] == list(range(1, 32, 2))
    assert view["check"]["errors"]  # etiket doğrulanmadan yüklenemez
    assert client.get("/drafts").json()[0]["status"] == "draft"
    assert client.get("/drafts/2026/3/image").headers["content-type"] == "image/png"
    assert client.post("/drafts/2026/3").status_code == 409  # ikinci kez üretilmez


def test_unreadable_photo_is_422(client, paths):
    save_image(paths.photo(2026, 5), np.full((960, 1280, 3), 235, np.uint8))

    response = client.post("/drafts/2026/5")

    assert response.status_code == 422
    assert "İki tablo bulunamadı" in response.json()["detail"]


def test_review_and_accept(client, paths):
    table = client.post("/drafts/2026/3").json()["table"]

    # İnceleme: etiketi yaz, Total Points'i kağıttan gir
    table["rows"][1]["label"] = "Workout"
    table["totals"] = ["1" if day % 2 else "0" for day in range(1, 32)]
    saved = client.put("/drafts/2026/3", json=table).json()
    assert saved["check"] == {"errors": [], "warnings": []}

    response = client.post("/drafts/2026/3/accept")

    assert response.status_code == 200
    assert response.json() == {"rows": 1, "cells": 31, "sleep": 0, "unresolved": []}
    assert paths.sheet(2026, 3).exists() and not paths.draft(2026, 3).exists()
    assert client.get("/drafts/2026/3").status_code == 404
    march = client.get("/months/2026/3/completion").json()
    assert march == [
        {
            "definition": "exercise",
            "name": "Exercise",
            "done": 16,
            "uncertain": 0,
            "tracked_days": 31,
            "rate_min": 0.516,
            "rate_max": 0.516,
        }
    ]


def test_draft_with_errors_is_not_accepted(client, paths):
    client.post("/drafts/2026/3")  # etiketler doğrulanmadı

    response = client.post("/drafts/2026/3/accept")

    assert response.status_code == 422
    assert "Doğrulanmamış etiket" in response.json()["detail"][0]
    assert not paths.sheet(2026, 3).exists()


# --- Yüklenmiş bir ayı yeniden açmak ------------------------------------------

MARCH = make_csv(31, {"1,Workout": {1: "x"}, "total,": {1: "1"}})


def test_reopen_a_loaded_month_from_its_csv(client, paths):
    paths.sheets.mkdir(parents=True)
    paths.sheet(2026, 3).write_text(MARCH, encoding="utf-8")

    response = client.post("/drafts/2026/3/reopen")

    assert response.status_code == 201
    view = response.json()
    assert view["table"]["rows"][0]["label"] == "Workout"  # CSV'deki hali, okuyucununki değil
    assert view["check"]["errors"] == []
    assert view["image"] is True  # fotoğraf var: okuyucunun görseli yeniden üretildi
    assert client.get("/drafts").json()[0]["status"] == "draft"
    assert client.post("/drafts/2026/3/reopen").status_code == 409  # zaten açık

    table = view["table"]
    table["rows"][0]["cells"][1] = "x"  # düzeltme: 2. gün de yapılmış
    table["totals"][1] = "1"
    client.put("/drafts/2026/3", json=table)
    assert client.post("/drafts/2026/3/accept").status_code == 200

    assert ",x,x," in paths.sheet(2026, 3).read_text(encoding="utf-8")  # CSV güncellendi


def test_reopen_from_the_database_when_the_csv_is_lost(client, session, paths):
    import_sheet(session, parse_sheet_csv(MARCH, 2026, 3))  # sadece veritabanında
    paths.photo(2026, 3).unlink()  # fotoğrafı da yok

    view = client.post("/drafts/2026/3/reopen").json()

    assert view["table"]["rows"][0]["cells"][0] == "x"
    assert view["table"]["totals"][0] == "1"
    assert view["image"] is False


def test_reopen_unknown_month_is_404(client):
    assert client.post("/drafts/2026/6/reopen").status_code == 404


# --- Web'den fotoğraf yüklemek --------------------------------------------------


def jpeg(image) -> bytes:
    return cv2.imencode(".jpg", image)[1].tobytes()


def test_upload_a_photo_then_make_a_draft(client, paths):
    response = client.put("/drafts/2026/4/photo", content=jpeg(make_photo()))

    assert response.status_code == 200
    assert response.json() == {"year": 2026, "month": 4, "status": "new", "photo": True}
    assert paths.photo(2026, 4).exists()
    assert client.post("/drafts/2026/4").status_code == 201  # okuyucu yüklenen fotoğrafı okur


def test_upload_replaces_the_old_photo(client, paths):
    before = paths.photo(2026, 3).stat().st_size
    small = cv2.resize(make_photo(), None, fx=0.5, fy=0.5)

    assert client.put("/drafts/2026/3/photo", content=jpeg(small)).status_code == 200
    assert paths.photo(2026, 3).stat().st_size != before


def test_upload_is_refused_while_a_draft_is_open(client):
    client.post("/drafts/2026/3")

    response = client.put("/drafts/2026/3/photo", content=jpeg(make_photo()))

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("url", "content", "message"),
    [
        ("/drafts/2026/13/photo", b"", "Geçersiz ay"),
        ("/drafts/2026/4/photo", b"this is not an image", "Resim okunamadı"),
    ],
)
def test_bad_uploads_are_explained(client, url, content, message):
    response = client.put(url, content=content)

    assert response.status_code == 422
    assert message in response.json()["detail"]
