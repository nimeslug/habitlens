from habitlens.config import Settings


def test_database_url_is_built_from_parts_and_escapes_password():
    settings = Settings(
        postgres_user="u",
        postgres_password="p@ss:w/rd",
        postgres_db="d",
        _env_file=None,
    )
    url = settings.database_url.render_as_string(hide_password=False)
    assert url == "postgresql+psycopg://u:p%40ss%3Aw%2Frd@localhost:5432/d"


def test_password_is_hidden_when_url_is_printed():
    settings = Settings(
        postgres_user="u", postgres_password="secret", postgres_db="d", _env_file=None
    )
    assert "secret" not in str(settings.database_url)
