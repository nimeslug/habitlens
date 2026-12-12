from habitlens.domain.layout import month_layout


def test_february_2026_has_28_days():
    assert month_layout(2026, 2).n_days == 28


def test_february_2026_header_starts_on_sunday_and_closes_extra_columns():
    header = month_layout(2026, 2).expected_header()
    assert len(header) == 31
    assert header[:3] == ["Su", "M", "T"]
    assert header[28:] == ["-", "-", "-"]


def test_december_2026_uses_all_31_columns():
    assert "-" not in month_layout(2026, 12).expected_header()


def test_leap_year_february_has_29_days():
    assert month_layout(2028, 2).n_days == 29
