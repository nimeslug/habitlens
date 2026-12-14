import pytest

from habitlens.domain.sheet_csv import SheetFormatError, parse_sheet_csv
from habitlens.domain.sleep import SleepReading
from habitlens.vision.draft import build_draft, previous_labels, round_to_half
from habitlens.vision.marks import CellReading
from habitlens.vision.sleep_chart import SleepDot
from tests.test_sheet_csv import make_csv


@pytest.mark.parametrize(
    ("hours", "rounded"), [(7.9, 8.0), (7.3, 7.5), (7.2, 7.0), (5.1, 5.0), (9.8, 10.0)]
)
def test_round_to_half(hours, rounded):
    assert round_to_half(hours) == rounded


def reading(row, day, mark):
    return CellReading(row, day, 0.0, mark)


def test_draft_labels_must_be_verified_before_it_is_a_valid_sheet():
    readings = [
        reading(1, 1, "done"),
        reading(1, 2, "uncertain"),
        reading(2, 1, "done"),  # 2. satırın etiketi önerilemiyor
        reading(3, 1, "not_done"),
    ]
    dots = [
        SleepDot(1, 0, 0, SleepReading(hours=7.9)),
        SleepDot(2, 0, 0, SleepReading(hours=None, below_chart=True)),
    ]
    text = build_draft(2026, 2, readings, dots, labels={1: "Workout", 3: "Reading"})

    # Önerilen etiketler "?" ile başlıyor; kontrol edilmeden okunamaz.
    with pytest.raises(SheetFormatError, match="satır 1, 2, 3"):
        parse_sheet_csv(text, 2026, 2)

    # İnceleyen kişi etiketleri kağıtla karşılaştırıp onaylar.
    verified = (
        text.replace("\n1,?Workout,", "\n1,Workout,")
        .replace("\n2,?,", "\n2,Coffee,")
        .replace("\n3,?Reading,", "\n3,Reading,")
    )
    sheet = parse_sheet_csv(verified, 2026, 2)  # artık elle aktarımla aynı biçimde

    labels = {row.row_number: row.label for row in sheet.rows}
    assert labels == {1: "Workout", 2: "Coffee", 3: "Reading"}
    workout = sheet.rows[0]
    assert (workout.marks[1], workout.marks[2]) == ("done", "uncertain")
    assert sheet.sleep == {1: SleepReading(hours=8.0), 2: SleepReading(None, below_chart=True)}
    assert all(day.written_total is None for day in sheet.days.values())


def test_previous_labels_come_from_the_closest_earlier_month(tmp_path):
    (tmp_path / "2026-02.csv").write_text(make_csv(28, {"1,Workout": {}}), encoding="utf-8")
    (tmp_path / "2026-07.csv").write_text(make_csv(31, {"1,Exercise": {}}), encoding="utf-8")
    (tmp_path / "2026-11.csv").write_text(make_csv(30, {"1,Run": {}}), encoding="utf-8")

    assert previous_labels(tmp_path, 2026, 8) == ("2026-07", {1: "Exercise"})
    assert previous_labels(tmp_path, 2026, 3) == ("2026-02", {1: "Workout"})
    assert previous_labels(tmp_path, 2026, 1) == (None, {})
