import pytest
from sqlalchemy import text

from habitlens.config import get_settings
from habitlens.db import create_db_engine


@pytest.mark.integration
def test_can_connect_to_database():
    engine = create_db_engine(get_settings())
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar_one() == 1
