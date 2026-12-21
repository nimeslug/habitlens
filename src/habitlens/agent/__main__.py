"""Ajana komut satırından soru sor:

python -m habitlens.agent "Mart'ta en çok hangi alışkanlığı yaptım?"
python -m habitlens.agent --think "Az uyuduğum günlerde neyi bırakıyorum?"
"""

import argparse
import json
import time

from habitlens.agent.llm import OllamaModel
from habitlens.agent.loop import ask
from habitlens.agent.tools import read_only
from habitlens.config import get_settings
from habitlens.db import create_db_engine
from habitlens.rag import OllamaEmbedder


def main() -> None:
    parser = argparse.ArgumentParser(description="HabitLens ajanına soru sor")
    parser.add_argument("question")
    parser.add_argument("--think", action="store_true", help="modelin düşünme modunu aç")
    parser.add_argument("--model", help="Ollama model adı (varsayılan: ayarlardaki)")
    parser.add_argument("--verbose", action="store_true", help="araç sonuçlarını da göster")
    args = parser.parse_args()

    settings = get_settings()
    model = OllamaModel(
        settings.ollama_host,
        args.model or settings.ollama_model,
        think=args.think,
        context=settings.ollama_context,
    )
    start = time.perf_counter()
    with read_only(create_db_engine(settings)) as connection:
        embedder = OllamaEmbedder(settings.ollama_host, settings.embedding_model)
        answer = ask(args.question, model, connection, embedder=embedder)

    for step in answer.steps:
        mark = "✗" if step.error else "→"
        print(f"{mark} {step.tool}({json.dumps(step.arguments, ensure_ascii=False)})")
        if args.verbose:
            print(f"  {step.result}")
    print()
    print(answer.text)
    print(f"\n({time.perf_counter() - start:.1f} sn, {len(answer.steps)} araç çağrısı)")


if __name__ == "__main__":
    main()
