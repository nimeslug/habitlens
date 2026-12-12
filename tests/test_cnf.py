import pytest

from habitlens.domain.cnf import derive_habit_status, evaluate_cnf, tri_and, tri_or

T, F, U = True, False, None  # U = unknown (bilinmiyor)

# Gerçek tanımlar
HT_COFFEE_CARE = [{"herbal_tea", "coffee"}, {"care"}]  # (bitki çayı VEYA kahve) VE care
COFFEE_MEDITATE = [{"coffee"}, {"meditation"}]  # Ağustos
CARE_JOURNAL = [{"care"}, {"journaling"}]  # Ağustos
READING_BOOK_OR_STH = [{"reading_book", "reading_other"}]  # Kasım-Aralık


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([T, F], T),
        ([T, U], T),  # biri doğruysa gerisi önemli değil
        ([F, U], U),  # bilinmeyen doğru olabilir
        ([F, F], F),
    ],
)
def test_tri_or(values, expected):
    assert tri_or(values) is expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([T, T], T),
        ([F, U], F),  # biri yanlışsa gerisi önemli değil
        ([T, U], U),  # bilinmeyen yanlış olabilir
        ([T, F], F),
    ],
)
def test_tri_and(values, expected):
    assert tri_and(values) is expected


def test_july_1_coffee_and_care_satisfies_ht_coffee_care():
    assert evaluate_cnf(HT_COFFEE_CARE, {"coffee": T, "care": T}) is T


def test_july_4_care_missing_fails_ht_coffee_care():
    assert evaluate_cnf(HT_COFFEE_CARE, {"coffee": T, "care": F}) is F


def test_no_coffee_is_unknown_because_herbal_tea_was_not_recorded():
    # Temmuz'da bitki çayı ayrıca kaydedilmiyordu; içilmiş olabilir.
    assert evaluate_cnf(HT_COFFEE_CARE, {"coffee": F, "care": T}) is U


def test_done_and_composite_reveals_its_parts():
    status = derive_habit_status([(COFFEE_MEDITATE, T)])
    assert status == {"coffee": T, "meditation": T}


def test_not_done_composite_reveals_nothing():
    assert derive_habit_status([(CARE_JOURNAL, F)]) == {}


def test_done_or_definition_reveals_nothing():
    assert derive_habit_status([(READING_BOOK_OR_STH, T)]) == {}


def test_august_2_both_composites_done_backcasts_ht_coffee_care():
    status = derive_habit_status([(COFFEE_MEDITATE, T), (CARE_JOURNAL, T)])
    assert evaluate_cnf(HT_COFFEE_CARE, status) is T


def test_august_1_care_unknown_backcasts_as_unknown():
    status = derive_habit_status([(COFFEE_MEDITATE, T), (CARE_JOURNAL, F)])
    assert evaluate_cnf(HT_COFFEE_CARE, status) is U
