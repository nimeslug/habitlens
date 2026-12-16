"""Sentetik demo verisi: README ekran görüntüleri ve denemeler için.

Gerçek veriye dokunmaz. '<veritabanı>_demo' adlı ayrı bir veritabanını sıfırdan kurar,
örnek alışkanlıkları (examples/habits.example.yaml) ve rastgele üretilmiş üç ay yükler.
Rastgelelik sabit bir tohumla (seed) üretildiği için her çalıştırmada aynı veri çıkar.

    python -m habitlens.demo
"""

import random
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from habitlens.config import Settings, get_settings
from habitlens.db import create_database_if_missing, create_db_engine
from habitlens.domain.layout import month_layout
from habitlens.domain.sheet_csv import parse_sheet_csv
from habitlens.import_sheet import ImportReport, import_sheet
from habitlens.seed import load_reference_file, seed_reference
from habitlens.views import apply_views
from habitlens.vision.draft import DraftRow, DraftTable, table_to_csv

EXAMPLE = Path("examples/habits.example.yaml")
MONTHS = [(2026, 1), (2026, 2), (2026, 3)]
UNTRACKED = {(2026, 2): range(10, 14)}  # Şubat'ta 4 günlük "seyahat"
NOTES = ["Small steps every day.", "Rest is part of the plan.", "Consistency over intensity."]

# (etiket, temel olasılık): etiketler örnek tanımlara bağlanır
HABITS = [
    ("Workout", 0.45),
    ("Reading Book", 0.6),
    ("Coffee", 0.8),
    ("(HT) Coffee Care", 0.5),
    ("Over 2 L water", 0.55),
    ("Under 5 hrs screen time", 0.35),
]


def _sleep(rng: random.Random) -> float:
    """5-9,5 saat arası, yarım saat adımlarla; ara sıra 5 saatin altı."""
    return min(9.5, max(4.5, round(rng.gauss(7, 1) * 2) / 2))


def demo_month(year: int, month: int, seed: int = 0) -> str:
    """Bir ayın sentetik CSV'si (elle aktarımla aynı biçim).

    Gerçekçi olsun diye: alışkanlıklar aydan aya biraz artar, hafta sonu spor azalır,
    iyi uyunan gecelerin ertesinde alışkanlıklar daha sık yapılır.
    """
    rng = random.Random(f"{seed}-{year}-{month}")
    layout = month_layout(year, month)
    n_days = layout.n_days
    untracked = UNTRACKED.get((year, month), range(0))
    progress = 0.05 * MONTHS.index((year, month)) if (year, month) in MONTHS else 0.0

    cells = [[""] * n_days for _ in HABITS]
    totals, sleep = [""] * n_days, [""] * n_days
    for day in range(1, n_days + 1):
        i = day - 1
        if day in untracked:
            totals[i] = "?"
            continue
        hours = _sleep(rng)
        sleep[i] = "<5" if hours < 5 else f"{hours:g}"
        rested = 0.1 if hours >= 7 else -0.1
        weekend = layout.date(day).weekday() >= 5
        done = 0
        for row, (label, base) in enumerate(HABITS):
            p = base + progress + rested - (0.2 if weekend and label == "Workout" else 0)
            did = rng.random() < p
            done += did
            if rng.random() < 0.01:
                cells[row][i] = "?"  # kağıtta belirsiz bir işaret; toplam gerçeği söyler
            elif did:
                cells[row][i] = "x"
        totals[i] = str(done)

    table = DraftTable(
        year=year,
        month=month,
        rows=[DraftRow(n, label, cells[n - 1]) for n, (label, _) in enumerate(HABITS, start=1)],
        totals=totals,
        sleep=sleep,
        note=NOTES[month % len(NOTES)],
    )
    return table_to_csv(table)


def load_demo(session: Session, reference: Path = EXAMPLE) -> list[ImportReport]:
    """Örnek alışkanlıkları ve sentetik ayları yükler."""
    seed_reference(session, load_reference_file(reference))
    return [import_sheet(session, parse_sheet_csv(demo_month(y, m), y, m)) for y, m in MONTHS]


def demo_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"postgres_db": f"{settings.postgres_db}_demo"})


def main() -> None:
    settings = demo_settings(get_settings())
    create_database_if_missing(settings)
    engine = create_db_engine(settings)
    with engine.begin() as conn:  # sıfırdan kur: şema, migration'lar, view'lar
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.attributes["connection"] = conn
        command.upgrade(alembic_cfg, "head")
        apply_views(conn)
    with Session(engine) as session:
        reports = load_demo(session)
        session.commit()
    for (year, month), report in zip(MONTHS, reports, strict=True):
        print(f"{year}-{month:02d}: {report.rows} satır, {report.cells} hücre, {report.sleep} uyku")
    print(f"Demo veritabanı hazır: {settings.postgres_db}")


if __name__ == "__main__":
    main()
