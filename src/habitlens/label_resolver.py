"""Kağıttan okunan bir etiketi protokol tanımına bağlar.

Tam eşleşme (normalleştirilmiş yazım kayıtlıysa) otomatik kabul edilir.
Eşleşme yoksa tahmin yürütülmez; en benzer adaylar önerilir ve karar kullanıcıya kalır.

Kullanım:
    python -m habitlens.label_resolver "Under 5 hours of ST"
"""

import argparse
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from habitlens.domain.labels import normalize_label
from habitlens.models import LabelAlias, ProtocolDefinition


@dataclass
class Resolution:
    raw: str
    normalized: str
    definition: ProtocolDefinition | None
    candidates: list[tuple[str, float]] = field(default_factory=list)  # (slug, benzerlik)


def resolve_label(session: Session, raw: str, max_candidates: int = 3) -> Resolution:
    normalized = normalize_label(raw)

    match = session.scalar(select(LabelAlias).where(LabelAlias.alias == normalized))
    if match is not None:
        return Resolution(raw, normalized, match.definition)

    best: dict[str, float] = {}
    for alias in session.scalars(select(LabelAlias)):
        score = SequenceMatcher(None, normalized, alias.alias).ratio()
        slug = alias.definition.slug
        best[slug] = max(best.get(slug, 0.0), score)
    ranked = sorted(best.items(), key=lambda item: item[1], reverse=True)[:max_candidates]
    return Resolution(raw, normalized, None, [(slug, round(score, 2)) for slug, score in ranked])


def main() -> None:
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine

    parser = argparse.ArgumentParser(description="Bir etiketin hangi tanıma bağlandığını gösterir.")
    parser.add_argument("labels", nargs="+", help="Kağıttaki etiket(ler)")
    args = parser.parse_args()

    with Session(create_db_engine(get_settings())) as session:
        for raw in args.labels:
            result = resolve_label(session, raw)
            if result.definition is not None:
                print(f"{raw!r} -> {result.definition.slug}")
            else:
                options = ", ".join(f"{slug} ({score})" for slug, score in result.candidates)
                print(f"{raw!r} -> eşleşme yok. Adaylar: {options}")


if __name__ == "__main__":
    main()
