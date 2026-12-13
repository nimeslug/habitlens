import pytest

from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.domain.sleep import SleepReading
from habitlens.vision.evaluate import compare_marks, compare_sleep
from habitlens.vision.marks import CellReading
from habitlens.vision.sleep_chart import SleepDot
from tests.test_sheet_csv import make_csv

# Elle aktarılmış küçük bir ay: 2 satır; 1-4. ve 6. günler takip edilmiş, 5. gün seyahat.
TRUTH = parse_sheet_csv(
    make_csv(
        28,
        {
            "1,Workout": {1: "x", 2: "x", 3: "", 4: ""},
            "2,Coffee": {1: "x", 2: "x", 3: "x", 4: "x"},
            "3,": {},  # kullanılmamış satır: karşılaştırılmaz
            "total,": {1: "2", 2: "2", 3: "1", 4: "1", 5: "?"},
            "sleep,": {1: "7", 2: "7.5", 3: "<5", 4: "<5", 6: "8"},
        },
    ),
    2026,
    2,
)


def readings(marks):
    """marks: {(satır, gün): sınıf}. Verilmeyen hücreler boş okunmuş sayılır."""
    return [
        CellReading(
            row,
            day,
            0.2 if marks.get((row, day)) == "done" else 0.0,
            marks.get((row, day), "not_done"),
        )
        for row in range(1, 13)
        for day in range(1, 29)
    ]


def test_marks_confusion_matrix():
    predicted = readings(
        {
            (1, 1): "done",
            (1, 2): "not_done",  # kaçırılan X
            (1, 3): "done",  # fazladan X
            (2, 1): "done",
            (2, 2): "done",
            (2, 3): "done",
            (2, 4): "uncertain",  # insana bırakıldı
            (3, 1): "done",  # kullanılmamış satır: sayılmaz
            (1, 5): "done",  # takip edilmeyen gün: sayılmaz
        }
    )

    result = compare_marks(TRUTH, predicted)

    # 2 satır x 5 gün: 6. günün sadece uykusu var ama o da takip edilmiş bir gün.
    assert result.total == 10
    assert result.count("done", "done") == 4
    assert result.count("done", "not_done") == 1
    assert result.count("done", "uncertain") == 1
    assert result.count("not_done", "done") == 1
    assert result.count("not_done", "not_done") == 3
    assert result.coverage == pytest.approx(9 / 10)
    assert result.accuracy == pytest.approx(7 / 9)
    assert result.precision == pytest.approx(4 / 5)
    assert result.recall == pytest.approx(4 / 6)
    assert [(e.row, e.day) for e in result.errors] == [(1, 2), (1, 3), (2, 4)]


def dot(day, hours=None, below=False):
    return SleepDot(day, 0, 0, SleepReading(hours=hours, below_chart=below))


def test_sleep_comparison():
    predicted = [
        dot(1, 7.2),  # +0.2
        dot(2, 6.5),  # -1.0: büyük hata
        dot(3, below=True),  # "<5" uyuştu
        dot(4, 5.0),  # gerçek "<5", okunan 5 saat
        # 6. gün kaçırıldı
        dot(7, 8.0),  # kağıtta yok: fazladan
    ]

    result = compare_sleep(TRUTH, predicted)

    assert result.differences == pytest.approx([0.2, -1.0])
    assert result.mae == pytest.approx(0.6)
    assert result.bias == pytest.approx(-0.4)
    assert result.close_enough == pytest.approx(0.5)
    assert (result.both_below, result.below_mismatch) == (1, 1)
    assert (result.missed, result.extra) == (1, 1)
    assert [e.day for e in result.errors] == [2, 4, 6, 7]
