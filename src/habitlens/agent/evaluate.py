"""Ajanın değerlendirmesi (eval): cevabı bilinen sorularla doğruluğu ölçer.

Dil modelleri her seferinde biraz farklı cevap verir. Tek bir iyi cevap bir
değişikliğin işe yaradığını kanıtlamaz; bu yüzden:
* Sorular demo verisi üzerine, cevapları kesin biliniyor (evals/agent_cases.yaml).
* Her cevap otomatik kontrol edilir: doğru araçlar, beklenen değerler, Türkçe.
* Her soru birkaç kez sorulur; sonuç bir başarı oranıdır.

    python -m habitlens.demo                                # bir kez: demo veritabanı
    python -m habitlens.rag index --demo                    # ve notların vektörleri
    python -m habitlens.agent.evaluate                      # varsayılan model
    python -m habitlens.agent.evaluate --model qwen3.5:9b --repeats 3 --think
"""

import argparse
import datetime as dt
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml
from sqlalchemy import Connection

from habitlens.agent.llm import ChatModel
from habitlens.agent.loop import Answer, Step, ask
from habitlens.rag import Embedder

CASES = Path("evals/agent_cases.yaml")
RESULTS = Path("evals/results")
TODAY = dt.date(2026, 4, 1)  # demo verisi Ocak-Mart 2026; "en son ay" Mart olsun

_TURKISH_LETTERS = set("çğıöşüÇĞİÖŞÜ")
_ENGLISH_WORDS = re.compile(r"\b(the|and|habits?|after|nights?|which|was)\b", re.IGNORECASE)


@dataclass
class Case:
    id: str
    question: str
    tools: list[list[str]] = field(default_factory=list)
    include: list[list[str]] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)


@dataclass
class Grade:
    passed: bool
    failures: list[str]


def load_cases(path: Path = CASES) -> list[Case]:
    return [Case(**item) for item in yaml.safe_load(path.read_text(encoding="utf-8"))]


def _pattern(text: str) -> re.Pattern:
    """Sayılar başka bir sayının parçası olarak eşleşmesin: "4", "24" içinde bulunmaz."""
    escaped = re.escape(text.casefold())
    if re.fullmatch(r"[\d.,]+", text):
        return re.compile(rf"(?<![\d.,]){escaped}(?![\d]|[.,]\d)")
    return re.compile(escaped)


def contains(answer: str, text: str) -> bool:
    return bool(_pattern(text).search(answer.casefold()))


def looks_turkish(answer: str) -> bool:
    """Kaba bir sezgisel kural: Türkçe harf var ya da hiç İngilizce kelime yok,
    ve İngilizce kelime sayısı az. "7,23 saat uyudunuz" Türkçe harf içermez ama Türkçedir."""
    english = len(_ENGLISH_WORDS.findall(answer))
    has_letters = any(ch in _TURKISH_LETTERS for ch in answer)
    return english < 3 and (has_letters or english == 0)


def grade(case: Case, answer: Answer) -> Grade:
    failures = []
    if not answer.finished:
        failures.append("adım sınırına gelindi")
    called = {step.tool for step in answer.steps if not step.error}
    for group in case.tools:
        if not called & set(group):
            failures.append(f"araç çağrılmadı: {' ya da '.join(group)}")
    for group in case.include:
        if not any(contains(answer.text, option) for option in group):
            failures.append(f"cevapta yok: {' / '.join(group)}")
    for text in case.exclude:
        if contains(answer.text, text):
            failures.append(f"cevapta olmamalı: {text}")
    if not looks_turkish(answer.text):
        failures.append("cevap Türkçe değil")
    return Grade(not failures, failures)


@dataclass
class Result:
    case: str
    run: int
    passed: bool
    failures: list[str]
    seconds: float
    steps: list[dict]  # her araç çağrısı: araç, argümanlar ve varsa hata mesajı
    answer: str


def _step(step: Step) -> dict:
    record = {"tool": step.tool, "arguments": step.arguments}
    if step.error:
        record["error"] = step.result
    return record


def _describe(record: dict) -> str:
    call = f"{record['tool']}({json.dumps(record['arguments'], ensure_ascii=False)})"
    return f"✗ {call}: {record['error']}" if "error" in record else f"→ {call}"


def run_eval(
    cases: list[Case],
    model: ChatModel,
    connection: Connection,
    repeats: int = 1,
    embedder: Embedder | None = None,
) -> list[Result]:
    results = []
    for case in cases:
        for run in range(1, repeats + 1):
            start = time.perf_counter()
            answer = ask(case.question, model, connection, today=TODAY, embedder=embedder)
            seconds = time.perf_counter() - start
            g = grade(case, answer)
            steps = [_step(s) for s in answer.steps]
            results.append(Result(case.id, run, g.passed, g.failures, seconds, steps, answer.text))
            print(f"{'✓' if g.passed else '✗'} {case.id} #{run} ({seconds:.0f} sn)", flush=True)
    return results


def summary(results: list[Result]) -> str:
    """Soru başına başarı ve genel doğruluk, Markdown tablo olarak."""
    lines = ["| Soru | Başarı | Ort. süre |", "|---|---|---|"]
    for case_id in dict.fromkeys(r.case for r in results):
        rows = [r for r in results if r.case == case_id]
        passed = sum(r.passed for r in rows)
        seconds = sum(r.seconds for r in rows) / len(rows)
        lines.append(f"| {case_id} | {passed}/{len(rows)} | {seconds:.0f} sn |")
    total = sum(r.passed for r in results)
    seconds = sum(r.seconds for r in results) / len(results)
    lines.append(f"| **Toplam** | **{total}/{len(results)}** | {seconds:.0f} sn |")
    return "\n".join(lines)


def main() -> None:
    from habitlens.agent.llm import OllamaModel
    from habitlens.agent.tools import read_only
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine
    from habitlens.demo import demo_settings
    from habitlens.rag import OllamaEmbedder

    parser = argparse.ArgumentParser(description="Ajanı demo verisiyle değerlendir")
    parser.add_argument("--model", help="Ollama model adı (varsayılan: ayarlardaki)")
    parser.add_argument("--think", action="store_true", help="modelin düşünme modunu aç")
    parser.add_argument("--repeats", type=int, default=1, help="her soru kaç kez sorulsun")
    parser.add_argument("--only", help="sadece bu id'li soru")
    args = parser.parse_args()

    settings = get_settings()
    name = args.model or settings.ollama_model
    model = OllamaModel(settings.ollama_host, name, args.think, settings.ollama_context)
    cases = [c for c in load_cases() if args.only in (None, c.id)]

    with read_only(create_db_engine(demo_settings(settings))) as connection:
        embedder = OllamaEmbedder(settings.ollama_host, settings.embedding_model)
        results = run_eval(cases, model, connection, args.repeats, embedder)

    print()
    print(f"Model: {name}{' (think)' if args.think else ''}")
    print(summary(results))
    for r in results:
        if not r.passed:
            print(f"\n✗ {r.case} #{r.run}: {'; '.join(r.failures)}")
            for record in r.steps:
                print(f"    {_describe(record)}")
            print(f"    cevap: {r.answer[:300]}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    target = RESULTS / f"{name.replace(':', '-')}{'-think' if args.think else ''}.json"
    target.write_text(
        json.dumps([asdict(r) for r in results], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\nSonuçlar: {target}")


if __name__ == "__main__":
    main()
