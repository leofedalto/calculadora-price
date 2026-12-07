from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from typing import Any

import pandas as pd
from sqlalchemy.exc import SQLAlchemyError
import streamlit as st

from src.config import BASE_DIR
from src.database import create_engine_from_env
from src.exportacao import dataframe_to_csv_bytes, dataframe_to_excel_bytes
from src.models import MissingColumnError
from src.repository import NegociacaoRepository
from src.simulacao import (
    EmptyQueryResultError,
    NO_OPEN_PARCELAMENTOS_MESSAGE,
    SELECAO_AUTOMATICA,
    SELECAO_MANUAL,
    SELECAO_NENHUM,
    buscar_parcelamentos_abertos,
    executar_simulacao_por_lote,
    format_parcelamento_option,
    resolver_selecao_parcelamento,
    selecionar_parcelamento_por_lote,
)
from src.streamlit_helpers import (
    add_metadata_to_resumo,
    build_metadata,
    faturas_com_saldo_remanescente,
    format_dataframe_for_display,
    format_metric_value,
    resumo_values,
    select_existing_columns,
    validate_inputs,
)


LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "app_streamlit.log"
ANALYSIS_STATE_KEYS = [
    "cod_imovel",
    "db_name",
    "sufixo_cod_imovel",
    "parcelamentos_encontrados",
    "nr_lote_parc_selecionado",
    "forma_selecao",
    "resultado_simulacao",
    "metadata",
]

FATURAS_COLUMNS = [
    "OrdemBaixa",
    "MesFaturamento",
    "DataVencimento",
    "OrigemLancto",
    "PrioridadeOrigemLancto",
    "VlrTarifa",
    "Acrescimos",
    "Honorarios",
    "SaldoFatura",
]
PARCELAS_COLUMNS = [
    "NrParcela",
    "DataVencimento",
    "DataPagamento",
    "VlrParcela",
    "VlrAcrescimoComp",
    "VlrAcrescimoAtraso",
    "VlrCobrado",
    "ParcelaPaga",
    "AmortizacaoPrincipal",
]
MEMORIA_COLUMNS = [
    "NrParcela",
    "DataVencimento",
    "DataPagamento",
    "VlrParcela",
    "VlrAcrescimoComp",
    "VlrAcrescimoAtraso",
    "VlrCobrado",
    "ParcelaPaga",
    "AmortizacaoPrincipal",
    "PrincipalAmortizadoAcumulado",
    "PrincipalRemanescente",
]
BAIXA_COLUMNS = [
    "OrdemBaixa",
    "MesFaturamento",
    "DataVencimento",
    "OrigemLancto",
    "PrioridadeOrigemLancto",
    "SaldoFatura",
    "ValorBaixado",
    "SaldoRemanescente",
    "SituacaoBaixa",
]
CREDITOS_COLUMNS = [
    "OrigemLancto",
    "MesFaturamento",
    "DataVencimento",
    "VlrTarifa",
    "Acrescimos",
    "Honorarios",
    "SaldoLancamento",
    "ValorCreditoAplicado",
]


def main() -> None:
    st.set_page_config(
        page_title="Simulacao de Amortizacao",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    logger = setup_logger()
    render_header()

    submitted, cod_imovel = render_input_form()
    if st.button("Limpar analise", type="secondary"):
        clear_analysis_state()
        st.rerun()

    if submitted:
        handle_parcelamento_search(cod_imovel, logger)

    if st.session_state.get("cod_imovel") and st.session_state.get("db_name"):
        render_database_info(
            {
                "city_code": st.session_state["sufixo_cod_imovel"],
                "db_name": st.session_state["db_name"],
            }
        )

    parcelamentos = st.session_state.get("parcelamentos_encontrados")
    if isinstance(parcelamentos, pd.DataFrame):
        render_parcelamento_selection(parcelamentos, logger)

    result = st.session_state.get("resultado_simulacao")
    metadata = st.session_state.get("metadata")
    if result and metadata:
        render_metrics(result, metadata)
        render_tabs(result, metadata)


def render_header() -> None:
    st.title("Simulação de Amortização de Acordo")
    st.write(
        "Ferramenta interna para análise de faturas negociadas, parcelas pagas "
        "e saldo remanescente por metodologia de amortização cronológica."
    )


def render_input_form() -> tuple[bool, str]:
    with st.form("busca_parcelamentos"):
        cod_imovel = st.text_input("CodImovel", placeholder="Ex.: 9009403")
        submitted = st.form_submit_button("Buscar parcelamentos em aberto", type="primary")
    return submitted, cod_imovel


def handle_parcelamento_search(cod_imovel: str, logger: logging.Logger) -> None:
    try:
        cod_imovel_clean = validate_inputs(cod_imovel)
    except ValueError as exc:
        st.error(str(exc))
        return

    metadata = build_metadata(cod_imovel_clean)
    clear_analysis_state()
    st.session_state["cod_imovel"] = cod_imovel_clean
    st.session_state["sufixo_cod_imovel"] = metadata["city_code"]
    st.session_state["db_name"] = metadata["db_name"]

    try:
        with st.spinner("Buscando parcelamentos com parcelas em aberto..."):
            engine = create_engine_from_env(db_name=metadata["db_name"])
            repository = NegociacaoRepository(engine)
            parcelamentos = buscar_parcelamentos_abertos(repository, cod_imovel_clean)

        st.session_state["parcelamentos_encontrados"] = parcelamentos
        quantidade = len(parcelamentos)
        log_parcelamentos_search(logger, metadata, quantidade, SELECAO_NENHUM, "")

        if quantidade == 1:
            st.success("Foi encontrado 1 parcelamento com parcelas em aberto.")
        elif quantidade > 1:
            st.success(f"Foram encontrados {quantidade} parcelamentos com parcelas em aberto.")
    except FileNotFoundError as exc:
        st.error("Arquivo SQL necessario nao encontrado. Verifique a pasta query.")
        log_simulation_error(logger, metadata, exc)
    except MissingColumnError as exc:
        st.error(str(exc))
        log_simulation_error(logger, metadata, exc)
    except SQLAlchemyError as exc:
        st.error("Nao foi possivel conectar ou executar a consulta no banco selecionado.")
        log_simulation_error(logger, metadata, exc)
    except Exception as exc:  # pragma: no cover - protecao da UI
        st.error(
            "Nao foi possivel buscar os parcelamentos em aberto. "
            "Verifique os dados informados ou contate a TI."
        )
        log_simulation_error(logger, metadata, exc)


def render_parcelamento_selection(parcelamentos: pd.DataFrame, logger: logging.Logger) -> None:
    if parcelamentos.empty:
        st.info(NO_OPEN_PARCELAMENTOS_MESSAGE)
        return

    if len(parcelamentos) == 1:
        selection = resolver_selecao_parcelamento(parcelamentos)
        st.session_state["nr_lote_parc_selecionado"] = selection.nr_lote_parc
        st.session_state["forma_selecao"] = SELECAO_AUTOMATICA
        st.info(
            "Parcelamento em aberto identificado automaticamente.\n\n"
            f"NrLoteParc: **{selection.nr_lote_parc}**\n\n"
            f"Parcelas abertas: **{selection.row.get('QtdParcelasAbertas', '')}**\n\n"
            f"Observacao: {str(selection.row.get('ObservCob', '') or '').strip()}"
        )
        if st.button("Executar simulacao", type="primary"):
            handle_simulation(logger)
        return

    display_columns = ["CodImovel", "NrLoteParc", "ObservCob", "QtdParcelasAbertas"]
    st.markdown("#### Parcelamentos encontrados")
    st.dataframe(
        parcelamentos[[column for column in display_columns if column in parcelamentos.columns]],
        width="stretch",
        hide_index=True,
    )

    options = list(range(len(parcelamentos)))
    selected_index = st.selectbox(
        "Escolha a negociacao para simular",
        options=options,
        format_func=lambda index: format_parcelamento_option(parcelamentos.iloc[index]),
    )
    selected_row = parcelamentos.iloc[selected_index]
    selection = selecionar_parcelamento_por_lote(parcelamentos, selected_row.get("NrLoteParc", ""))
    st.session_state["nr_lote_parc_selecionado"] = selection.nr_lote_parc
    st.session_state["forma_selecao"] = SELECAO_MANUAL

    if st.button("Executar simulacao da negociacao selecionada", type="primary"):
        handle_simulation(logger)


def handle_simulation(logger: logging.Logger) -> None:
    cod_imovel = st.session_state.get("cod_imovel", "")
    db_name = st.session_state.get("db_name", "")
    nr_lote_parc = st.session_state.get("nr_lote_parc_selecionado", "")
    forma_selecao = st.session_state.get("forma_selecao", SELECAO_NENHUM)
    parcelamentos = st.session_state.get("parcelamentos_encontrados")

    if not isinstance(parcelamentos, pd.DataFrame) or parcelamentos.empty:
        st.warning("Busque um parcelamento em aberto antes de executar a simulacao.")
        return
    if not nr_lote_parc:
        st.warning("Selecione uma negociacao antes de executar a simulacao.")
        return

    metadata = build_metadata(
        cod_imovel,
        nr_lote_parc,
        quantidade_parcelamentos=len(parcelamentos),
        forma_selecao=forma_selecao,
    )

    try:
        selecionar_parcelamento_por_lote(parcelamentos, nr_lote_parc)
        with st.spinner("Consultando banco e calculando amortizacao..."):
            engine = create_engine_from_env(db_name=db_name)
            repository = NegociacaoRepository(engine)
            result = executar_simulacao_por_lote(repository, cod_imovel, nr_lote_parc)
            add_metadata_to_resumo(result, metadata)
            result["faturas_com_saldo_remanescente"] = faturas_com_saldo_remanescente(result)

        st.session_state["resultado_simulacao"] = result
        st.session_state["metadata"] = metadata
        log_simulation_success(logger, metadata, result)
        st.success("Simulacao concluida com sucesso.")
    except EmptyQueryResultError as exc:
        st.warning(str(exc))
        log_simulation_error(logger, metadata, exc)
    except MissingColumnError as exc:
        st.error(str(exc))
        log_simulation_error(logger, metadata, exc)
    except ValueError as exc:
        st.warning(str(exc))
        log_simulation_error(logger, metadata, exc)
    except SQLAlchemyError as exc:
        st.error("Nao foi possivel conectar ou executar as consultas no banco selecionado.")
        log_simulation_error(logger, metadata, exc)
    except Exception as exc:  # pragma: no cover - protecao da UI
        st.error(
            "Nao foi possivel concluir a simulacao. "
            "Verifique os dados informados ou contate a TI."
        )
        log_simulation_error(logger, metadata, exc)


def clear_analysis_state() -> None:
    for key in ANALYSIS_STATE_KEYS:
        st.session_state.pop(key, None)


def render_database_info(metadata: dict[str, str]) -> None:
    st.info(
        "Cidade/banco identificado:\n\n"
        f"- Sufixo do CodImovel: **{metadata['city_code']}**\n"
        f"- Banco selecionado: **{metadata['db_name']}**"
    )


def render_metrics(result: dict[str, pd.DataFrame], metadata: dict[str, str]) -> None:
    values = resumo_values(result)
    st.subheader("Indicadores da negociação")

    row_1 = st.columns(6)
    row_1[0].metric("Banco selecionado", metadata["db_name"])
    row_1[1].metric("Faturas debito", values.get("QuantidadeFaturasDebito", 0))
    row_1[2].metric("Creditos", values.get("QuantidadeCreditosAplicados", 0))
    row_1[3].metric("Parcelas", values.get("QuantidadeParcelas", 0))
    row_1[4].metric("Parcelas pagas", values.get("ParcelasPagas", 0))
    row_1[5].metric("Parcelas em aberto", values.get("ParcelasEmAberto", 0))

    row_2 = st.columns(6)
    row_2[0].metric("Debitos negociados", format_metric_value(values.get("DebitosNegociados", 0)))
    row_2[1].metric("Creditos aplicados", format_metric_value(values.get("CreditosCliente", 0)))
    row_2[2].metric("Principal liquido", format_metric_value(values.get("PrincipalLiquidoNegociado", 0)))
    row_2[3].metric(
        "Amortizacao parcelas",
        format_metric_value(values.get("AmortizacaoPrincipalDasParcelasPagas", 0)),
    )
    row_2[4].metric(
        "Disponivel baixa",
        format_metric_value(values.get("TotalDisponivelParaBaixa", 0)),
    )
    row_2[5].metric(
        "Saldo remanescente",
        format_metric_value(values.get("SaldoRemanescenteTotal", 0)),
    )

    row_3 = st.columns(6)
    row_3[0].metric("Total baixado", format_metric_value(values.get("TotalBaixadoNasFaturas", 0)))
    row_3[1].metric("Faturas liquidadas", values.get("FaturasLiquidadas", 0))
    row_3[2].metric("Faturas parciais", values.get("FaturasParciais", 0))
    row_3[3].metric("Faturas abertas", values.get("FaturasAbertas", 0))
    row_3[4].metric(
        "Excedente",
        format_metric_value(values.get("ExcedenteCreditoOuAmortizacao", 0)),
    )
    row_3[5].metric("Status validacao", values.get("StatusValidacaoPrincipal", ""))


def render_tabs(result: dict[str, pd.DataFrame], metadata: dict[str, str]) -> None:
    tab_names = [
        "Resumo",
        "Faturas de Origem",
        "Parcelas",
        "Memoria de Amortizacao",
        "Faturas Liquidadas",
        "Faturas Parciais",
        "Faturas em Aberto",
    ]
    show_creditos = not result.get("creditos_aplicados", pd.DataFrame()).empty
    if show_creditos:
        tab_names.append("Creditos Aplicados")
    tab_names.append("Exportacoes")
    tabs = st.tabs(tab_names)

    tab_index = 0
    with tabs[tab_index]:
        render_summary_tab(result, metadata)
    tab_index += 1
    with tabs[tab_index]:
        render_dataframe("Faturas de origem", result["faturas_origem"], FATURAS_COLUMNS)
    tab_index += 1
    with tabs[tab_index]:
        render_installments_dataframe(result["parcelas"])
    tab_index += 1
    with tabs[tab_index]:
        st.caption(
            "AmortizacaoPrincipal = VlrParcela - VlrAcrescimoComp. "
            "Acrescimo de atraso nao amortiza principal."
        )
        st.caption(
            "Criterio de baixa das faturas: "
            f"{resumo_values(result).get('CriterioBaixaFaturas', '')}"
        )
        render_dataframe("Memoria de amortizacao", result["memoria_amortizacao"], MEMORIA_COLUMNS)
    tab_index += 1
    with tabs[tab_index]:
        render_dataframe("Faturas liquidadas", result["faturas_liquidadas"], BAIXA_COLUMNS)
    tab_index += 1
    with tabs[tab_index]:
        if result["faturas_parciais"].empty:
            st.info("Nenhuma fatura parcialmente liquidada.")
        else:
            render_dataframe("Faturas parcialmente liquidadas", result["faturas_parciais"], BAIXA_COLUMNS)
    tab_index += 1
    with tabs[tab_index]:
        saldo = result["faturas_com_saldo_remanescente"]
        render_dataframe("Faturas com saldo remanescente", saldo, BAIXA_COLUMNS)
    tab_index += 1
    if show_creditos:
        with tabs[tab_index]:
            render_dataframe(
                "Creditos aplicados na negociacao",
                result["creditos_aplicados"],
                CREDITOS_COLUMNS,
            )
        tab_index += 1
    with tabs[tab_index]:
        render_exports_tab(result)


def render_summary_tab(result: dict[str, pd.DataFrame], metadata: dict[str, str]) -> None:
    values = resumo_values(result)

    st.markdown("#### Dados de entrada")
    st.write(f"CodImovel: **{metadata['cod_imovel']}**")
    st.write(f"NrLoteParc utilizado: **{metadata['nr_lote_parc']}**")
    st.write(f"Sufixo do CodImovel: **{metadata['city_code']}**")
    st.write(f"Banco selecionado: **{metadata['db_name']}**")
    st.write(f"Forma de selecao: **{metadata.get('forma_selecao_descricao', '')}**")
    st.write(
        "Parcelamentos em aberto encontrados: "
        f"**{metadata.get('quantidade_parcelamentos', '0')}**"
    )
    st.write(f"Criterio de baixa das faturas: **{values.get('CriterioBaixaFaturas', '')}**")

    st.markdown("#### Resumo financeiro")
    financial = pd.DataFrame(
        [
            ("Debitos negociados", format_metric_value(values.get("DebitosNegociados", 0))),
            ("Creditos aplicados", format_metric_value(values.get("CreditosCliente", 0))),
            (
                "Principal liquido negociado",
                format_metric_value(values.get("PrincipalLiquidoNegociado", 0)),
            ),
            (
                "Amortizacao das parcelas pagas",
                format_metric_value(values.get("AmortizacaoPrincipalDasParcelasPagas", 0)),
            ),
            (
                "Total disponivel para baixa",
                format_metric_value(values.get("TotalDisponivelParaBaixa", 0)),
            ),
            (
                "Total baixado nas faturas",
                format_metric_value(values.get("TotalBaixadoNasFaturas", 0)),
            ),
            ("Saldo remanescente", format_metric_value(values.get("SaldoRemanescenteTotal", 0))),
            (
                "Excedente credito/amortizacao",
                format_metric_value(values.get("ExcedenteCreditoOuAmortizacao", 0)),
            ),
            ("Total das parcelas", format_metric_value(values.get("TotalParcelas", 0))),
            (
                "Acrescimos compensatorios totais",
                format_metric_value(values.get("SomaAcrescimosCompensatorios", 0)),
            ),
            (
                "Acrescimos de atraso pagos",
                format_metric_value(values.get("SomaAcrescimosAtrasoPagos", 0)),
            ),
        ],
        columns=["Indicador", "Valor"],
    )
    st.dataframe(financial, width="stretch", hide_index=True)

    st.markdown("#### Resumo operacional")
    operational = pd.DataFrame(
        [
            ("Quantidade de faturas de debito", values.get("QuantidadeFaturasDebito", 0)),
            ("Quantidade de creditos aplicados", values.get("QuantidadeCreditosAplicados", 0)),
            ("Quantidade de parcelas", values.get("QuantidadeParcelas", 0)),
            ("Parcelas pagas", values.get("ParcelasPagas", 0)),
            ("Parcelas abertas", values.get("ParcelasEmAberto", 0)),
            ("Faturas liquidadas", values.get("FaturasLiquidadas", 0)),
            ("Faturas parcialmente liquidadas", values.get("FaturasParciais", 0)),
            ("Faturas abertas", values.get("FaturasAbertas", 0)),
        ],
        columns=["Indicador", "Valor"],
    )
    st.dataframe(operational, width="stretch", hide_index=True)

    render_alerts(values)


def render_alerts(values: dict[str, object]) -> None:
    alerts: list[str] = []
    if values.get("StatusValidacaoPrincipal") == "DIVERGENTE":
        alerts.append(
            "Divergência entre o principal das faturas e o principal das parcelas: "
            f"{format_metric_value(values.get('DivergenciaPrincipal', 0))}."
        )
    if values.get("ParcelasPagas", 0) == 0:
        alerts.append("Nenhuma parcela paga foi identificada.")
    if values.get("FaturasParciais", 0):
        alerts.append("Existe fatura parcialmente liquidada.")
    if values.get("ExcedenteCreditoOuAmortizacao", 0):
        alerts.append(str(values.get("AlertaExcedenteCreditoOuAmortizacao", "")))

    if alerts:
        st.markdown("#### Alertas")
        for alert in alerts:
            st.warning(alert)


def render_dataframe(title: str, df: pd.DataFrame, columns: list[str] | None = None) -> None:
    st.markdown(f"#### {title}")
    if df.empty:
        st.info("Sem registros para exibir.")
        return

    selected = select_existing_columns(df, columns or list(df.columns))
    display = format_dataframe_for_display(selected)
    st.dataframe(
        display,
        width="stretch",
        hide_index=True,
        column_config=build_column_config(display),
    )


def render_installments_dataframe(df: pd.DataFrame) -> None:
    st.markdown("#### Parcelas da negociação")
    selected = select_existing_columns(df, PARCELAS_COLUMNS)
    display = format_dataframe_for_display(selected)

    def highlight_paid(row: pd.Series) -> list[str]:
        paid = bool(row.get("ParcelaPaga", False))
        color = "color: #2e7d32" if paid else "color: #f57c00"
        return [color for _ in row]

    st.dataframe(
        display.style.apply(highlight_paid, axis=1),
        width="stretch",
        hide_index=True,
        column_config=build_column_config(display),
    )


def build_column_config(df: pd.DataFrame) -> dict[str, Any]:
    config: dict[str, Any] = {}
    for column in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[column]):
            config[column] = st.column_config.DatetimeColumn(
                column,
                format="DD/MM/YYYY",
            )
    return config


def render_exports_tab(result: dict[str, pd.DataFrame]) -> None:
    st.markdown("#### Downloads")
    exports = {
        "resumo_negociacao.csv": result["resumo"],
        "faturas_origem.csv": result["faturas_origem"],
        "parcelas_negociacao.csv": result["parcelas"],
        "memoria_amortizacao.csv": result["memoria_amortizacao"],
        "faturas_liquidadas.csv": result["faturas_liquidadas"],
        "faturas_parciais.csv": result["faturas_parciais"],
        "faturas_em_aberto.csv": result["faturas_abertas"],
        "faturas_com_saldo_remanescente.csv": result["faturas_com_saldo_remanescente"],
        "creditos_aplicados.csv": result["creditos_aplicados"],
    }

    for filename, dataframe in exports.items():
        st.download_button(
            label=f"Baixar {filename}",
            data=dataframe_to_csv_bytes(dataframe),
            file_name=filename,
            mime="text/csv",
            key=f"download_{filename}",
        )

    excel_sheets = {
        "Resumo": result["resumo"],
        "Faturas Origem": result["faturas_origem"],
        "Parcelas": result["parcelas"],
        "Memoria Amortizacao": result["memoria_amortizacao"],
        "Liquidadas": result["faturas_liquidadas"],
        "Parciais": result["faturas_parciais"],
        "Em Aberto": result["faturas_abertas"],
        "Saldo Remanescente": result["faturas_com_saldo_remanescente"],
        "Creditos Aplicados": result["creditos_aplicados"],
    }
    st.download_button(
        label="Baixar relatorio_amortizacao.xlsx",
        data=dataframe_to_excel_bytes(excel_sheets),
        file_name="relatorio_amortizacao.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="download_excel",
    )


def setup_logger() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("app_streamlit")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        )
        logger.addHandler(handler)
    return logger


def log_simulation_success(
    logger: logging.Logger,
    metadata: dict[str, str],
    result: dict[str, pd.DataFrame],
) -> None:
    logger.info(
        "success cod_imovel=%s nr_lote_parc=%s suffix=%s db=%s quantidade=%s forma=%s "
        "faturas=%s parcelas=%s",
        metadata["cod_imovel"],
        metadata["nr_lote_parc"],
        metadata["city_code"],
        metadata["db_name"],
        metadata.get("quantidade_parcelamentos", ""),
        metadata.get("forma_selecao", ""),
        len(result.get("faturas_origem", [])),
        len(result.get("parcelas", [])),
    )


def log_parcelamentos_search(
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


def log_simulation_error(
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


if __name__ == "__main__":
    main()
