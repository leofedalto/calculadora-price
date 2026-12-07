from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


class AmortizacaoError(Exception):
    """Erro de negocio ou preparacao da simulacao."""


class MissingColumnError(AmortizacaoError):
    """Erro emitido quando uma coluna obrigatoria nao foi retornada pelo SQL."""


@dataclass(frozen=True)
class QueryParameters:
    cod_imovel: str
    nr_lote_parc: str

    def as_sql_params(self) -> dict[str, Any]:
        return {
            "CodImovel": self.cod_imovel,
            "NrLoteParc": self.nr_lote_parc,
        }


SimulationResult = dict[str, pd.DataFrame]
