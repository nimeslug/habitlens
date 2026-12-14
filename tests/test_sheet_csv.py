from pathlib import Path

import pytest

from habitlens.domain.sheet_csv import (
    SheetFormatError,
    TotalMismatch,
    find_total_mismatches,
    make_template,
    month_from_filename,
    parse_sheet_csv,
)
from habitlens.domain.sleep import SleepReading


def make_csv(n_days, rows, delimiter=","):
    """Test için CSV metni üretir. rows: {"1,Workout": {1: "x"}, "total,": {1: "1"}, ...}"""
    header = ["row", "label", *(str(d) for d in range(1, n_days + 1))]
    lines = [delimiter.join(header)]
    for start, values in rows.items():
        cells = [values.get(d, "") for d in range(1, n_days + 1)]
        lines.append(delimiter.join([*start.split(","), *cells]))
    return "\n".join(lines) + "\n"


FEBRUARY = make_csv(
    28,
    {
        "1,Workout": {1: "x", 2: "?"},
        "2,Coffee": {1: "X", 2: "x"},
        "3,": {},  # kağıtta kullanılmamış satır
        "total,": {1: "2", 3: "?"},
        "sleep,": {1: "7.5", 2: "<5"},
    },
)


def test_parse_rows_and_marks():
    sheet = parse_sheet_csv(FEBRUARY, 2026, 2)
    assert [(r.row_number, r.label) for r in sheet.rows] == [(1, "Workout"), (2, "Coffee")]
    workout = sheet.rows[0]
    assert workout.marks[1] == "done"
    assert workout.marks[2] == "uncertain"
    assert sheet.rows[1].marks[1] == "done"  # büyük X de kabul


def test_day_tracking_is_inferred():
    days = parse_sheet_csv(FEBRUARY, 2026, 2).days
    assert (days[1].tracking, days[1].written_total) == ("tracked", 2)
    assert days[2].tracking == "tracked"  # işaret var, toplam yazılmamış
    assert days[3].tracking == "untracked"  # toplamda "?"
    assert days[4].tracking == "pending"  # hiçbir bilgi yok


def test_cells_are_only_kept_for_tracked_days():
    workout = parse_sheet_csv(FEBRUARY, 2026, 2).rows[0]
    assert sorted(workout.marks) == [1, 2]


def test_sleep_values():
    sleep = parse_sheet_csv(FEBRUARY, 2026, 2).sleep
    assert sleep == {1: SleepReading(hours=7.5), 2: SleepReading(hours=None, below_chart=True)}


def test_turkish_excel_file_with_semicolons_and_bom():
    text = "\ufeff" + make_csv(28, {"1,Workout": {1: "x"}, "sleep,": {1: "7,5"}}, delimiter=";")
    sheet = parse_sheet_csv(text, 2026, 2)
    assert sheet.rows[0].marks[1] == "done"
    assert sheet.sleep[1].hours == 7.5


def test_header_must_match_the_number_of_days():
    with pytest.raises(SheetFormatError, match="28 gün"):
        parse_sheet_csv(make_csv(31, {}), 2026, 2)


def test_unknown_symbol_reports_where_it_is():
    text = make_csv(28, {"1,Workout": {5: "v"}})
    with pytest.raises(SheetFormatError, match=r"1\. satır \(Workout\), 5\. gün"):
        parse_sheet_csv(text, 2026, 2)


def test_unverified_labels_are_rejected_all_at_once():
    text = make_csv(28, {"1,?Workout": {1: "x"}, "2,Coffee": {}, "3,?": {2: "x"}})
    with pytest.raises(SheetFormatError, match=r"Doğrulanmamış etiket, satır 1, 3"):
        parse_sheet_csv(text, 2026, 2)


def test_untracked_day_cannot_have_marks():
    text = make_csv(28, {"1,Workout": {3: "x"}, "total,": {3: "?"}})
    with pytest.raises(SheetFormatError, match="takip edilmemiş"):
        parse_sheet_csv(text, 2026, 2)


def test_month_comes_from_the_file_name():
    assert month_from_filename(Path("data/private/sheets/2026-02.csv")) == (2026, 2)
    with pytest.raises(SheetFormatError):
        month_from_filename(Path("subat.csv"))


def test_total_points_mismatch_is_found():
    text = make_csv(
        28, {"1,Workout": {1: "x", 2: "x"}, "2,Coffee": {1: "x"}, "total,": {1: "2", 2: "3"}}
    )
    assert find_total_mismatches(parse_sheet_csv(text, 2026, 2)) == [
        TotalMismatch(day=2, written=3, done=1, uncertain=0)
    ]


def test_uncertain_cells_can_explain_the_total():
    # 1 kesin X + 1 emin değil: toplam 1 de 2 de olabilir
    text = make_csv(28, {"1,Workout": {1: "x"}, "2,Coffee": {1: "?"}, "total,": {1: "2"}})
    assert find_total_mismatches(parse_sheet_csv(text, 2026, 2)) == []


def test_template_is_a_valid_empty_sheet():
    sheet = parse_sheet_csv(make_template(2026, 2), 2026, 2)
    assert sheet.rows == []
    assert {day.tracking for day in sheet.days.values()} == {"pending"}
