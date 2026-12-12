from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from habitlens.models import Habit, ProtocolDefinition
from habitlens.seed import ReferenceData, load_reference_file, seed_reference

pytestmark = pytest.mark.integration

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "habits.example.yaml"


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_example_file_is_valid():
    data = load_reference_file(EXAMPLE)
    assert len(data.habits) == 8
    assert len(data.definitions) == 9


def test_seed_creates_habits_and_definitions(session):
    report = seed_reference(session, load_reference_file(EXAMPLE))
    assert report.created == 8 + 9
    assert count(session, Habit) == 8
    assert count(session, ProtocolDefinition) == 9


def test_seed_is_idempotent(session):
    data = load_reference_file(EXAMPLE)
    seed_reference(session, data)
    second = seed_reference(session, data)

    assert (second.created, second.updated, second.unchanged) == (0, 0, 17)
    assert count(session, Habit) == 8


def test_seed_updates_changed_definitions(session):
    data = load_reference_file(EXAMPLE)
    seed_reference(session, data)

    water = next(d for d in data.definitions if d.slug == "water_gt_2l")
    water.target = (">", 2.5)
    report = seed_reference(session, data)

    assert report.updated == 1
    stored = session.scalar(
        select(ProtocolDefinition).where(ProtocolDefinition.slug == "water_gt_2l")
    )
    assert stored.target_value == 2.5


def test_seeded_definition_keeps_its_cnf(session):
    seed_reference(session, load_reference_file(EXAMPLE))
    ht = session.scalar(
        select(ProtocolDefinition).where(ProtocolDefinition.slug == "ht_coffee_care")
    )
    assert ht.clauses() == [{"herbal_tea", "coffee"}, {"care"}]


def test_unknown_habit_in_terms_is_rejected():
    with pytest.raises(ValidationError, match="bilinmeyen bir alışkanlık"):
        ReferenceData.model_validate(
            {
                "habits": [{"slug": "coffee", "name": "Coffee"}],
                "definitions": [{"slug": "tea", "name": "Tea", "terms": [["green_tea"]]}],
            }
        )
