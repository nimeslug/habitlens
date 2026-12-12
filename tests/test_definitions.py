import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from habitlens.domain.cnf import evaluate_cnf
from habitlens.models import DefinitionTerm, Habit, ProtocolDefinition

pytestmark = pytest.mark.integration


def add_habits(session, *slugs):
    """Testler için alışkanlık oluşturur; slug -> Habit sözlüğü döndürür."""
    habits = {slug: Habit(slug=slug, name=slug.replace("_", " ").title()) for slug in slugs}
    session.add_all(habits.values())
    session.flush()
    return habits


def make_ht_coffee_care(session):
    h = add_habits(session, "herbal_tea", "coffee", "care")
    definition = ProtocolDefinition(slug="ht_coffee_care", name="(HT) Coffee Care")
    definition.terms = [
        DefinitionTerm(habit=h["herbal_tea"], clause_no=0),  # küme 0: herbal_tea VEYA coffee
        DefinitionTerm(habit=h["coffee"], clause_no=0),
        DefinitionTerm(habit=h["care"], clause_no=1),  # küme 1: care
    ]
    session.add(definition)
    session.flush()
    return definition


def test_terms_are_rebuilt_as_cnf(session):
    definition = make_ht_coffee_care(session)
    assert definition.clauses() == [{"herbal_tea", "coffee"}, {"care"}]


def test_a_stored_definition_can_be_evaluated(session):
    definition = make_ht_coffee_care(session)
    assert evaluate_cnf(definition.clauses(), {"coffee": True, "care": True}) is True


def test_threshold_definitions_share_the_same_habit(session):
    h = add_habits(session, "water")
    for slug, value in [("water_gt_1l", 1), ("water_gt_2l", 2)]:
        definition = ProtocolDefinition(slug=slug, name=slug, target_op=">", target_value=value)
        definition.terms = [DefinitionTerm(habit=h["water"], clause_no=0)]
        session.add(definition)
    session.flush()

    definitions = session.scalars(select(ProtocolDefinition)).all()
    assert [d.clauses() for d in definitions] == [[{"water"}], [{"water"}]]


def test_target_op_and_value_must_be_given_together(session):
    session.add(ProtocolDefinition(slug="water_gt", name="Water", target_op=">"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_deleting_a_definition_deletes_its_terms(session):
    definition = make_ht_coffee_care(session)
    session.delete(definition)
    session.flush()
    assert session.scalar(select(func.count()).select_from(DefinitionTerm)) == 0


def test_a_habit_used_in_a_definition_cannot_be_deleted(session):
    definition = make_ht_coffee_care(session)
    care = definition.terms[2].habit
    session.delete(care)
    with pytest.raises(IntegrityError):
        session.flush()
