from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[1]
QUERY_DIR = BASE_DIR / "query"
OUTPUT_DIR = BASE_DIR / "output"


DATABASE_BY_CITY_CODE = {
    "01": "cclpbc",
    "02": "cclpita",
    "03": "cclpjve",
    "04": "cclpsj",
    "05": "cclpipm",
    "06": "cclpsfs",
    "07": "cclprds",
}


@dataclass(frozen=True)
class DatabaseSettings:
    """Configuracao de conexao carregada de variaveis de ambiente."""

    dialect: str
    host: str
    port: int | None
    name: str
    user: str
    password: str

    @classmethod
    def from_env(cls, db_name: str | None = None) -> "DatabaseSettings":
        load_dotenv(BASE_DIR / ".env")

        required_vars = {
            "DB_DIALECT": os.getenv("DB_DIALECT"),
            "DB_HOST": os.getenv("DB_HOST"),
            "DB_PORT": os.getenv("DB_PORT"),
            "DB_USER": os.getenv("DB_USER"),
            "DB_PASSWORD": os.getenv("DB_PASSWORD"),
        }
        missing = [name for name, value in required_vars.items() if not value]
        if missing:
            joined = ", ".join(missing)
            raise RuntimeError(
                "Variaveis de ambiente ausentes para conexao com o banco: "
                f"{joined}. Configure um arquivo .env ou o ambiente do sistema."
            )

        port = _parse_port(required_vars["DB_PORT"])
        resolved_db_name = _resolve_database_name(db_name, os.getenv("DB_NAME"))

        return cls(
            dialect=required_vars["DB_DIALECT"] or "",
            host=required_vars["DB_HOST"] or "",
            port=port,
            name=resolved_db_name,
            user=required_vars["DB_USER"] or "",
            password=required_vars["DB_PASSWORD"] or "",
        )


def get_city_code_from_cod_imovel(cod_imovel: str | int) -> str:
    """Retorna os dois ultimos digitos do CodImovel apos validacao."""

    value = str(cod_imovel).strip()
    if not value:
        raise ValueError("CodImovel nao pode estar vazio.")
    if not value.isdigit():
        raise ValueError("CodImovel deve conter apenas digitos.")
    if len(value) < 2:
        raise ValueError("CodImovel deve ter ao menos dois digitos.")
    return value[-2:]


def get_database_name_from_cod_imovel(cod_imovel: str | int) -> str:
    """Seleciona o banco de dados pelos dois ultimos digitos do CodImovel."""

    city_code = get_city_code_from_cod_imovel(cod_imovel)
    db_name = DATABASE_BY_CITY_CODE.get(city_code)
    if db_name is None:
        available = ", ".join(sorted(DATABASE_BY_CITY_CODE))
        raise ValueError(
            "Cidade/sufixo do CodImovel nao mapeado para banco de dados: "
            f"{city_code}. Sufixos aceitos: {available}."
        )
    return db_name


def _parse_port(value: str | None) -> int | None:
    if value is None or value.strip() == "":
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise RuntimeError("DB_PORT deve ser numerico.") from exc


def _resolve_database_name(db_name: str | None, fallback_db_name: str | None) -> str:
    resolved = (db_name or "").strip() or (fallback_db_name or "").strip()
    if not resolved:
        raise RuntimeError(
            "Nao foi possivel determinar o banco de dados. Informe um db_name "
            "derivado do CodImovel ou configure DB_NAME como fallback no .env."
        )
    return resolved
