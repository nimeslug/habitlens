import pytest

from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.export_sheet import MonthNotFound, export_sheet
from habitlens.import_sheet import import_sheet
from tests.test_sheet_csv import make_csv

pytestmark = pytest.mark.integration

# Her durumdan bir örnek: X, boş, ?, toplam, 0 toplam, takip edilmeyen gün, uyku, "<5", not
FEBRUARY = make_csv(
    28,
    {
        "1,Workout": {1: "x", 2: "?", 4: "x"},
        "2,Coffee+Care": {1: "x", 5: "x"},
        "3,": {},  # kullanılmamış satır
        "total,": {1: "2", 2: "0", 3: "?", 4: "1"},
        "sleep,": {1: "7.5", 2: "<5", 5: "8"},
        "note,Discipline. Never give up.": {},
    },
)


def test_export_is_the_inverse_of_import(session):
    original = parse_sheet_csv(FEBRUARY, 2026, 2)
    import_sheet(session, original)

    exported = export_sheet(session, 2026, 2)

    assert parse_sheet_csv(exported, 2026, 2) == original


def test_unknown_month(session):
    with pytest.raises(MonthNotFound):
        export_sheet(session, 2026, 3)
