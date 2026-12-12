import pytest
from sqlalchemy import text


@pytest.mark.integration
def test_can_connect_to_test_database(engine):
    with engine.connect() as conn:
        database = conn.execute(text("SELECT current_database()")).scalar_one()
        assert database.endswith("_test")
