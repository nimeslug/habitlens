import math
import re
import zlib

import pytest
from sqlalchemy import func, select

from habitlens.demo import load_demo
from habitlens.models import EMBEDDING_DIM, Document
from habitlens.rag import collect_sources, index, search
from tests.test_views import EXAMPLE

pytestmark = pytest.mark.integration


class FakeEmbedder:
    """Kelime torbası: her kelime vektörde bir boyutu açar. Ortak kelimesi olan metinler
    birbirine yakın düşer. Gerçek modelin anlam anlayışı yok ama testler için yeterli:
    hızlı, Ollama'sız ve her seferinde aynı sonuç."""

    model = "fake"

    def embed(self, texts):
        vectors = []
        for text_ in texts:
            vector = [0.0] * EMBEDDING_DIM
            for word in re.findall(r"\w+", text_.lower()):
                vector[zlib.crc32(word.encode()) % EMBEDDING_DIM] += 1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            vectors.append([v / norm for v in vector])
        return vectors


@pytest.fixture
def demo(session):
    load_demo(session, EXAMPLE)  # 3 ay, notları: "Rest is part of the plan." ...
    session.flush()
    return session


def test_sources_are_month_notes_and_habit_definitions(demo):
    sources = collect_sources(demo)

    notes = {s.ref: s.text for s in sources if s.kind == "note"}
    assert notes == {
        "2026-01": "Rest is part of the plan.",
        "2026-02": "Consistency over intensity.",
        "2026-03": "Small steps every day.",
    }
    habits = {s.ref: s.text for s in sources if s.kind == "habit"}
    assert habits["exercise"] == "Exercise (workout)"  # kağıttaki yazımlar da aranabilir
    assert habits["coffee"] == "Coffee"


def test_index_is_repeatable(demo):
    first = index(demo, FakeEmbedder())
    second = index(demo, FakeEmbedder())  # baştan üretir, çoğaltmaz

    assert first == second == demo.scalar(select(func.count()).select_from(Document))


def test_search_finds_the_closest_note(demo):
    index(demo, FakeEmbedder())

    results = search(demo.connection(), FakeEmbedder(), "a plan to rest", kind="note")

    assert results[0]["ref"] == "2026-01"
    assert results[0]["similarity"] > results[1]["similarity"]


def test_search_habits_by_their_spellings(demo):
    index(demo, FakeEmbedder())

    results = search(demo.connection(), FakeEmbedder(), "workout", kind="habit", limit=1)

    assert results == [{"ref": "exercise", "text": "Exercise (workout)", "similarity": 0.707}]
