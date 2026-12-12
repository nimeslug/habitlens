"""Referans verileri (alışkanlıklar ve protokol tanımları) YAML dosyasından yükler.

Yükleme idempotenttir: aynı dosya kaç kez yüklenirse yüklensin sonuç aynıdır.
Var olan kayıtlar slug'larına göre bulunur ve güncellenir; çift kayıt oluşmaz.

Kullanım:
    python -m habitlens.seed data/private/habits.yaml
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from habitlens.models import DefinitionTerm, Habit, ProtocolDefinition

# --------------------------------------------------------------------------- #
# Dosya biçimi (pydantic ile doğrulanır)
# --------------------------------------------------------------------------- #


class HabitIn(BaseModel):
    slug: str
    name: str


class DefinitionIn(BaseModel):
    slug: str
    name: str
    terms: list[list[str]]  # CNF: dış liste VE, iç listeler VEYA
    target: tuple[Literal["<", ">"], float] | None = None
    needs_confirmation: bool = False


class ReferenceData(BaseModel):
    habits: list[HabitIn]
    definitions: list[DefinitionIn]

    @model_validator(mode="after")
    def terms_use_known_habits(self) -> "ReferenceData":
        known = {habit.slug for habit in self.habits}
        for definition in self.definitions:
            for clause in definition.terms:
                for slug in clause:
                    if slug not in known:
                        raise ValueError(
                            f"'{definition.slug}' tanımı bilinmeyen bir alışkanlık kullanıyor: "
                            f"'{slug}'"
                        )
        return self


def load_reference_file(path: Path) -> ReferenceData:
    with path.open(encoding="utf-8") as f:
        return ReferenceData.model_validate(yaml.safe_load(f))


# --------------------------------------------------------------------------- #
# Veritabanına yükleme
# --------------------------------------------------------------------------- #


@dataclass
class SeedReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0


def seed_reference(session: Session, data: ReferenceData) -> SeedReport:
    report = SeedReport()

    habits = {h.slug: h for h in session.scalars(select(Habit))}
    for item in data.habits:
        habit = habits.get(item.slug)
        if habit is None:
            habit = Habit(slug=item.slug, name=item.name)
            session.add(habit)
            habits[item.slug] = habit
            report.created += 1
        elif habit.name != item.name:
            habit.name = item.name
            report.updated += 1
        else:
            report.unchanged += 1
    session.flush()

    definitions = {d.slug: d for d in session.scalars(select(ProtocolDefinition))}
    for item in data.definitions:
        target_op, target_value = item.target if item.target else (None, None)
        wanted_terms = {
            (slug, clause_no) for clause_no, clause in enumerate(item.terms) for slug in clause
        }

        definition = definitions.get(item.slug)
        if definition is None:
            definition = ProtocolDefinition(slug=item.slug)
            session.add(definition)
            report.created += 1
            changed = True
        else:
            current_terms = {(t.habit.slug, t.clause_no) for t in definition.terms}
            changed = (
                definition.name != item.name
                or definition.target_op != target_op
                or definition.target_value != target_value
                or definition.needs_confirmation != item.needs_confirmation
                or current_terms != wanted_terms
            )
            if changed:
                report.updated += 1
            else:
                report.unchanged += 1

        if changed:
            definition.name = item.name
            definition.target_op = target_op
            definition.target_value = target_value
            definition.needs_confirmation = item.needs_confirmation
            # Eski terimleri önce sil; aynı anahtarla yeniden eklenebilsinler
            definition.terms.clear()
            session.flush()
            definition.terms = [
                DefinitionTerm(habit=habits[slug], clause_no=clause_no)
                for slug, clause_no in sorted(wanted_terms)
            ]
    session.flush()
    return report


def main() -> None:
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine

    parser = argparse.ArgumentParser(description="Referans verileri veritabanına yükler.")
    parser.add_argument("path", type=Path, help="YAML dosyasının yolu")
    args = parser.parse_args()

    try:
        data = load_reference_file(args.path)
    except FileNotFoundError:
        raise SystemExit(f"Dosya bulunamadı: {args.path}") from None
    except ValidationError as error:
        raise SystemExit(f"Dosya geçersiz: {args.path}\n{error}") from None
    engine = create_db_engine(get_settings())
    with Session(engine) as session, session.begin():
        report = seed_reference(session, data)
    print(
        f"Yüklendi: {report.created} yeni, {report.updated} güncellendi, "
        f"{report.unchanged} değişmedi."
    )


if __name__ == "__main__":
    main()
