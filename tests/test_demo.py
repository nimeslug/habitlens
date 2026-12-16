import pytest
from sqlalchemy import text

from habitlens.demo import HABITS, MONTHS, demo_month, load_demo
from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import find_total_mismatches
from tests.test_views import EXAMPLE


def test_demo_months_are_valid_and_repeatable():
    for year, month in MONTHS:
        text_ = demo_month(year, month)
        sheet = parse_sheet_csv(text_, year, month)  # biçim hatası olsaydı burada patlardı

        assert demo_month(year, month) == text_  # aynı tohum, aynı veri
        assert len(sheet.rows) == len(HABITS)
        assert find_total_mismatches(sheet) == []  # toplamlar X'lerle tutarlı


def test_february_has_untracked_days():
    sheet = parse_sheet_csv(demo_month(2026, 2), 2026, 2)

    assert [d for d, day in sheet.days.items() if day.tracking == "untracked"] == [10, 11, 12, 13]


@pytest.mark.integration
def test_load_demo(session):
    reports = load_demo(session, EXAMPLE)

    assert [r.unresolved for r in reports] == [[], [], []]  # her etiket bir tanıma bağlı
    rows = session.execute(text("SELECT count(*) FROM monthly_completion")).scalar()
    assert rows == len(MONTHS) * len(HABITS)
