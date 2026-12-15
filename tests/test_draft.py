import numpy as np
import pytest

from habitlens.domain.sheet_csv import SheetFormatError, parse_sheet_csv
from habitlens.domain.sleep import SleepReading
from habitlens.vision.draft import (
    DataPaths,
    DraftError,
    DraftRow,
    build_draft,
    check_draft,
    create_draft,
    previous_labels,
    round_to_half,
    table_from_csv,
    table_to_csv,
)
from habitlens.vision.marks import CellReading
from habitlens.vision.rectify import save_image
from habitlens.vision.sleep_chart import SleepDot
from tests.test_grid import make_dashboard, make_sleep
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


# --- Tablo biçimi, kontrol ve fotoğraftan taslak ------------------------------


def test_table_round_trip_keeps_unverified_labels():
    text = build_draft(2026, 2, [reading(1, 1, "done")], [], labels={1: "Workout"})

    table = table_from_csv(text, 2026, 2)

    assert table.rows[0] == DraftRow(1, "?Workout", ["x"] + [""] * 27)
    assert len(table.rows) == 12  # kullanılmayan satırlar da tabloda (boş)
    assert table_to_csv(table) == text


def test_check_separates_errors_from_warnings():
    unverified = make_csv(28, {"1,?Workout": {1: "x"}})
    assert check_draft(unverified, 2026, 2).errors  # yüklenemez

    paper_disagrees = make_csv(28, {"1,Workout": {1: "x", 2: "?"}, "total,": {1: "2"}})
    result = check_draft(paper_disagrees, 2026, 2)

    assert result.ready  # yüklenebilir, ama kağıda bakılmalı:
    assert result.warnings == [
        "1. satır (Workout), 2. gün belirsiz",
        "1. gün: kağıtta toplam 2, taslakta 1 X",
        "Toplamı yazılmamış günler: [2]",
    ]


def make_photo():
    """Sentetik bir form fotoğrafı: test_grid'deki tablolar bir sayfaya yerleştirilmiş."""
    page = np.full((960, 1280, 3), 235, np.uint8)
    page[100:620, 40:1240] = make_dashboard()  # 2. satırın tek günlerinde X var
    page[660:895, 30:1250] = make_sleep()
    return page


def test_create_draft_from_a_photo(tmp_path):
    paths = DataPaths(tmp_path)
    paths.raw.mkdir(parents=True)
    save_image(paths.photo(2026, 3), make_photo())

    create_draft(paths, 2026, 3)

    table = table_from_csv(paths.draft(2026, 3).read_text(encoding="utf-8"), 2026, 3)
    row_2 = table.rows[1]
    assert row_2.label == "?"  # X'i var ama etiketi önerilemiyor
    assert [day for day, c in enumerate(row_2.cells, start=1) if c == "x"] == list(range(1, 32, 2))
    assert paths.overlay(2026, 3).exists()
    with pytest.raises(DraftError, match="zaten var"):
        create_draft(paths, 2026, 3)
