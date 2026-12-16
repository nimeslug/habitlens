"""Veritabanı bağlantısı."""

from sqlalchemy import Engine, create_engine, text

from habitlens.config import Settings


def create_db_engine(settings: Settings) -> Engine:
    return create_engine(settings.database_url, pool_pre_ping=True)


def create_database_if_missing(settings: Settings) -> None:
    """Ayarlardaki veritabanı yoksa oluşturur (test ve demo veritabanları için)."""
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
