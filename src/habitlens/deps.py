"""API'nin ortak bağımlılıkları (veritabanı oturumu). Testlerde değiştirilir."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from habitlens.config import get_settings
from habitlens.db import create_db_engine


@lru_cache
def get_engine() -> Engine:
    """Uygulama boyunca tek bir bağlantı havuzu."""
    return create_db_engine(get_settings())


def get_session() -> Iterator[Session]:
    """Her istek için bir oturum; istek bitince kapanır."""
    with Session(get_engine()) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
