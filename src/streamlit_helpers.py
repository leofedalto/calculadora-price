from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from src.formatter import format_currency, resumo_to_dict
from src.simulacao import (
    add_metadata_to_resumo as add_simulation_metadata_to_resumo,
    build_simulation_metadata,
    validar_cod_imovel,
)


MONEY_COLUMNS = {
    "VlrTarifa",
    "Acrescimos",
    "Honorarios",
    "SaldoFatura",
    "SaldoLancamento",
    "ValorBaixado",
    "ValorCreditoAplicado",
    "SaldoRemanescente",
    "VlrParcela",
    "VlrAcrescimoComp",
    "VlrAcrescimoAtraso",
    "VlrCobrado",
    "AmortizacaoPrincipal",
    "PrincipalAmortizadoAcumulado",
    "PrincipalRemanescente",
}


def validate_inputs(cod_imovel: str) -> str:
    """Valida e normaliza CodImovel antes de qualquer consulta ao banco."""

    return validar_cod_imovel(cod_imovel)


def build_metadata(
    cod_imovel: str,
    nr_lote_parc: str = "",
    *,
    quantidade_parcelamentos: int = 0,
    forma_selecao: str = "nenhum",
) -> dict[str, str]:
    return build_simulation_metadata(
        cod_imovel,
        nr_lote_parc,
        quantidade_parcelamentos=quantidade_parcelamentos,
        forma_selecao=forma_selecao,
    )


def add_metadata_to_resumo(result: dict[str, pd.DataFrame], metadata: dict[str, str]) -> None:
    add_simulation_metadata_to_resumo(result, metadata)


def resumo_values(result: dict[str, pd.DataFrame]) -> dict[str, Any]:
    return resumo_to_dict(result["resumo"])


def faturas_com_saldo_remanescente(result: dict[str, pd.DataFrame]) -> pd.DataFrame:
    baixadas = result.get("faturas_baixadas", pd.DataFrame())
    if baixadas.empty or "SaldoRemanescente" not in baixadas.columns:
        return pd.DataFrame()
    mask = baixadas["SaldoRemanescente"].map(_as_decimal) > Decimal("0.00")
    return baixadas.loc[mask].reset_index(drop=True)


def select_existing_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    selected = [column for column in columns if column in df.columns]
    if not selected:
        return df
    return df[selected].copy()


def format_dataframe_for_display(df: pd.DataFrame) -> pd.DataFrame:
    """Cria uma copia formatada apenas para exibicao na interface."""

    display = df.copy()
    for column in display.columns:
        if column in MONEY_COLUMNS:
            display[column] = display[column].map(format_currency)
    return display


def format_metric_value(value: object) -> str:
    if isinstance(value, Decimal):
        return format_currency(value)
    return str(value)


def _as_decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if pd.isna(value):
        return Decimal("0.00")
    return Decimal(str(value))
