from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pandas as pd
from sqlalchemy.exc import SQLAlchemyError

from src.config import BASE_DIR, OUTPUT_DIR, get_city_code_from_cod_imovel, get_database_name_from_cod_imovel
from src.database import create_engine_from_env
from src.formatter import print_resumo, print_section
from src.models import MissingColumnError
from src.repository import NegociacaoRepository
from src.simulacao import (
    EmptyQueryResultError,
    NO_OPEN_PARCELAMENTOS_MESSAGE,
    SELECAO_NENHUM,
    add_metadata_to_resumo,
    build_simulation_metadata,
    buscar_parcelamentos_abertos,
    executar_simulacao_por_lote,
    resolver_selecao_parcelamento,
    selecionar_parcelamento_por_indice,
    validar_cod_imovel,
)


CSV_OUTPUTS = {
    "faturas_origem.csv": "faturas_origem",
    "parcelas_negociacao.csv": "parcelas",
    "memoria_amortizacao.csv": "memoria_amortizacao",
    "faturas_baixadas.csv": "faturas_baixadas",
    "faturas_liquidadas.csv": "faturas_liquidadas",
    "faturas_parciais.csv": "faturas_parciais",
    "faturas_em_aberto.csv": "faturas_em_aberto",
    "faturas_com_saldo_remanescente.csv": "faturas_com_saldo_remanescente",
    "creditos_aplicados.csv": "creditos_aplicados",
    "resumo_negociacao.csv": "resumo",
}
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "app_cli.log"


def run() -> None:
    """Ponto de entrada da aplicacao CLI."""

    logger = setup_logger()
    cod_imovel = _prompt_cod_imovel()
    city_code = get_city_code_from_cod_imovel(cod_imovel)
    db_name = get_database_name_from_cod_imovel(cod_imovel)
    print("\nBanco identificado:")
    print(f"Sufixo do CodImovel: {city_code}")
    print(f"Banco selecionado: {db_name}")

    metadata = build_simulation_metadata(cod_imovel, quantidade_parcelamentos=0)
    try:
        engine = create_engine_from_env(db_name=db_name)
        repository = NegociacaoRepository(engine)

        print("\nBuscando parcelamentos com parcelas em aberto...")
        parcelamentos = buscar_parcelamentos_abertos(repository, cod_imovel)
        quantidade = len(parcelamentos)
        _log_parcelamentos(logger, metadata, quantidade, SELECAO_NENHUM, "")

        if parcelamentos.empty:
            print(f"\n{NO_OPEN_PARCELAMENTOS_MESSAGE}")
            return

        if quantidade == 1:
            selection = resolver_selecao_parcelamento(parcelamentos)
            print("\nParcelamento em aberto identificado automaticamente:")
            _print_parcelamento(selection.row)
        else:
            print(f"\nForam encontrados {quantidade} parcelamentos com parcelas em aberto:")
            _print_parcelamentos(parcelamentos)
            selection = _prompt_parcelamento_selection(parcelamentos)

        metadata = build_simulation_metadata(
            cod_imovel,
            selection.nr_lote_parc,
            quantidade_parcelamentos=quantidade,
            forma_selecao=selection.forma_selecao,
        )
        _log_parcelamentos(
            logger,
            metadata,
            quantidade,
            selection.forma_selecao,
            selection.nr_lote_parc,
        )

        print("\nConsultando faturas de origem e parcelas da negociacao...")
        result = executar_simulacao_por_lote(repository, cod_imovel, selection.nr_lote_parc)
        add_metadata_to_resumo(result, metadata)
        output_dir = export_csvs(result, OUTPUT_DIR)
        _log_simulation_success(logger, metadata, result)
    except FileNotFoundError as exc:
        print("\nArquivo SQL necessario nao encontrado. Verifique a pasta query.")
        _log_simulation_error(logger, metadata, exc)
        return
    except (EmptyQueryResultError, MissingColumnError, ValueError) as exc:
        print(f"\n{exc}")
        _log_simulation_error(logger, metadata, exc)
        return
    except SQLAlchemyError as exc:
        print("\nNao foi possivel conectar ou executar as consultas no banco selecionado.")
        _log_simulation_error(logger, metadata, exc)
        return

    print_resumo(result["resumo"])
    print_section("FATURAS DE ORIGEM", result["faturas_origem"])
    print_section("PARCELAS DA NEGOCIACAO", result["parcelas"])
    print_section("MEMORIA DE AMORTIZACAO", result["memoria_amortizacao"])
    print_section("FATURAS LIQUIDADAS", result["faturas_liquidadas"])
    print_section("FATURAS PARCIALMENTE LIQUIDADAS", result["faturas_parciais"])
    print_section("FATURAS TOTALMENTE EM ABERTO", result["faturas_abertas"])
    if not result["creditos_aplicados"].empty:
        print_section("CREDITOS APLICADOS NA NEGOCIACAO", result["creditos_aplicados"])

    print("\nArquivos gerados em:")
    print(output_dir)


def export_csvs(result: dict[str, pd.DataFrame], output_dir: Path = OUTPUT_DIR) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, key in CSV_OUTPUTS.items():
        dataframe = result[key]
        dataframe.to_csv(output_dir / filename, index=False, encoding="utf-8-sig")
    return output_dir


def _prompt_required(message: str) -> str:
    while True:
        value = input(message).strip()
        if value:
            return value
        print("Valor obrigatorio. Tente novamente.")


def _prompt_cod_imovel() -> str:
    while True:
        value = _prompt_required("Informe o CodImovel: ")
        try:
            return validar_cod_imovel(value)
        except ValueError as exc:
            print(f"{exc} Tente novamente.")


def _prompt_parcelamento_selection(parcelamentos: pd.DataFrame):
    total = len(parcelamentos)
    while True:
        escolha = input(f"\nEscolha a negociacao para simular [1-{total}]: ").strip()
        try:
            return selecionar_parcelamento_por_indice(parcelamentos, escolha)
        except ValueError as exc:
            print(exc)


def _print_parcelamentos(parcelamentos: pd.DataFrame) -> None:
    for index, row in parcelamentos.reset_index(drop=True).iterrows():
        print(f"\n[{index + 1}] NrLoteParc: {row.get('NrLoteParc', '')}")
        _print_parcelamento(row.to_dict(), indent="    ", show_lote=False)


def _print_parcelamento(
    row: dict[str, object] | pd.Series,
    indent: str = "",
    *,
    show_lote: bool = True,
) -> None:
    if show_lote:
        print(f"{indent}NrLoteParc: {row.get('NrLoteParc', '')}")
    print(f"{indent}Parcelas abertas: {row.get('QtdParcelasAbertas', '')}")
    print(f"{indent}Observacao: {str(row.get('ObservCob', '') or '').strip()}")


def setup_logger() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("app_cli")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger


def _log_parcelamentos(
    logger: logging.Logger,
    metadata: dict[str, str],
    quantidade: int,
    forma_selecao: str,
    nr_lote_parc: str,
) -> None:
    logger.info(
        "parcelamentos cod_imovel=%s suffix=%s db=%s quantidade=%s nr_lote_parc=%s forma=%s",
        metadata.get("cod_imovel", ""),
        metadata.get("city_code", ""),
        metadata.get("db_name", ""),
        quantidade,
        nr_lote_parc,
        forma_selecao,
    )


def _log_simulation_success(
    logger: logging.Logger,
    metadata: dict[str, str],
    result: dict[str, pd.DataFrame],
) -> None:
    logger.info(
        "success cod_imovel=%s nr_lote_parc=%s suffix=%s db=%s quantidade=%s forma=%s "
        "faturas=%s parcelas=%s",
        metadata.get("cod_imovel", ""),
        metadata.get("nr_lote_parc", ""),
        metadata.get("city_code", ""),
        metadata.get("db_name", ""),
        metadata.get("quantidade_parcelamentos", ""),
        metadata.get("forma_selecao", ""),
        len(result.get("faturas_origem", [])),
        len(result.get("parcelas", [])),
    )


def _log_simulation_error(
    logger: logging.Logger,
    metadata: dict[str, str],
    exc: Exception,
) -> None:
    logger.exception(
        "error cod_imovel=%s nr_lote_parc=%s suffix=%s db=%s quantidade=%s forma=%s message=%s",
        metadata.get("cod_imovel", ""),
        metadata.get("nr_lote_parc", ""),
        metadata.get("city_code", ""),
        metadata.get("db_name", ""),
        metadata.get("quantidade_parcelamentos", ""),
        metadata.get("forma_selecao", ""),
        str(exc),
    )
