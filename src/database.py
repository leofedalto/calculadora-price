from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL

from src.config import DatabaseSettings


def create_engine_from_env(db_name: str | None = None) -> Engine:
    """Cria uma Engine usando o banco informado ou DB_NAME como fallback."""

    settings = DatabaseSettings.from_env(db_name=db_name)
    return create_database_engine(settings)


def create_database_engine(settings: DatabaseSettings) -> Engine:
    """Cria uma Engine SQLAlchemy sem expor credenciais em texto fixo."""

    url = URL.create(
        drivername=settings.dialect,
        username=settings.user,
        password=settings.password,
        host=settings.host,
        port=settings.port,
        database=settings.name,
    )
    return create_engine(url)
