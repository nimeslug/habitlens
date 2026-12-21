"""Ajanın araçları: veritabanını sorgulayan, salt-okunur ve sabit fonksiyonlar.

Dil modeli (LLM) veritabanına doğrudan SQL yazmaz. Bunun yerine bu listedeki araçlardan
birini seçip argümanlarını verir; aracı biz çalıştırır, sonucu modele geri veririz.
Böylece:
* Model sadece izin verdiğimiz soruları sorabilir (veri silemez, değiştiremez).
* Her araç ayrı ayrı test edilebilir.
* Argümanlar Pydantic ile doğrulanır; hatalı çağrı anlaşılır bir mesajla geri döner
  ve model kendini düzeltebilir.

Açıklamalar (description) İngilizce: bunlar modele verilen talimatlar.

Komut satırından denemek için:
    python -m habitlens.agent.tools                       # araç listesi
    python -m habitlens.agent.tools month_completion year=2026 month=3
"""

import datetime as dt
import json
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Connection, Engine, text

from habitlens.rag import Embedder, search


class ToolError(Exception):
    """Araç çağrılamadı. Mesaj modele geri verilir, bu yüzden açık ve yol gösterici olmalı."""


Rows = list[dict]


def _rows(connection: Connection, sql: str, **params) -> Rows:
    """Sorgu sonucunu JSON'a çevrilebilir sözlüklere dönüştürür."""

    def plain(value):
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, dt.date):
            return value.isoformat()
        return value

    result = connection.execute(text(sql), params)
    return [{key: plain(value) for key, value in row.items()} for row in result.mappings()]


def _check_habit(connection: Connection, habit: str | None) -> None:
    if habit is None:
        return
    exists = connection.scalar(
        text("SELECT 1 FROM protocol_definitions WHERE slug = :slug"), {"slug": habit}
    )
    if not exists:
        raise ToolError(f"Unknown habit '{habit}'. Call list_habits to see the valid ids.")


# --- Argümanlar ----------------------------------------------------------------


class NoArgs(BaseModel):
    pass


class MonthArgs(BaseModel):
    month: int = Field(ge=1, le=12, description="Month number, 1-12")
    year: int | None = Field(
        default=None, description="Year; omit it to use the latest year with this month"
    )


class HabitArgs(BaseModel):
    habit: str = Field(description="Habit id from list_habits, e.g. 'exercise'")


class OptionalHabitArgs(BaseModel):
    habit: str | None = Field(
        default=None, description="Habit id from list_habits; omit for all habits"
    )


class OptionalMonthArgs(BaseModel):
    year: int | None = Field(default=None, description="Year; omit for all months")
    month: int | None = Field(default=None, ge=1, le=12, description="Month number, 1-12")


# --- Araçlar ------------------------------------------------------------------


def list_habits(connection: Connection, _: NoArgs) -> Rows:
    return _rows(
        connection,
        """
        SELECT d.slug AS habit, d.name, count(DISTINCT (c.year, c.month)) AS months_with_data
        FROM protocol_definitions d
        JOIN monthly_completion c ON c.definition = d.slug
        GROUP BY d.slug, d.name
        ORDER BY d.name
        """,
    )


def list_months(connection: Connection, _: NoArgs) -> Rows:
    return _rows(
        connection,
        """
        SELECT m.year, m.month,
               count(*) FILTER (WHERE d.tracking = 'tracked') AS tracked_days,
               count(*) FILTER (WHERE d.tracking = 'untracked') AS untracked_days,
               m.note
        FROM months m
        JOIN days d ON d.month_id = m.id
        GROUP BY m.id
        ORDER BY m.year, m.month
        """,
    )


def _months_with_data(connection: Connection) -> str:
    rows = connection.execute(text("SELECT year, month FROM months ORDER BY year, month"))
    return ", ".join(f"{year}-{month:02d}" for year, month in rows)


def month_completion(connection: Connection, args: MonthArgs) -> Rows:
    year = args.year or connection.scalar(  # yıl verilmediyse bu ayın en son yılı
        text("SELECT max(year) FROM months WHERE month = :month"), {"month": args.month}
    )
    rows = _rows(
        connection,
        """
        SELECT c.definition AS habit, d.name, c.done, c.uncertain, c.tracked_days,
               c.rate_min, c.rate_max
        FROM monthly_completion c
        JOIN protocol_definitions d ON d.slug = c.definition
        WHERE c.year = :year AND c.month = :month
        ORDER BY c.rate_min DESC, d.name
        """,
        year=year,
        month=args.month,
    )
    if not rows:
        missing = f"{year}-{args.month:02d}" if year else f"month {args.month:02d} in any year"
        raise ToolError(
            f"No data for {missing}. Months with data: {_months_with_data(connection)}."
        )
    return rows


def habit_history(connection: Connection, args: HabitArgs) -> Rows:
    _check_habit(connection, args.habit)
    return _rows(
        connection,
        """
        SELECT year, month, done, uncertain, tracked_days, rate_min, rate_max
        FROM monthly_completion
        WHERE definition = :habit
        ORDER BY year, month
        """,
        habit=args.habit,
    )


def longest_streaks(connection: Connection, args: OptionalHabitArgs) -> Rows:
    _check_habit(connection, args.habit)
    return _rows(
        connection,
        """
        SELECT s.definition AS habit, d.name, s.length AS days, s.start_date, s.end_date
        FROM longest_streaks s
        JOIN protocol_definitions d ON d.slug = s.definition
        WHERE CAST(:habit AS text) IS NULL OR s.definition = :habit
        ORDER BY s.length DESC, d.name
        """,
        habit=args.habit,
    )


def sleep_summary(connection: Connection, args: OptionalMonthArgs) -> Rows:
    return _rows(
        connection,
        """
        SELECT extract(year FROM wake_date)::int AS year,
               extract(month FROM wake_date)::int AS month,
               count(*) AS nights,
               count(*) FILTER (WHERE sleep_band = 'short') AS nights_under_6h,
               count(*) FILTER (WHERE below_chart) AS of_which_under_5h,
               count(*) FILTER (WHERE sleep_band = 'medium') AS nights_6_to_8h,
               count(*) FILTER (WHERE sleep_band = 'long') AS nights_8h_or_more,
               round(avg(hours) FILTER (WHERE NOT below_chart)::numeric, 2) AS avg_hours_known
        FROM sleep_nights
        WHERE (CAST(:year AS int) IS NULL OR extract(year FROM wake_date) = :year)
          AND (CAST(:month AS int) IS NULL OR extract(month FROM wake_date) = :month)
        GROUP BY 1, 2
        ORDER BY 1, 2
        """,
        year=args.year,
        month=args.month,
    )


def habits_after_short_sleep(connection: Connection, args: OptionalHabitArgs) -> Rows:
    _check_habit(connection, args.habit)
    return _rows(
        connection,
        """
        WITH split AS (
            SELECT definition,
                   sum(days) FILTER (WHERE sleep_band = 'short')::int AS short_days,
                   sum(done) FILTER (WHERE sleep_band = 'short')::int AS short_done,
                   sum(days) FILTER (WHERE sleep_band <> 'short')::int AS other_days,
                   sum(done) FILTER (WHERE sleep_band <> 'short')::int AS other_done
            FROM habits_by_sleep
            WHERE CAST(:habit AS text) IS NULL OR definition = :habit
            GROUP BY definition
        ),
        rates AS (
            SELECT definition, short_days, other_days,
                   short_done::numeric / short_days AS after_short,
                   other_done::numeric / other_days AS after_other
            FROM split
            WHERE short_days > 0 AND other_days > 0
        )
        SELECT r.definition AS habit, d.name,
               r.short_days, round(100 * r.after_short)::int AS percent_after_short,
               r.other_days, round(100 * r.after_other)::int AS percent_after_other,
               round(100 * (r.after_short - r.after_other))::int AS difference,
               CASE
                   WHEN r.after_short - r.after_other <= -0.05 THEN 'done less after short sleep'
                   WHEN r.after_short - r.after_other >= 0.05 THEN 'done more after short sleep'
                   ELSE 'about the same'
               END AS effect
        FROM rates r
        JOIN protocol_definitions d ON d.slug = r.definition
        ORDER BY r.after_short - r.after_other, d.name
        """,
        habit=args.habit,
    )


def short_sleep_after_habits(connection: Connection, args: OptionalHabitArgs) -> Rows:
    _check_habit(connection, args.habit)
    return _rows(
        connection,
        """
        WITH split AS (
            SELECT definition,
                   sum(days) FILTER (WHERE mark = 'done')::int AS done_days,
                   sum(short_nights) FILTER (WHERE mark = 'done')::int AS done_short,
                   sum(days) FILTER (WHERE mark = 'not_done')::int AS not_done_days,
                   sum(short_nights) FILTER (WHERE mark = 'not_done')::int AS not_done_short
            FROM sleep_after_habits
            WHERE CAST(:habit AS text) IS NULL OR definition = :habit
            GROUP BY definition
        ),
        rates AS (
            SELECT definition, done_days, not_done_days,
                   done_short::numeric / done_days AS after_done,
                   not_done_short::numeric / not_done_days AS after_not_done
            FROM split
            WHERE done_days > 0 AND not_done_days > 0
        )
        SELECT r.definition AS habit, d.name,
               r.done_days, round(100 * r.after_done)::int AS short_percent_after_done,
               r.not_done_days, round(100 * r.after_not_done)::int AS short_percent_after_not_done,
               round(100 * (r.after_done - r.after_not_done))::int AS difference,
               CASE
                   WHEN r.after_done - r.after_not_done <= -0.05
                       THEN 'fewer short nights after doing it'
                   WHEN r.after_done - r.after_not_done >= 0.05
                       THEN 'more short nights after doing it'
                   ELSE 'about the same'
               END AS effect
        FROM rates r
        JOIN protocol_definitions d ON d.slug = r.definition
        ORDER BY r.after_done - r.after_not_done, d.name
        """,
        habit=args.habit,
    )


# --- Anlamsal arama (embedding modeli gerekir) ----------------------------------


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="What to look for, in any language")


def search_notes(connection: Connection, args: SearchArgs, embedder: Embedder) -> Rows:
    rows = search(connection, embedder, args.query, kind="note")
    return [{"month": r["ref"], "note": r["text"], "similarity": r["similarity"]} for r in rows]


def find_habits(connection: Connection, args: SearchArgs, embedder: Embedder) -> Rows:
    rows = search(connection, embedder, args.query, kind="habit")
    return [{"habit": r["ref"], "name": r["text"], "similarity": r["similarity"]} for r in rows]


# --- Kayıt --------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    run: Callable[..., Rows]
    semantic: bool = False  # True: embedding modeli gerekir, run(connection, args, embedder)

    def parameters(self) -> dict:
        """Argümanların JSON Schema'sı: LLM API'leri araçları bu biçimde ister."""
        return self.args.model_json_schema()


TOOLS = {
    tool.name: tool
    for tool in [
        Tool(
            "list_habits",
            "List the tracked habits: their ids, readable names and how many months have "
            "data. Call this first to find the habit id for other tools.",
            NoArgs,
            list_habits,
        ),
        Tool(
            "list_months",
            "List the months that have data, with tracked and untracked days (e.g. travel) "
            "and the month's handwritten note.",
            NoArgs,
            list_months,
        ),
        Tool(
            "month_completion",
            "Completion of every habit in one month. rate_min and rate_max differ when some "
            "marks were uncertain: the true rate lies between them.",
            MonthArgs,
            month_completion,
        ),
        Tool(
            "habit_history",
            "One habit's completion month by month, to see trends.",
            HabitArgs,
            habit_history,
        ),
        Tool(
            "longest_streaks",
            "Longest run of consecutive days each habit was done. Untracked days and "
            "uncertain marks break a streak.",
            OptionalHabitArgs,
            longest_streaks,
        ),
        Tool(
            "sleep_summary",
            "Sleep per month: number of nights under 6 h (short nights; this count already "
            "includes the nights under 5 h), 6-8 h and 8 h or more, and the average of "
            "known hours (nights under 5 h have no exact value and are not in the average).",
            OptionalMonthArgs,
            sleep_summary,
        ),
        Tool(
            "habits_after_short_sleep",
            "Compares how often each habit was done after a short night (under 6 h) and "
            "after other nights, in percent. 'effect' says it in words; 'difference' is in "
            "percentage points. Sorted from the biggest drop. short_days and other_days are "
            "the sample sizes.",
            OptionalHabitArgs,
            habits_after_short_sleep,
        ),
        Tool(
            "short_sleep_after_habits",
            "Percent of short nights (under 6 h) after days when a habit was done vs not "
            "done. 'effect' says it in words; 'difference' is in percentage points. Sorted "
            "from the fewest short nights after doing the habit. done_days and not_done_days "
            "are the sample sizes.",
            OptionalHabitArgs,
            short_sleep_after_habits,
        ),
        Tool(
            "search_notes",
            "Search the handwritten monthly notes by meaning (any language). Use it for "
            "questions about mood, motivation, themes or what a month was like. similarity: "
            "1 means the same meaning; below about 0.5 the note is probably unrelated.",
            SearchArgs,
            search_notes,
            semantic=True,
        ),
        Tool(
            "find_habits",
            "Find habit ids by meaning when the user names a habit in their own words or "
            "language, e.g. 'spor' -> exercise. Returns the closest habits with similarity.",
            SearchArgs,
            find_habits,
            semantic=True,
        ),
    ]
}


def available_tools(embedder: Embedder | None) -> list[Tool]:
    """Anlamsal arama araçları sadece bir embedding modeli varsa sunulur."""
    return [tool for tool in TOOLS.values() if embedder is not None or not tool.semantic]


def call_tool(
    connection: Connection, name: str, arguments: dict, embedder: Embedder | None = None
) -> Rows:
    """Modelin istediği aracı doğrulanmış argümanlarla çalıştırır."""
    tools = {tool.name: tool for tool in available_tools(embedder)}
    tool = tools.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool '{name}'. Available: {', '.join(tools)}.")
    try:
        args = tool.args.model_validate(arguments)
    except ValidationError as error:
        raise ToolError(f"Invalid arguments for {name}: {error}") from None
    return tool.run(connection, args, embedder) if tool.semantic else tool.run(connection, args)


@contextmanager
def read_only(engine: Engine) -> Iterator[Connection]:
    """Yazma işlemlerini veritabanı düzeyinde yasaklayan bir bağlantı.

    Araçlar zaten sadece SELECT çalıştırıyor; bu ikinci bir güvenlik katmanı.
    """
    with engine.connect() as connection:
        with connection.begin() as transaction:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            yield connection
            transaction.rollback()


def main() -> None:
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine

    if len(sys.argv) == 1:
        for tool in TOOLS.values():
            print(f"{tool.name}: {json.dumps(tool.parameters()['properties'])}")
        return
    name, pairs = sys.argv[1], sys.argv[2:]
    arguments = {}
    for pair in pairs:  # "year=2026" -> {"year": 2026}
        key, _, value = pair.partition("=")
        arguments[key] = int(value) if value.isdigit() else value
    with read_only(create_db_engine(get_settings())) as connection:
        try:
            print(json.dumps(call_tool(connection, name, arguments), indent=2, ensure_ascii=False))
        except ToolError as error:
            raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
