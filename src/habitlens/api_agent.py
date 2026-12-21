"""Ajan API'si: doğal dilde soru, veriye dayalı cevap.

Komut satırındaki `python -m habitlens.agent` ile aynı işi yapar; web arayüzündeki
"Sor" sayfası bunu kullanır. Veritabanı bağlantısı salt-okunurdur.
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from ollama import ResponseError
from pydantic import BaseModel, Field
from sqlalchemy import Connection

from habitlens.agent.llm import ChatModel, OllamaModel
from habitlens.agent.loop import ask
from habitlens.agent.tools import read_only
from habitlens.config import get_settings
from habitlens.deps import get_engine
from habitlens.rag import Embedder, OllamaEmbedder

router = APIRouter(prefix="/ask", tags=["agent"])


def get_model() -> ChatModel:
    """Dil modeli. Testlerde sahte bir modelle değiştirilir."""
    settings = get_settings()
    return OllamaModel(settings.ollama_host, settings.ollama_model, context=settings.ollama_context)


def get_embedder() -> Embedder:
    """Notlarda anlamsal arama için embedding modeli. Testlerde değiştirilir."""
    settings = get_settings()
    return OllamaEmbedder(settings.ollama_host, settings.embedding_model)


def get_read_only_connection() -> Iterator[Connection]:
    """Yazma işlemleri veritabanı düzeyinde yasak olan bir bağlantı."""
    with read_only(get_engine()) as connection:
        yield connection


ModelDep = Annotated[ChatModel, Depends(get_model)]
ConnectionDep = Annotated[Connection, Depends(get_read_only_connection)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@dataclass
class StepView:
    tool: str
    arguments: dict
    error: bool


@dataclass
class AnswerView:
    answer: str
    steps: list[StepView]  # cevabın hangi veriye dayandığı
    finished: bool  # False: ajan adım sınırına geldi
    seconds: float


@router.post("")
def ask_agent(
    body: Question, model: ModelDep, connection: ConnectionDep, embedder: EmbedderDep
) -> AnswerView:
    start = time.perf_counter()
    try:
        answer = ask(body.question.strip(), model, connection, embedder=embedder)
    except (ConnectionError, ResponseError) as error:  # Ollama kapalı ya da model çöktü
        raise HTTPException(status_code=503, detail=f"Dil modeline ulaşılamadı: {error}") from None
    return AnswerView(
        answer=answer.text,
        steps=[StepView(s.tool, s.arguments, s.error) for s in answer.steps],
        finished=answer.finished,
        seconds=round(time.perf_counter() - start, 1),
    )
