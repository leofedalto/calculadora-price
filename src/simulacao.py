from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

import pandas as pd

from src.amortizacao import simular_amortizacao
from src.config import get_city_code_from_cod_imovel, get_database_name_from_cod_imovel
from src.models import MissingColumnError, QueryParameters, SimulationResult
from src.repository import NegociacaoRepository


NO_OPEN_PARCELAMENTOS_MESSAGE = (
    "Nao existem parcelamentos com parcelas em aberto para o imovel informado."
)

SELECAO_NENHUM = "nenhum"
SELECAO_AUTOMATICA = "automatico"
SELECAO_MANUAL = "manual"

PARCELAMENTOS_REQUIRED_COLUMNS = ["NrLoteParc", "ObservCob", "QtdParcelasAbertas"]


class EmptyQueryResultError(RuntimeError):
    """Erro amigavel para consultas sem dados de entrada."""


class NoOpenParcelamentosError(RuntimeError):
    """Erro emitido quando nao ha parcelamentos em aberto para o CodImovel."""


class SelectionRequiredError(ValueError):
    """Erro emitido quando ha multiplos parcelamentos e nenhuma selecao."""


class InvalidParcelamentoSelectionError(ValueError):
    """Erro emitido quando a selecao nao pertence aos parcelamentos retornados."""


@dataclass(frozen=True)
class ParcelamentoSelection:
    nr_lote_parc: str
    forma_selecao: str
    row: dict[str, Any]


def validar_cod_imovel(cod_imovel: str | int | None) -> str:
    """Valida e normaliza CodImovel antes de qualquer consulta."""

    cod_imovel_clean = str(cod_imovel or "").strip()
    if not cod_imovel_clean:
        raise ValueError("Informe o CodImovel.")
    if not cod_imovel_clean.isdigit():
        raise ValueError("O CodImovel deve conter apenas numeros.")
    if len(cod_imovel_clean) < 2:
        raise ValueError("O CodImovel deve possuir ao menos dois digitos.")
    try:
        get_database_name_from_cod_imovel(cod_imovel_clean)
    except ValueError as exc:
        raise ValueError(
            "Nao foi possivel identificar a cidade pelos dois ultimos digitos do CodImovel."
        ) from exc
    return cod_imovel_clean


def buscar_parcelamentos_abertos(source: object, cod_imovel: str | int) -> pd.DataFrame:
    repository = _as_repository(source)
    parcelamentos = repository.buscar_parcelamentos_abertos(cod_imovel)
    validar_colunas_parcelamentos(parcelamentos)
    return parcelamentos


def resolver_selecao_parcelamento(
    parcelamentos: pd.DataFrame,
    nr_lote_parc: str | int | None = None,
) -> ParcelamentoSelection:
    """Resolve o lote automaticamente ou valida a escolha manual."""

    if parcelamentos.empty:
        raise NoOpenParcelamentosError(NO_OPEN_PARCELAMENTOS_MESSAGE)

    validar_colunas_parcelamentos(parcelamentos)
    if len(parcelamentos) == 1:
        row = parcelamentos.iloc[0]
        return ParcelamentoSelection(
            nr_lote_parc=_normalize_lote_value(row["NrLoteParc"]),
            forma_selecao=SELECAO_AUTOMATICA,
            row=row.to_dict(),
        )

    if nr_lote_parc is None or str(nr_lote_parc).strip() == "":
        raise SelectionRequiredError(
            "Foram encontrados multiplos parcelamentos. Escolha uma negociacao para simular."
        )

    return selecionar_parcelamento_por_lote(parcelamentos, nr_lote_parc)


def selecionar_parcelamento_por_indice(
    parcelamentos: pd.DataFrame,
    escolha: str | int,
) -> ParcelamentoSelection:
    validar_colunas_parcelamentos(parcelamentos)
    total = len(parcelamentos)
    try:
        indice = int(str(escolha).strip())
    except ValueError as exc:
        raise InvalidParcelamentoSelectionError(
            f"Escolha invalida. Informe um numero entre 1 e {total}."
        ) from exc

    if indice < 1 or indice > total:
        raise InvalidParcelamentoSelectionError(
            f"Escolha invalida. Informe um numero entre 1 e {total}."
        )

    row = parcelamentos.reset_index(drop=True).iloc[indice - 1]
    return ParcelamentoSelection(
        nr_lote_parc=_normalize_lote_value(row["NrLoteParc"]),
        forma_selecao=SELECAO_MANUAL,
        row=row.to_dict(),
    )


def selecionar_parcelamento_por_lote(
    parcelamentos: pd.DataFrame,
    nr_lote_parc: str | int,
) -> ParcelamentoSelection:
    validar_colunas_parcelamentos(parcelamentos)
    nr_lote_parc_clean = _normalize_lote_value(nr_lote_parc)
    matches = parcelamentos[
        parcelamentos["NrLoteParc"].map(_normalize_lote_value) == nr_lote_parc_clean
    ]
    if matches.empty:
        raise InvalidParcelamentoSelectionError(
            "O NrLoteParc selecionado nao foi encontrado entre os parcelamentos em aberto."
        )

    row = matches.iloc[0]
    return ParcelamentoSelection(
        nr_lote_parc=nr_lote_parc_clean,
        forma_selecao=SELECAO_MANUAL,
        row=row.to_dict(),
    )


def executar_simulacao_por_lote(
    source: object,
    cod_imovel: str | int,
    nr_lote_parc: str | int,
) -> SimulationResult:
    repository = _as_repository(source)
    params = QueryParameters(
        cod_imovel=str(cod_imovel).strip(),
        nr_lote_parc=_normalize_lote_value(nr_lote_parc),
    )

    faturas_df = repository.buscar_faturas(params)
    if faturas_df.empty:
        raise EmptyQueryResultError("Nenhuma fatura de origem foi encontrada para a negociacao.")

    parcelas_df = repository.buscar_parcelas(params)
    if parcelas_df.empty:
        raise EmptyQueryResultError("Nenhuma parcela foi encontrada para a negociacao.")

    return simular_amortizacao(faturas_df, parcelas_df)


def executar_simulacao_com_lote_resolvido(
    source: object,
    cod_imovel: str | int,
    parcelamentos: pd.DataFrame,
    nr_lote_parc: str | int | None = None,
) -> tuple[SimulationResult, ParcelamentoSelection]:
    selection = resolver_selecao_parcelamento(parcelamentos, nr_lote_parc)
    result = executar_simulacao_por_lote(source, cod_imovel, selection.nr_lote_parc)
    return result, selection


def build_simulation_metadata(
    cod_imovel: str,
    nr_lote_parc: str = "",
    *,
    quantidade_parcelamentos: int = 0,
    forma_selecao: str = SELECAO_NENHUM,
) -> dict[str, str]:
    city_code = get_city_code_from_cod_imovel(cod_imovel)
    db_name = get_database_name_from_cod_imovel(cod_imovel)
    return {
        "cod_imovel": cod_imovel,
        "nr_lote_parc": nr_lote_parc,
        "city_code": city_code,
        "db_name": db_name,
        "quantidade_parcelamentos": str(quantidade_parcelamentos),
        "forma_selecao": forma_selecao,
        "forma_selecao_descricao": format_selection_origin(forma_selecao),
    }


def add_metadata_to_resumo(result: SimulationResult, metadata: dict[str, str]) -> None:
    selection_summary = pd.DataFrame(
        [
            {"Indicador": "SufixoCodImovel", "Valor": metadata["city_code"]},
            {"Indicador": "BancoSelecionado", "Valor": metadata["db_name"]},
            {
                "Indicador": "QuantidadeParcelamentosAbertos",
                "Valor": metadata.get("quantidade_parcelamentos", "0"),
            },
            {"Indicador": "NrLoteParcUtilizado", "Valor": metadata.get("nr_lote_parc", "")},
            {
                "Indicador": "FormaSelecaoNrLoteParc",
                "Valor": metadata.get("forma_selecao_descricao", ""),
            },
        ]
    )
    result["resumo"] = pd.concat([selection_summary, result["resumo"]], ignore_index=True)


def format_selection_origin(forma_selecao: str) -> str:
    if forma_selecao == SELECAO_AUTOMATICA:
        return "automatico"
    if forma_selecao == SELECAO_MANUAL:
        return "selecionado pelo usuario"
    return "nenhum"


def validar_colunas_parcelamentos(parcelamentos: pd.DataFrame) -> None:
    if parcelamentos.empty:
        return

    missing = [column for column in PARCELAMENTOS_REQUIRED_COLUMNS if column not in parcelamentos]
    if missing:
        missing_text = ", ".join(missing)
        available = ", ".join(str(column) for column in parcelamentos.columns) or "nenhuma coluna"
        raise MissingColumnError(
            "Colunas obrigatorias ausentes no retorno de parcelamentos em aberto: "
            f"{missing_text}. Colunas recebidas: {available}."
        )


def format_parcelamento_option(row: pd.Series | dict[str, Any]) -> str:
    nr_lote_parc = _normalize_lote_value(row.get("NrLoteParc", ""))
    qtd = row.get("QtdParcelasAbertas", "")
    observacao = str(row.get("ObservCob", "") or "").strip()
    parcela_label = "parcela em aberto" if str(qtd) == "1" else "parcelas em aberto"
    if observacao:
        return f"NrLoteParc {nr_lote_parc} - {qtd} {parcela_label} - {observacao}"
    return f"NrLoteParc {nr_lote_parc} - {qtd} {parcela_label}"


def _normalize_lote_value(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    text_value = str(value).strip()
    if re.fullmatch(r"\d+\.0", text_value):
        return text_value[:-2]
    return text_value


def _as_repository(source: object) -> Any:
    repository_methods = ("buscar_parcelamentos_abertos", "buscar_faturas", "buscar_parcelas")
    if any(hasattr(source, method) for method in repository_methods):
        return source
    return NegociacaoRepository(source)  # type: ignore[arg-type]
