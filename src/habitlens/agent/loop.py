"""Ajan döngüsü: soru → (araç çağrıları)* → cevap.

1. Modele soru ve araç listesi verilir.
2. Model ya doğrudan cevap yazar ya da bir veya birkaç araç çağırmak ister.
3. Araçları biz çalıştırır, sonuçlarını konuşmaya ekleriz ve 2. adıma döneriz.
4. Model araç çağırmadan cevap yazınca ya da adım sınırına gelince dururuz.

Her araç çağrısı `steps` listesine kaydedilir: cevabın hangi veriye dayandığı
görülebilir ve değerlendirmede (eval) kullanılabilir.
"""

import datetime as dt
import json
from dataclasses import dataclass, field

from sqlalchemy import Connection

from habitlens.agent.llm import ChatModel
from habitlens.agent.tools import ToolError, available_tools, call_tool
from habitlens.rag import Embedder

SYSTEM_PROMPT = """\
You are HabitLens, an assistant that answers questions about the user's habit tracker.
The data comes from monthly paper sheets: daily X marks for habits and a sleep chart.

Rules:
- Use the tools for every number. Never guess or invent data.
- Call tools directly. Never write that you are going to call a tool: the user only
  sees your final answer.
- If a tool returns an error, correct the arguments and call it again. Answer only with
  numbers that a tool returned; if you could not get them, say so.
- When the question asks for a list, include every item the tool returned.
- Habit names are the user's own labels. Write them exactly as in the "name" column,
  with no translation and no explanation in parentheses. Never guess what a name or an
  abbreviation means.
- If you need a habit id, call list_habits first.
- Rates can be ranges (rate_min to rate_max) because some marks were uncertain.
  Say so when they differ.
- When a result is based on few days, say that it is a small sample.
- Use the numbers and the "effect" column as the tools give them. Do not recompute
  rates or work out a direction yourself.
- Correlation is not causation: describe patterns, do not claim causes.
- Always answer in the language of the question, briefly and clearly.

Tool results are tables: "columns" lists the column names once, then each row in "rows"
gives the values in the same order.

Month numbers: 1 January/Ocak, 2 February/Şubat, 3 March/Mart, 4 April/Nisan,
5 May/Mayıs, 6 June/Haziran, 7 July/Temmuz, 8 August/Ağustos, 9 September/Eylül,
10 October/Ekim, 11 November/Kasım, 12 December/Aralık.
If a month is named without a year, leave the year out of the tool call.
Today is {today}.
"""


@dataclass
class Step:
    tool: str
    arguments: dict
    result: str  # modele verilen metin: JSON sonuç ya da hata mesajı
    error: bool = False


@dataclass
class Answer:
    text: str
    steps: list[Step] = field(default_factory=list)
    finished: bool = True  # False: adım sınırına gelindi


def compact(rows: list[dict]) -> str:
    """Araç sonucunu modele kısa bir biçimde verir: sütun adları bir kez, sonra satırlar.

    [{"habit": "coffee", "rate": 0.9}, {"habit": "exercise", "rate": 0.4}]
    -> {"columns":["habit","rate"],"rows":[["coffee",0.9],["exercise",0.4]]}

    Her satırda anahtarları tekrar etmemek, uzun sonuçlarda token sayısını yarıya indirir.
    """
    columns = list(rows[0]) if rows else []
    table = {"columns": columns, "rows": [[row[c] for c in columns] for row in rows]}
    return json.dumps(table, ensure_ascii=False, separators=(",", ":"))


def tool_specs(embedder: Embedder | None = None) -> list[dict]:
    """Araçların, LLM API'lerinin beklediği biçimdeki tanımları."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters(),
            },
        }
        for tool in available_tools(embedder)
    ]


def ask(
    question: str,
    model: ChatModel,
    connection: Connection,
    max_steps: int = 8,
    today: dt.date | None = None,
    embedder: Embedder | None = None,  # verilirse notlarda anlamsal arama da yapılabilir
) -> Answer:
    today = today or dt.date.today()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.format(today=today.isoformat())},
        {"role": "user", "content": question},
    ]
    specs = tool_specs(embedder)
    steps: list[Step] = []

    for _ in range(max_steps):
        reply = model.chat(messages, specs)
        if not reply.tool_calls:
            return Answer(reply.content.strip(), steps)

        messages.append(
            {
                "role": "assistant",
                "content": reply.content,
                "tool_calls": [
                    {"function": {"name": c.name, "arguments": c.arguments}}
                    for c in reply.tool_calls
                ],
            }
        )
        for call in reply.tool_calls:
            try:
                rows = call_tool(connection, call.name, call.arguments, embedder)
                step = Step(call.name, call.arguments, compact(rows))
            except ToolError as error:  # model hatayı görüp düzeltebilsin
                step = Step(call.name, call.arguments, f"Error: {error}", error=True)
            steps.append(step)
            messages.append({"role": "tool", "tool_name": call.name, "content": step.result})

    return Answer("Sorunun cevabını adım sınırı içinde bulamadım.", steps, finished=False)
