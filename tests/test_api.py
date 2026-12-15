import pytest
from fastapi.testclient import TestClient

from habitlens.api import app
from habitlens.deps import get_session
from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import import_sheet
from habitlens.seed import load_reference_file, seed_reference
from tests.test_views import EXAMPLE, FEBRUARY

pytestmark = pytest.mark.integration


@pytest.fixture
def client(session):
    # API normalde geliştirme veritabanına bağlanır. Testte, sonunda geri alınan
    # test oturumunu kullansın diye bağımlılığı değiştiriyoruz.
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def february(session):
    # test_views'daki örnek Şubat: 1-2 takip edildi, 3 seyahat, 4-28 henüz gelmedi
    seed_reference(session, load_reference_file(EXAMPLE))
    import_sheet(session, parse_sheet_csv(FEBRUARY, 2026, 2))


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_months_without_data(client):
    assert client.get("/months").json() == []


def test_months_list_tracking_counts(client, february):
    assert client.get("/months").json() == [
        {"year": 2026, "month": 2, "tracked_days": 2, "untracked_days": 1, "pending_days": 25}
    ]


def test_month_completion(client, february):
    response = client.get("/months/2026/2/completion")

    assert response.status_code == 200
    assert response.json() == [
        {
            "definition": "coffee",
            "name": "Coffee",
            "done": 2,
            "uncertain": 0,
            "tracked_days": 2,
            "rate_min": 1.0,
            "rate_max": 1.0,
        },
        {
            "definition": "exercise",
            "name": "Exercise",
            "done": 1,
            "uncertain": 1,
            "tracked_days": 2,
            "rate_min": 0.5,
            "rate_max": 1.0,
        },
    ]


def test_unknown_month_is_404(client):
    response = client.get("/months/2026/3/completion")

    assert response.status_code == 404
    assert response.json() == {"detail": "2026-03 yüklenmemiş"}
