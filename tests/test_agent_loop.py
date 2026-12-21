import datetime as dt
import json

import pytest
from ollama import ChatResponse, Message

from habitlens.agent.llm import OllamaModel, Reply, ToolCall
from habitlens.agent.loop import ask, compact, tool_specs
from habitlens.agent.tools import TOOLS
from habitlens.demo import load_demo
from tests.test_rag import FakeEmbedder
from tests.test_views import EXAMPLE


class FakeModel:
    """Önceden yazılmış cevapları sırayla veren sahte model. Gelen mesajları kaydeder."""

    def __init__(self, *replies: Reply):
        self.replies = list(replies)
        self.seen: list[list[dict]] = []

    def chat(self, messages, tools):
        self.seen.append(list(messages))
        return self.replies.pop(0)


@pytest.fixture
def connection(session):
    load_demo(session, EXAMPLE)
    session.flush()
    return session.connection()


def test_compact_lists_columns_once():
    rows = [{"habit": "coffee", "rate": 0.9}, {"habit": "exercise", "rate": 0.4}]

    assert compact(rows) == (
        '{"columns":["habit","rate"],"rows":[["coffee",0.9],["exercise",0.4]]}'
    )
    assert compact([]) == '{"columns":[],"rows":[]}'


def test_tool_specs_cover_every_tool():
    with_search = [s["function"]["name"] for s in tool_specs(FakeEmbedder())]
    without = [s["function"]["name"] for s in tool_specs()]

    assert with_search == list(TOOLS)
    assert without == [name for name in TOOLS if name not in {"search_notes", "find_habits"}]
    assert all(s["type"] == "function" for s in tool_specs())


@pytest.mark.integration
def test_a_tool_call_then_an_answer(connection):
    model = FakeModel(
        Reply("", [ToolCall("month_completion", {"year": 2026, "month": 3})]),
        Reply("Mart'ta en sık Coffee yapıldı: 26/31 gün."),
    )

    answer = ask("Mart'ta en çok ne yaptım?", model, connection, today=dt.date(2026, 4, 1))

    assert answer.text == "Mart'ta en sık Coffee yapıldı: 26/31 gün."
    assert answer.finished
    assert [s.tool for s in answer.steps] == ["month_completion"]
    # İkinci çağrıda model, aracın sonucunu görmüş olmalı
    tool_message = model.seen[1][-1]
    assert tool_message["role"] == "tool"
    table = json.loads(tool_message["content"])
    first = dict(zip(table["columns"], table["rows"][0], strict=True))
    assert first["habit"] == "coffee"
    assert "2026-04-01" in model.seen[0][0]["content"]  # bugünün tarihi sistem mesajında


@pytest.mark.integration
def test_a_bad_tool_call_is_reported_back_to_the_model(connection):
    model = FakeModel(
        Reply("", [ToolCall("habit_history", {"habit": "running"})]),
        Reply("", [ToolCall("habit_history", {"habit": "exercise"})]),
        Reply("Exercise üç ayda da var."),
    )

    answer = ask("Koşu nasıl gidiyor?", model, connection)

    assert [s.error for s in answer.steps] == [True, False]
    assert "list_habits" in model.seen[1][-1]["content"]  # hata mesajı yol gösteriyor
    assert answer.finished


@pytest.mark.integration
def test_the_loop_stops_at_the_step_limit(connection):
    endless = [Reply("", [ToolCall("list_months", {})]) for _ in range(3)]

    answer = ask("?", FakeModel(*endless), connection, max_steps=3)

    assert not answer.finished
    assert len(answer.steps) == 3


def test_ollama_replies_are_converted():
    class FakeClient:
        def chat(self, **kwargs):
            self.kwargs = kwargs
            return ChatResponse(
                message=Message(
                    role="assistant",
                    content="",
                    tool_calls=[
                        Message.ToolCall(
                            function=Message.ToolCall.Function(
                                name="month_completion", arguments={"year": 2026, "month": 3}
                            )
                        )
                    ],
                )
            )

    model = OllamaModel("http://127.0.0.1:11434", "qwen3.5:4b")
    model.client = FakeClient()

    reply = model.chat([{"role": "user", "content": "?"}], tool_specs())

    assert reply == Reply("", [ToolCall("month_completion", {"year": 2026, "month": 3})])
    assert model.client.kwargs["model"] == "qwen3.5:4b"
    assert model.client.kwargs["think"] is False
    assert model.client.kwargs["options"] == {"num_ctx": 16384}
