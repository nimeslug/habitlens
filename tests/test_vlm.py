import cv2
import numpy as np
import pytest
from ollama import ChatResponse, Message

from habitlens.vision.grid import dashboard_grid
from habitlens.vision.vlm import CROP_MARGIN, SCALE, VlmMarkReader, cell_png, parse_answer
from tests.test_grid import make_dashboard  # 2. satırın tek günlerinde X


@pytest.mark.parametrize(
    ("text", "mark"),
    [
        ("X", "done"),
        ("x.", "done"),
        (" EMPTY\n", "not_done"),
        ("UNSURE", "uncertain"),
        ("Yes, there is an X", "uncertain"),  # beklenmeyen cevap tahmin edilmez
        ("", "uncertain"),
    ],
)
def test_parse_answer(text, mark):
    assert parse_answer(text) == mark


def test_cell_is_cropped_and_enlarged():
    image = make_dashboard()
    box = dashboard_grid(image).cell(2, 1)

    cell = cv2.imdecode(np.frombuffer(cell_png(image, box), np.uint8), cv2.IMREAD_COLOR)

    assert cell.shape[0] == (box.y1 - box.y0 - 2 * CROP_MARGIN) * SCALE
    assert cell.shape[1] == (box.x1 - box.x0 - 2 * CROP_MARGIN) * SCALE


class InkClient:
    """Sahte VLM: resimde koyu piksel varsa "X" der. Gelen istekleri kaydeder."""

    def __init__(self):
        self.requests = []

    def chat(self, **request):
        self.requests.append(request)
        png = request["messages"][0]["images"][0]
        cell = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        answer = "X" if (cell < 100).mean() > 0.02 else "EMPTY"
        return ChatResponse(message=Message(role="assistant", content=answer))


def test_vlm_reader_asks_once_per_cell():
    image = make_dashboard()
    client = InkClient()

    readings = VlmMarkReader(client, "qwen3.5:4b").read(image, dashboard_grid(image), n_days=31)

    assert len(readings) == len(client.requests) == 12 * 31
    done = {(r.row, r.day) for r in readings if r.mark == "done"}
    assert done == {(2, day) for day in range(1, 32, 2)}
    assert client.requests[0]["options"]["temperature"] == 0  # tekrarlanabilir
    assert client.requests[0]["think"] is False


def test_only_the_first_rows_can_be_read():
    image = make_dashboard()

    readings = VlmMarkReader(InkClient(), "m").read(image, dashboard_grid(image), 28, rows=3)

    assert len(readings) == 3 * 28
