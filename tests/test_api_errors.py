import pytest
from fastapi.testclient import TestClient

from habitlens.api import app
from habitlens.api_errors import private_dir
from habitlens.vision.rectify import save_image
from tests.test_grid import make_dashboard, make_sleep
from tests.test_sheet_csv import make_csv

ODD = {d: "x" for d in range(1, 32, 2)}  # fotoğrafta 2. satırın tek günlerinde X var


@pytest.fixture
def private(tmp_path):
    (tmp_path / "sheets").mkdir()
    (tmp_path / "rectified").mkdir()
    truth = {**ODD, 2: "x"}  # 2. gün: kağıtta X var ama fotoğrafta yok -> kaçırılan X
    del truth[1]  # 1. gün: fotoğrafta X var ama doğru cevapta yok -> fazladan X
    csv = make_csv(
        31,
        {
            "1,Workout": {},
            "2,Coffee": truth,
            "total,": {d: "1" for d in range(1, 32)},
            "sleep,": {1: "7"},  # fotoğrafta uyku noktası yok -> kaçırılan
        },
    )
    (tmp_path / "sheets" / "2026-01.csv").write_text(csv, encoding="utf-8")
    (tmp_path / "sheets" / "2026-02.csv").write_text(csv, encoding="utf-8")  # fotoğrafı yok
    save_image(tmp_path / "rectified" / "2026-01_dashboard.png", make_dashboard())
    save_image(tmp_path / "rectified" / "2026-01_sleep.png", make_sleep())
    return tmp_path


@pytest.fixture
def client(private):
    app.dependency_overrides[private_dir] = lambda: private
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_reader_report_lists_the_misread_cells(client):
    report = client.get("/errors/reader").json()

    [month] = report["months"]
    assert month["month"] == "2026-01"
    assert month["cells"] == 2 * 31
    errors = {(e["label"], e["day"], e["truth"], e["predicted"]) for e in month["errors"]}
    assert errors == {("Coffee", 1, "not_done", "done"), ("Coffee", 2, "done", "not_done")}
    assert month["sleep_missed"] == 1
    assert report["total"]["cells"] == month["cells"]
    assert report["skipped"] == ["2026-02: düzleştirilmiş fotoğraf yok"]


def test_every_cell_ink_is_returned_for_the_threshold_chart(client):
    report = client.get("/errors/reader").json()

    assert len(report["inks"]) == 62
    assert (report["not_done_below"], report["done_from"]) == (0.03, 0.08)
    done = [c["ink"] for c in report["inks"] if c["predicted"] == "done"]
    assert min(done) >= report["done_from"]


def test_a_cell_image_can_be_fetched(client):
    response = client.get("/errors/reader/2026-01/cells/2/1")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:4] == b"\x89PNG"


@pytest.mark.parametrize(
    ("url", "status"),
    [
        ("/errors/reader/2026-03/cells/2/1", 404),  # fotoğraf yok
        ("/errors/reader/2026-1/cells/2/1", 422),  # ay YYYY-MM değil
        ("/errors/reader/..%2Fsecret/cells/2/1", 404),  # yol dışına çıkma: rota bile eşleşmez
        ("/errors/reader/2026-01/cells/13/1", 422),
        ("/errors/reader/2026-01/cells/2/32", 422),
    ],
)
def test_bad_cell_requests(client, url, status):
    assert client.get(url).status_code == status


def test_nothing_to_evaluate(tmp_path):
    app.dependency_overrides[private_dir] = lambda: tmp_path
    try:
        report = TestClient(app).get("/errors/reader").json()
    finally:
        app.dependency_overrides.clear()
    assert report["months"] == [] and report["total"] is None
