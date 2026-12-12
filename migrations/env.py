"""Alembic ortamı: migration'ların hangi veritabanında, hangi modellere göre çalışacağı."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection

from habitlens.config import get_settings
from habitlens.db import create_db_engine
from habitlens.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Autogenerate, veritabanını bu modellerle karşılaştırır.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Veritabanına bağlanmadan SQL çıktısı üretir (alembic upgrade --sql)."""
    url = get_settings().database_url.render_as_string(hide_password=False)
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _run_with(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Veritabanına bağlanıp migration'ları uygular."""
    # Testler kendi bağlantılarını verir (tests/conftest.py); o zaman onu kullan.
    connection = config.attributes.get("connection")
    if connection is not None:
        _run_with(connection)
        return

    engine = create_db_engine(get_settings())
    with engine.connect() as connection:
        _run_with(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
