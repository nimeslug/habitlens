"""Ortak test hazırlıkları (fixture'lar).

Entegrasyon testleri geliştirme veritabanına değil, ayrı bir test veritabanına bağlanır.
Her test kendi işleminde (transaction) çalışır ve sonunda geri alınır; testler birbirini etkilemez.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from habitlens.config import Settings, get_settings
from habitlens.db import create_database_if_missing, create_db_engine
from habitlens.views import apply_views

ROOT = Path(__file__).resolve().parents[1]


def _test_settings() -> Settings:
    """Geliştirme ayarlarının aynısı; sadece veritabanı adı '<ad>_test'."""
    settings = get_settings()
    return settings.model_copy(update={"postgres_db": f"{settings.postgres_db}_test"})


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Test oturumu başında bir kez: test veritabanını sıfırla ve migration'ları uygula."""
    settings = _test_settings()
    create_database_if_missing(settings)
    engine = create_db_engine(settings)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        alembic_cfg = Config(str(ROOT / "alembic.ini"))
        alembic_cfg.attributes["connection"] = conn
        command.upgrade(alembic_cfg, "head")
        apply_views(conn)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """Her test için: bir işlem aç, testi çalıştır, sonunda her şeyi geri al."""
    with engine.connect() as conn:
        transaction = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()
