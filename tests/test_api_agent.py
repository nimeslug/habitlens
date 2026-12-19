import pytest
from fastapi.testclient import TestClient

from habitlens.agent.llm import Reply, ToolCall
from habitlens.api import app
from habitlens.api_agent import get_model, get_read_only_connection
from habitlens.demo import load_demo
from tests.test_agent_loop import FakeModel
from tests.test_views import EXAMPLE

pytestmark = pytest.mark.integration


@pytest.fixture
def ask(session):
    """Demo verisiyle, sahte modelle soru soran bir yardımcı."""
    load_demo(session, EXAMPLE)
    session.flush()
    app.dependency_overrides[get_read_only_connection] = session.connection

    def post(model, question="Mart'ta en çok ne yaptım?"):
        app.dependency_overrides[get_model] = lambda: model
        return TestClient(app).post("/ask", json={"question": question})

    yield post
    app.dependency_overrides.clear()


def test_answer_with_the_tools_it_used(ask):
    model = FakeModel(
        Reply("", [ToolCall("month_completion", {"month": 3})]),
        Reply("Mart'ta en çok Coffee yaptın: 26/31 gün."),
    )

    response = ask(model)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Mart'ta en çok Coffee yaptın: 26/31 gün."
    assert body["steps"] == [
        {"tool": "month_completion", "arguments": {"month": 3}, "error": False}
    ]
    assert body["finished"] is True


def test_model_unreachable_is_503(ask):
    class DownModel:
        def chat(self, messages, tools):
            raise ConnectionError("Failed to connect to Ollama.")

    response = ask(DownModel())

    assert response.status_code == 503
    assert "Dil modeline ulaşılamadı" in response.json()["detail"]


def test_empty_question_is_422(ask):
    assert ask(FakeModel(), question="").status_code == 422
