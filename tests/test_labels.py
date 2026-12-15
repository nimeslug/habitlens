import pytest

from habitlens.domain.labels import normalize_label


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Exercise", "exercise"),
        ("  Exercise*) ", "exercise"),  # işaret ve kenar boşlukları
        ("Under 5 hours of ST", "under 5hrs of st"),  # hours -> hrs
        ("Under 6 hrs of Screen Time", "under 6hrs of screen time"),  # "6 hrs" -> "6hrs"
        ("Under 6hrs of ScreenT.", "under 6hrs of screent"),  # sondaki nokta
        ("Over 2.5 liters of water", "over 2.5 l of water"),  # liters -> l
        ("Over 1 liter of Water", "over 1 l of water"),  # tekil liter
        ("Over 2.5liters of water", "over 2.5 l of water"),  # bitişik yazım
        ("(HT) Coffee Care*)", "(ht) coffee care"),
        ("(HT) Coffee + Care", "(ht) coffee+care"),  # + çevresindeki boşluklar
        ("Reading Book / STH", "reading book/sth"),  # / çevresindeki boşluklar
        ("Project (Software)", "project (software)"),  # anlamlı parantez korunur
    ],
)
def test_normalize_label(raw, expected):
    assert normalize_label(raw) == expected


def test_different_spellings_of_the_same_label_become_equal():
    spellings = [
        "Over 2 liters of water",
        "over 2  Liters of Water",
        "Over 2 litres of water*)",
        "Over 2liters of water",
    ]
    assert len({normalize_label(s) for s in spellings}) == 1
