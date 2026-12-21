from pathlib import Path

import pytest

from habitlens.agent.evaluate import Case, contains, grade, load_cases, looks_turkish, run_eval
from habitlens.agent.llm import Reply, ToolCall
from habitlens.agent.loop import Answer, Step
from habitlens.agent.tools import TOOLS
from habitlens.demo import load_demo
from tests.test_agent_loop import FakeModel
from tests.test_views import EXAMPLE


def test_numbers_match_only_as_whole_numbers():
    assert contains("Şubat'ta 4 gün takip edilmedi.", "4")
    assert not contains("24 gün takip edildi.", "4")
    assert not contains("2026 yılında", "4")
    assert not contains("%4,5", "4")
    assert contains("Coffee: 26/31 gün", "26")
    assert contains("ortalama 7,23 saat", "7,23")


def test_text_matching_ignores_case():
    assert contains("en çok COFFEE yaptın", "Coffee")
    assert contains("(HT) Coffee Care alışkanlığı", "(HT) Coffee Care")


def test_turkish_detection():
    assert looks_turkish("Mart'ta en çok Coffee alışkanlığını yaptın.")
    assert looks_turkish("Ocak 2026'da ortalamada 7,23 saat uyudunuz.")  # Türkçe harf yok
    assert not looks_turkish("The habits you did most after short nights were Coffee.")


CASE = Case(
    id="top_habit",
    question="Mart'ta en çok hangi alışkanlığı yaptım?",
    tools=[["month_completion"]],
    include=[["Coffee"], ["26"]],
)


def test_a_correct_answer_passes():
    answer = Answer("Mart'ta en çok Coffee yaptın: 26 gün.", [Step("month_completion", {}, "")])

    assert grade(CASE, answer).passed


def test_failures_are_explained():
    answer = Answer(
        "The most common habit was Coffee.",
        [Step("month_completion", {}, "Error: ...", error=True)],
    )

    failures = grade(CASE, answer).failures

    assert failures == [
        "araç çağrılmadı: month_completion",  # hatalı çağrı sayılmaz
        "cevapta yok: 26",
        "cevap Türkçe değil",
    ]


def test_the_case_file_is_valid():
    cases = load_cases(Path(__file__).resolve().parents[1] / "evals" / "agent_cases.yaml")

    assert len({c.id for c in cases}) == len(cases)
    for case in cases:
        for group in case.tools:
            assert set(group) <= set(TOOLS), case.id


@pytest.mark.integration
def test_run_eval_end_to_end(session):
    load_demo(session, EXAMPLE)
    session.flush()
    model = FakeModel(
        Reply("", [ToolCall("month_completion", {"year": 2026, "month": 3})]),
        Reply("Mart'ta en çok Coffee yaptın: 26 gün."),
    )

    results = run_eval([CASE], model, session.connection())

    assert [(r.case, r.passed) for r in results] == [("top_habit", True)]
    assert results[0].steps == [
        {"tool": "month_completion", "arguments": {"year": 2026, "month": 3}}
    ]
