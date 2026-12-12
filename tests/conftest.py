"""Ortak test hazırlıkları (fixture'lar).

Entegrasyon testleri geliştirme veritabanına değil, ayrı bir test veritabanına bağlanır.
Her test kendi işleminde (transaction) çalışır ve sonunda geri alınır; testler birbirini etkilemez.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from habitlens.config import Settings, get_settings
from habitlens.db import create_db_engine
from habitlens.views import apply_views

ROOT = Path(__file__).resolve().parents[1]


def _test_settings() -> Settings:
    """Geliştirme ayarlarının aynısı; sadece veritabanı adı '<ad>_test'."""
    settings = get_settings()
    return settings.model_copy(update={"postgres_db": f"{settings.postgres_db}_test"})


def _create_database_if_missing(settings: Settings) -> None:
    # CREATE DATABASE bir işlem (transaction) içinde çalışamaz, bu yüzden AUTOCOMMIT.
    admin_url = settings.database_url.set(database="postgres")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": settings.postgres_db},
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{settings.postgres_db}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Test oturumu başında bir kez: test veritabanını sıfırla ve migration'ları uygula."""
    settings = _test_settings()
    _create_database_if_missing(settings)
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
