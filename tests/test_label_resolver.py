from pathlib import Path

import pytest
from pydantic import ValidationError

from habitlens.label_resolver import resolve_label
from habitlens.seed import ReferenceData, load_reference_file, seed_reference

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"


@pytest.fixture
def seeded(session):
    seed_reference(session, load_reference_file(EXAMPLE))
    return session


@pytest.mark.parametrize(
    ("raw", "slug"),
    [
        ("Exercise", "exercise"),  # tanımın adı kendiliğinden bir yazım
        ("Workout", "exercise"),  # YAML'daki ek yazım
        ("  exercise*) ", "exercise"),  # normalleştirme sayesinde
        ("Under 5 hours of ST", "screen_lt_5h"),
        ("Under 5hrs of Screen Time", "screen_lt_5h"),
        ("(HT) Coffee + Care", None),  # "+" ile yazım kayıtlı değil
    ],
)
def test_resolve_known_and_unknown_labels(seeded, raw, slug):
    result = resolve_label(seeded, raw)
    found = result.definition.slug if result.definition else None
    assert found == slug


def test_unknown_label_gets_ranked_candidates(seeded):
    result = resolve_label(seeded, "Exersize")
    assert result.definition is None
    assert result.candidates[0][0] == "exercise"


def test_same_alias_cannot_belong_to_two_definitions():
    with pytest.raises(ValidationError, match="iki tanımda birden"):
        ReferenceData.model_validate(
            {
                "habits": [{"slug": "a", "name": "A"}, {"slug": "b", "name": "B"}],
                "definitions": [
                    {"slug": "a", "name": "A", "terms": [["a"]], "aliases": ["Same"]},
                    {"slug": "b", "name": "B", "terms": [["b"]], "aliases": ["same*)"]},
                ],
            }
        )
