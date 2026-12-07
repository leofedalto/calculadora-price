from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import QUERY_DIR
from src.models import QueryParameters


FATURAS_SQL = "faturas_negociadas.sql"
PARCELAS_SQL = "parcelas_negociacao.sql"
BUSCA_LOTES_SQL = "busca_NrLoteParc.sql"


def adapt_sql_parameters(sql: str) -> str:
    """Adapta filtros antigos para binds nomeados do SQLAlchemy.

    Os scripts devem usar preferencialmente :CodImovel e :NrLoteParc.
    Esta funcao cobre a versao antiga do projeto, que trazia valores fixos
    logo apos os filtros das colunas, sem concatenar valores do usuario.
    """

    replacements = {
        "CodImovel": "CodImovel",
        "NrLoteParc": "NrLoteParc",
    }
    adapted = sql
    for column_name, param_name in replacements.items():
        pattern = (
            rf"(?i)(\b{column_name}\s*=\s*)"
            rf"(?!:{param_name}\b)"
            r"(?:@\w+|\?|\d+|'[^']*'|\{\{\s*[\w_]+\s*\}\}|\{[\w_]+\}|%\([\w_]+\)s)"
        )
        adapted = re.sub(pattern, rf"\1:{param_name}", adapted)
    return adapted


class NegociacaoRepository:
    """Executa os SQLs de faturas e parcelas da negociacao."""

    def __init__(self, engine: Engine, query_dir: Path = QUERY_DIR) -> None:
        self.engine = engine
        self.query_dir = query_dir

    def buscar_faturas(self, params: QueryParameters) -> pd.DataFrame:
        return self._execute_query(FATURAS_SQL, params)

    def buscar_parcelas(self, params: QueryParameters) -> pd.DataFrame:
        return self._execute_query(PARCELAS_SQL, params)

    def buscar_parcelamentos_abertos(self, cod_imovel: str | int) -> pd.DataFrame:
        return self._execute_query_with_params(
            BUSCA_LOTES_SQL,
            {"CodImovel": str(cod_imovel).strip()},
        )

    def _execute_query(self, filename: str, params: QueryParameters) -> pd.DataFrame:
        return self._execute_query_with_params(filename, params.as_sql_params())

    def _execute_query_with_params(
        self,
        filename: str,
        params: dict[str, object],
    ) -> pd.DataFrame:
        path = self.query_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"Arquivo SQL nao encontrado: {path}")

        sql = adapt_sql_parameters(path.read_text(encoding="utf-8"))
        with self.engine.connect() as connection:
            return pd.read_sql_query(
                sql=text(sql),
                con=connection,
                params=params,
            )
