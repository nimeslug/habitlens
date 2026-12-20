"""Anlamsal arama: metinleri kelimelerine göre değil, anlamlarına göre bulmak.

RAG (retrieval-augmented generation) iki parçadan oluşur: önce ilgili metinleri bul
(retrieval), sonra dil modeli cevabı bu metinlere dayanarak yazsın (generation).
Bu modül ilk parça.

Nasıl çalışıyor?
* Bir embedding modeli her metni bir vektöre (1024 sayı) çevirir. Anlamca yakın
  metinlerin vektörleri de birbirine yakındır: "Rest is part of the plan" ile
  "dinlenmek" kelimesi farklı dillerde olsa da yakın düşer.
* Vektörler PostgreSQL'de pgvector ile saklanır; en yakınları SQL ile bulunur.

Neler aranabilir?
* note:  her ayın elle yazılmış notu (ref: "2026-03")
* habit: alışkanlık tanımları, adları ve kağıttaki yazımlarıyla (ref: slug)

    python -m habitlens.rag index                 # vektörleri (yeniden) üret
    python -m habitlens.rag search "dinlenmek"    # en yakın notlar
    python -m habitlens.rag search "spor" --kind habit
    python -m habitlens.rag index --demo          # demo veritabanı için
"""

import argparse
from dataclasses import dataclass
from typing import Protocol

from ollama import Client
from sqlalchemy import Connection, delete, select, text
from sqlalchemy.orm import Session, selectinload

from habitlens.models import Document, Month, ProtocolDefinition

KINDS = ("note", "habit")


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbedder:
    def __init__(self, host: str, model: str):
        self.client = Client(host=host)
        self.model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embed(model=self.model, input=texts)
        return [list(vector) for vector in response.embeddings]


@dataclass
class Source:
    kind: str
    ref: str
    text: str


def collect_sources(session: Session) -> list[Source]:
    """Aranabilir metinler: ayların notları ve alışkanlık tanımları."""
    sources = []
    months = session.scalars(select(Month).order_by(Month.year, Month.month))
    for month in months:
        if month.note and month.note.strip():
            sources.append(Source("note", f"{month.year}-{month.month:02d}", month.note.strip()))
    definitions = session.scalars(
        select(ProtocolDefinition)
        .options(selectinload(ProtocolDefinition.aliases))
        .order_by(ProtocolDefinition.slug)
    )
    for definition in definitions:
        spellings = sorted({a.alias for a in definition.aliases} - {definition.name.lower()})
        body = definition.name + (f" ({', '.join(spellings)})" if spellings else "")
        sources.append(Source("habit", definition.slug, body))
    return sources


def index(session: Session, embedder: Embedder) -> int:
    """Bütün vektörleri baştan üretir. Veri küçük; artımlı güncellemeye gerek yok."""
    sources = collect_sources(session)
    session.execute(delete(Document))
    vectors = embedder.embed([s.text for s in sources]) if sources else []
    session.add_all(
        Document(kind=s.kind, ref=s.ref, text=s.text, model=embedder.model, embedding=v)
        for s, v in zip(sources, vectors, strict=True)
    )
    session.flush()
    return len(sources)


def search(
    connection: Connection, embedder: Embedder, query: str, kind: str, limit: int = 3
) -> list[dict]:
    """Sorguya anlamca en yakın metinler. similarity: 1 aynı anlam, 0 ilgisiz."""
    [vector] = embedder.embed([query])
    rows = connection.execute(
        text(
            """
            SELECT ref, text, round((1 - (embedding <=> CAST(:vector AS vector)))::numeric, 3)
                   AS similarity
            FROM documents
            WHERE kind = :kind
            ORDER BY embedding <=> CAST(:vector AS vector)
            LIMIT :limit
            """
        ),
        {"vector": str(vector), "kind": kind, "limit": limit},
    )
    return [{**row, "similarity": float(row["similarity"])} for row in rows.mappings()]


def main() -> None:
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine
    from habitlens.demo import demo_settings

    parser = argparse.ArgumentParser(description="Anlamsal arama")
    commands = parser.add_subparsers(dest="command", required=True)
    index_cmd = commands.add_parser("index", help="vektörleri (yeniden) üret")
    index_cmd.add_argument("--demo", action="store_true", help="demo veritabanı için")
    search_cmd = commands.add_parser("search", help="en yakın metinleri bul")
    search_cmd.add_argument("query")
    search_cmd.add_argument("--kind", choices=KINDS, default="note")
    search_cmd.add_argument("--demo", action="store_true", help="demo veritabanında ara")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(demo_settings(settings) if args.demo else settings)
    embedder = OllamaEmbedder(settings.ollama_host, settings.embedding_model)

    if args.command == "index":
        with Session(engine) as session:
            count = index(session, embedder)
            session.commit()
        print(f"{count} metin vektöre çevrildi ({embedder.model}).")
    else:
        with engine.connect() as connection:
            for row in search(connection, embedder, args.query, args.kind):
                print(f"{row['similarity']:.3f}  {row['ref']}  {row['text']}")


if __name__ == "__main__":
    main()
