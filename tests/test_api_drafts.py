import numpy as np
import pytest
from fastapi.testclient import TestClient

from habitlens.api import app
from habitlens.api_drafts import get_paths
from habitlens.deps import get_session
from habitlens.seed import load_reference_file, seed_reference
from habitlens.vision.draft import DataPaths
from habitlens.vision.rectify import save_image
from tests.test_draft import make_photo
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

    assert client.get("/drafts").json() == [
        {"year": 2026, "month": 3, "status": "new"},
        {"year": 2026, "month": 4, "status": "loaded"},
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
