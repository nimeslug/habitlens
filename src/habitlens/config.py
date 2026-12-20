"""Uygulama ayarları. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    data_dir: Path = Path("data")  # fotoğraflar ve kişisel CSV'ler (gitignore)
    ollama_host: str = "http://127.0.0.1:11434"  # yerel dil modeli sunucusu
    ollama_model: str = "qwen3.5:4b"
    ollama_context: int = 16384  # bağlam penceresi (token)
    embedding_model: str = "bge-m3"  # anlamsal arama için; çok dilli

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
