"""Veritabanı bağlantısı."""

from sqlalchemy import Engine, create_engine

from habitlens.config import Settings


def create_db_engine(settings: Settings) -> Engine:
    return create_engine(settings.database_url, pool_pre_ping=True)
