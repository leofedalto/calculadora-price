from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
import unicodedata

import pandas as pd

from src.models import MissingColumnError, SimulationResult


ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PAID_STATUSES = {"PAGA", "PAGO", "BAIXADA", "BAIXADO", "LIQUIDADA", "LIQUIDADO"}
CRITERIO_BAIXA_FATURAS = (
    "OrigemLancto J, depois S, depois demais origens; dentro de cada grupo, "
    "DataVencimento crescente."
)
ALERTA_EXCEDENTE_CREDITO_OU_AMORTIZACAO = (
    "Atencao: o total disponivel para baixa excede o total de debitos negociados. "
    "Verificar possivel credito remanescente ou inconsistencia na composicao do acordo."
)

FATURA_ALIASES = {
    "CodImovel": ["CodImovel", "cod_imovel"],
    "NrLoteParc": ["NrLoteParc", "nr_lote_parc"],
    "OrigemLancto": ["OrigemLancto", "OrigemLancamento", "OrigemLanctoCobranca"],
    "MesFaturamento": ["MesFaturamento", "MesRef", "Referencia"],
    "DataVencimento": ["DataVencimento", "DtVencimento", "Vencimento"],
    "VlrTarifa": ["VlrTarifa", "ValorTarifa", "Tarifa"],
    "Acrescimos": ["Acrescimos", "VlrAcrescimo", "VlrAcrescimos", "VlrAcrescimoCob"],
    "Honorarios": ["Honorarios", "VlrHonorarios", "VlrJudicialCob", "VlrRemuneracao"],
}

PARCELA_ALIASES = {
    "CodImovel": ["CodImovel", "cod_imovel"],
    "NrLoteParc": ["NrLoteParc", "nr_lote_parc"],
    "NrParcela": ["NrParcela", "NumeroParcela", "Parcela"],
    "DataVencimento": ["DataVencimento", "DtVencimento", "Vencimento"],
    "DataPagamento": ["DataPagamento", "DtPagamento", "DataCobranca", "Pagamento"],
    "VlrParcela": ["VlrParcela", "ValorParcela"],
    "VlrAcrescimoComp": ["VlrAcrescimoComp", "AcrescimoComp", "JurosComp"],
    "VlrAcrescimoAtraso": [
        "VlrAcrescimoAtraso",
        "Acrescimos_Atraso_Parcela",
        "AcrescimosAtrasoParcela",
        "VlrAcrescimoCob",
        "AcrescimoAtraso",
    ],
    "VlrCobrado": ["VlrCobrado", "ValorCobrado", "VlrPago", "ValorPago"],
    "Situacao": ["Situacao", "Status", "SituacaoPagamento"],
}

FATURA_REQUIRED = [
    "CodImovel",
    "NrLoteParc",
    "OrigemLancto",
    "MesFaturamento",
    "DataVencimento",
    "VlrTarifa",
    "Acrescimos",
    "Honorarios",
]

PARCELA_REQUIRED = [
    "CodImovel",
    "NrLoteParc",
    "NrParcela",
    "DataVencimento",
    "DataPagamento",
    "VlrParcela",
    "VlrAcrescimoComp",
    "VlrAcrescimoAtraso",
    "VlrCobrado",
]

FATURA_MONEY_COLUMNS = ["VlrTarifa", "Acrescimos", "Honorarios"]
PARCELA_MONEY_COLUMNS = [
    "VlrParcela",
    "VlrAcrescimoComp",
    "VlrAcrescimoAtraso",
    "VlrCobrado",
]

BAIXA_COLUMNS = [
    "OrdemBaixa",
    "MesFaturamento",
    "DataVencimento",
    "OrigemLancto",
    "PrioridadeOrigemLancto",
    "VlrTarifa",
    "Acrescimos",
    "Honorarios",
    "SaldoFatura",
    "ValorBaixado",
    "SaldoRemanescente",
    "SituacaoBaixa",
]
CREDITOS_COLUMNS = [
    "CodImovel",
    "NrLoteParc",
    "OrigemLancto",
    "MesFaturamento",
    "DataVencimento",
    "VlrTarifa",
    "Acrescimos",
    "Honorarios",
    "SaldoLancamento",
    "ValorCreditoAplicado",
]


def simular_amortizacao(faturas_df: pd.DataFrame, parcelas_df: pd.DataFrame) -> SimulationResult:
    """Calcula a memoria de amortizacao e a baixa priorizada das faturas."""

    lancamentos = _prepare_faturas(faturas_df)
    faturas, creditos = _split_debitos_creditos(lancamentos)
    creditos_aplicados = _build_creditos_aplicados(creditos)
    parcelas = _prepare_parcelas(parcelas_df)

    debitos_negociados = _sum_decimal(faturas["SaldoFatura"])
    creditos_cliente = _sum_decimal(creditos_aplicados["ValorCreditoAplicado"])
    principal_liquido_negociado = money(debitos_negociados - creditos_cliente)
    soma_principal_parcelas = _sum_decimal(
        _positive_decimal(row["VlrParcela"] - row["VlrAcrescimoComp"])
        for _, row in parcelas.iterrows()
    )

    parcelas_memoria = _build_memoria_parcelas(parcelas, _positive_decimal(principal_liquido_negociado))
    amortizacao_principal_paga = _sum_decimal(parcelas_memoria["AmortizacaoPrincipal"])
    total_disponivel_para_baixa = money(creditos_cliente + amortizacao_principal_paga)
    total_baixado_nas_faturas = min(total_disponivel_para_baixa, debitos_negociados)
    saldo_remanescente_total = _positive_decimal(debitos_negociados - total_baixado_nas_faturas)
    excedente_credito_ou_amortizacao = _positive_decimal(
        total_disponivel_para_baixa - debitos_negociados
    )
    principal_amortizado = min(amortizacao_principal_paga, _positive_decimal(principal_liquido_negociado))
    principal_remanescente = _positive_decimal(
        principal_liquido_negociado - amortizacao_principal_paga
    )

    faturas_baixadas = _build_baixa_faturas(faturas, total_disponivel_para_baixa)
    faturas_em_aberto = faturas_baixadas[
        faturas_baixadas["SituacaoBaixa"].isin(["PARCIAL", "ABERTA"])
    ].reset_index(drop=True)
    faturas_com_saldo_remanescente = faturas_baixadas[
        faturas_baixadas["SaldoRemanescente"].map(to_decimal) > ZERO
    ].reset_index(drop=True)

    resumo = _build_resumo(
        faturas=faturas,
        creditos_aplicados=creditos_aplicados,
        parcelas=parcelas_memoria,
        faturas_baixadas=faturas_baixadas,
        debitos_negociados=debitos_negociados,
        creditos_cliente=creditos_cliente,
        principal_liquido_negociado=principal_liquido_negociado,
        soma_principal_parcelas=soma_principal_parcelas,
        amortizacao_principal_paga=amortizacao_principal_paga,
        total_disponivel_para_baixa=total_disponivel_para_baixa,
        total_baixado_nas_faturas=total_baixado_nas_faturas,
        saldo_remanescente_total=saldo_remanescente_total,
        excedente_credito_ou_amortizacao=excedente_credito_ou_amortizacao,
        principal_amortizado=principal_amortizado,
        principal_remanescente=principal_remanescente,
    )

    return {
        "resumo": resumo,
        "faturas_origem": faturas,
        "creditos_aplicados": creditos_aplicados,
        "parcelas": parcelas_memoria,
        "memoria_amortizacao": parcelas_memoria,
        "faturas_baixadas": faturas_baixadas,
        "faturas_em_aberto": faturas_em_aberto,
        "faturas_com_saldo_remanescente": faturas_com_saldo_remanescente,
        "faturas_liquidadas": faturas_baixadas[
            faturas_baixadas["SituacaoBaixa"] == "LIQUIDADA"
        ].reset_index(drop=True),
        "faturas_parciais": faturas_baixadas[
            faturas_baixadas["SituacaoBaixa"] == "PARCIAL"
        ].reset_index(drop=True),
        "faturas_abertas": faturas_baixadas[
            faturas_baixadas["SituacaoBaixa"] == "ABERTA"
        ].reset_index(drop=True),
    }


def _prepare_faturas(df: pd.DataFrame) -> pd.DataFrame:
    faturas = _normalize_columns(df, FATURA_ALIASES, FATURA_REQUIRED, "faturas")
    for column in FATURA_MONEY_COLUMNS:
        faturas[column] = faturas[column].map(to_decimal)

    faturas["DataVencimento"] = _to_datetime(faturas["DataVencimento"])
    faturas["PrioridadeOrigemLancto"] = faturas["OrigemLancto"].map(
        calcular_prioridade_origem_lancto
    )
    faturas["SaldoLancamento"] = faturas.apply(
        lambda row: money(row["VlrTarifa"] + row["Acrescimos"] + row["Honorarios"]),
        axis=1,
    )
    faturas["SaldoFatura"] = faturas["SaldoLancamento"]
    return faturas.reset_index(drop=True)


def _split_debitos_creditos(faturas: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    creditos_mask = faturas["OrigemLancto"].map(is_credito_cliente)
    creditos = faturas.loc[creditos_mask].reset_index(drop=True)
    debitos = faturas.loc[~creditos_mask].copy()
    debitos = _sort_faturas_para_baixa(debitos)
    return debitos, creditos


def _build_creditos_aplicados(creditos: pd.DataFrame) -> pd.DataFrame:
    if creditos.empty:
        return pd.DataFrame(columns=CREDITOS_COLUMNS)

    result = creditos.copy()
    result["ValorCreditoAplicado"] = result["SaldoLancamento"]
    return result[[column for column in CREDITOS_COLUMNS if column in result.columns]]


def is_credito_cliente(origem_lancto: object) -> bool:
    return normalizar_origem_lancto(origem_lancto) == "I"


def normalizar_origem_lancto(origem_lancto: object) -> str:
    try:
        if pd.isna(origem_lancto):
            return ""
    except (TypeError, ValueError):
        pass
    return str(origem_lancto or "").strip().upper()


def _sort_faturas_para_baixa(faturas: pd.DataFrame) -> pd.DataFrame:
    return faturas.sort_values(
        by=["PrioridadeOrigemLancto", "DataVencimento", "MesFaturamento"],
        na_position="last",
        kind="mergesort",
    ).reset_index(drop=True)


def calcular_prioridade_origem_lancto(origem_lancto: object) -> int:
    origem = normalizar_origem_lancto(origem_lancto)
    if origem == "J":
        return 1
    if origem == "S":
        return 2
    return 3


def _prepare_parcelas(df: pd.DataFrame) -> pd.DataFrame:
    parcelas = _normalize_columns(df, PARCELA_ALIASES, PARCELA_REQUIRED, "parcelas")
    for column in PARCELA_MONEY_COLUMNS:
        parcelas[column] = parcelas[column].map(to_decimal)

    for column in ["DataVencimento", "DataPagamento"]:
        parcelas[column] = _to_datetime(parcelas[column])

    if "Situacao" not in parcelas.columns:
        parcelas["Situacao"] = ""

    parcelas["_OrdemParcela"] = pd.to_numeric(parcelas["NrParcela"], errors="coerce")
    parcelas = parcelas.sort_values(
        by=["_OrdemParcela", "DataVencimento"],
        na_position="last",
    ).drop(columns=["_OrdemParcela"])

    parcelas["ParcelaPaga"] = parcelas.apply(_is_paid_installment, axis=1)
    return parcelas.reset_index(drop=True)


def _build_memoria_parcelas(parcelas: pd.DataFrame, principal_negociado: Decimal) -> pd.DataFrame:
    memoria = parcelas.copy()
    memoria["AmortizacaoPrincipal"] = memoria.apply(_calculate_installment_amortization, axis=1)

    accumulated = ZERO
    accumulated_values: list[Decimal] = []
    remaining_values: list[Decimal] = []
    for value in memoria["AmortizacaoPrincipal"]:
        accumulated = min(principal_negociado, money(accumulated + value))
        accumulated_values.append(accumulated)
        remaining_values.append(_positive_decimal(principal_negociado - accumulated))

    memoria["PrincipalAmortizadoAcumulado"] = accumulated_values
    memoria["PrincipalRemanescente"] = remaining_values

    ordered_columns = [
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
    trailing_columns = [column for column in memoria.columns if column not in ordered_columns]
    return memoria[ordered_columns + trailing_columns]


def _build_baixa_faturas(faturas: pd.DataFrame, amortizacao_disponivel: Decimal) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    available = amortizacao_disponivel

    for index, row in faturas.iterrows():
        saldo = row["SaldoFatura"]
        if available <= ZERO:
            valor_baixado = ZERO
            saldo_remanescente = saldo
            situacao = "ABERTA"
        elif available >= saldo:
            valor_baixado = saldo
            saldo_remanescente = ZERO
            situacao = "LIQUIDADA"
            available = money(available - saldo)
        else:
            valor_baixado = available
            saldo_remanescente = money(saldo - available)
            situacao = "PARCIAL"
            available = ZERO

        rows.append(
            {
                "OrdemBaixa": index + 1,
                "MesFaturamento": row["MesFaturamento"],
                "DataVencimento": row["DataVencimento"],
                "OrigemLancto": row["OrigemLancto"],
                "PrioridadeOrigemLancto": row["PrioridadeOrigemLancto"],
                "VlrTarifa": row["VlrTarifa"],
                "Acrescimos": row["Acrescimos"],
                "Honorarios": row["Honorarios"],
                "SaldoFatura": saldo,
                "ValorBaixado": valor_baixado,
                "SaldoRemanescente": saldo_remanescente,
                "SituacaoBaixa": situacao,
            }
        )

    return pd.DataFrame(rows, columns=BAIXA_COLUMNS)


def _build_resumo(
    *,
    faturas: pd.DataFrame,
    creditos_aplicados: pd.DataFrame,
    parcelas: pd.DataFrame,
    faturas_baixadas: pd.DataFrame,
    debitos_negociados: Decimal,
    creditos_cliente: Decimal,
    principal_liquido_negociado: Decimal,
    soma_principal_parcelas: Decimal,
    amortizacao_principal_paga: Decimal,
    total_disponivel_para_baixa: Decimal,
    total_baixado_nas_faturas: Decimal,
    saldo_remanescente_total: Decimal,
    excedente_credito_ou_amortizacao: Decimal,
    principal_amortizado: Decimal,
    principal_remanescente: Decimal,
) -> pd.DataFrame:
    total_parcelas_pagas = int(parcelas["ParcelaPaga"].sum())
    total_parcelas_abertas = int((~parcelas["ParcelaPaga"]).sum())
    divergencia = money(soma_principal_parcelas - principal_liquido_negociado)
    validacao = "OK" if abs(divergencia) <= CENT else "DIVERGENTE"
    fatura_corte = _describe_cut_invoice(faturas_baixadas)
    alerta_excedente = (
        ALERTA_EXCEDENTE_CREDITO_OU_AMORTIZACAO
        if excedente_credito_ou_amortizacao > ZERO
        else ""
    )

    resumo_rows = [
        ("CodImovel", _first_non_null(faturas, creditos_aplicados, parcelas, column="CodImovel")),
        ("NrLoteParc", _first_non_null(faturas, creditos_aplicados, parcelas, column="NrLoteParc")),
        ("CriterioBaixaFaturas", CRITERIO_BAIXA_FATURAS),
        ("DebitosNegociados", debitos_negociados),
        ("CreditosCliente", creditos_cliente),
        ("PrincipalLiquidoNegociado", principal_liquido_negociado),
        ("AmortizacaoPrincipalDasParcelasPagas", amortizacao_principal_paga),
        ("TotalDisponivelParaBaixa", total_disponivel_para_baixa),
        ("TotalBaixadoNasFaturas", total_baixado_nas_faturas),
        ("SaldoRemanescenteTotal", saldo_remanescente_total),
        ("ExcedenteCreditoOuAmortizacao", excedente_credito_ou_amortizacao),
        ("QuantidadeCreditosAplicados", len(creditos_aplicados)),
        ("QuantidadeFaturasDebito", len(faturas)),
        ("AlertaExcedenteCreditoOuAmortizacao", alerta_excedente),
        ("QuantidadeFaturas", len(faturas)),
        ("QuantidadeParcelas", len(parcelas)),
        ("ParcelasPagas", total_parcelas_pagas),
        ("ParcelasEmAberto", total_parcelas_abertas),
        ("TotalParcelas", _sum_decimal(parcelas["VlrParcela"])),
        ("TotalParcelasPagas", _sum_decimal(parcelas.loc[parcelas["ParcelaPaga"], "VlrParcela"])),
        ("TotalParcelasEmAberto", _sum_decimal(parcelas.loc[~parcelas["ParcelaPaga"], "VlrParcela"])),
        ("PrincipalNegociado", principal_liquido_negociado),
        ("SomaPrincipalParcelas", soma_principal_parcelas),
        ("DivergenciaPrincipal", divergencia),
        ("StatusValidacaoPrincipal", validacao),
        ("SomaAcrescimosCompensatorios", _sum_decimal(parcelas["VlrAcrescimoComp"])),
        ("SomaAcrescimosAtraso", _sum_decimal(parcelas["VlrAcrescimoAtraso"])),
        (
            "SomaAcrescimosAtrasoPagos",
            _sum_decimal(parcelas.loc[parcelas["ParcelaPaga"], "VlrAcrescimoAtraso"]),
        ),
        ("PrincipalAmortizado", principal_amortizado),
        ("PrincipalRemanescente", principal_remanescente),
        ("AmortizacaoExcedente", excedente_credito_ou_amortizacao),
        ("FaturaCorte", fatura_corte),
        ("FaturasLiquidadas", int((faturas_baixadas["SituacaoBaixa"] == "LIQUIDADA").sum())),
        ("FaturasParciais", int((faturas_baixadas["SituacaoBaixa"] == "PARCIAL").sum())),
        ("FaturasAbertas", int((faturas_baixadas["SituacaoBaixa"] == "ABERTA").sum())),
    ]
    return pd.DataFrame(resumo_rows, columns=["Indicador", "Valor"])


def _calculate_installment_amortization(row: pd.Series) -> Decimal:
    if not bool(row["ParcelaPaga"]):
        return ZERO

    # Primeira versao: VlrCobrado nao altera a amortizacao. A regra usa o valor
    # da parcela menos os juros compensatorios; acrescimo de atraso nao amortiza.
    return _positive_decimal(row["VlrParcela"] - row["VlrAcrescimoComp"])


def _is_paid_installment(row: pd.Series) -> bool:
    paid_by_date = pd.notna(row.get("DataPagamento"))
    status = _normalize_status(row.get("Situacao", ""))
    return paid_by_date or status in PAID_STATUSES


def _normalize_columns(
    df: pd.DataFrame,
    aliases: dict[str, list[str]],
    required_columns: list[str],
    source_name: str,
) -> pd.DataFrame:
    normalized_lookup = {_normalize_identifier(column): column for column in df.columns}
    renamed: dict[str, str] = {}

    for target, candidates in aliases.items():
        if target in df.columns:
            continue
        for candidate in candidates:
            original = normalized_lookup.get(_normalize_identifier(candidate))
            if original is not None:
                renamed[original] = target
                break

    normalized = df.rename(columns=renamed).copy()
    missing = [column for column in required_columns if column not in normalized.columns]
    if missing:
        missing_text = ", ".join(missing)
        if source_name == "faturas":
            for required_column in ("OrigemLancto", "DataVencimento"):
                if required_column in missing:
                    raise MissingColumnError(
                        f"Coluna obrigatoria ausente nas faturas: {required_column}"
                    )
        available = ", ".join(str(column) for column in df.columns) or "nenhuma coluna"
        raise MissingColumnError(
            f"Colunas obrigatorias ausentes no retorno de {source_name}: {missing_text}. "
            f"Colunas recebidas: {available}."
        )
    return normalized


def _normalize_identifier(value: object) -> str:
    text_value = unicodedata.normalize("NFKD", str(value))
    text_value = "".join(char for char in text_value if not unicodedata.combining(char))
    return re.sub(r"[^a-zA-Z0-9]", "", text_value).lower()


def _normalize_status(value: object) -> str:
    if pd.isna(value):
        return ""
    text_value = unicodedata.normalize("NFKD", str(value).strip().upper())
    return "".join(char for char in text_value if not unicodedata.combining(char))


def _to_datetime(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, errors="coerce", dayfirst=True, format="mixed")


def to_decimal(value: object) -> Decimal:
    """Converte valores numericos ou monetarios para Decimal, tratando nulos como zero."""

    if value is None or pd.isna(value):
        return ZERO
    if isinstance(value, Decimal):
        return money(value)

    text_value = str(value).strip()
    if text_value == "":
        return ZERO
    text_value = text_value.replace("R$", "").replace(" ", "")

    if "," in text_value:
        text_value = text_value.replace(".", "").replace(",", ".")

    try:
        return money(Decimal(text_value))
    except InvalidOperation as exc:
        raise ValueError(f"Valor monetario invalido: {value!r}") from exc


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _positive_decimal(value: Decimal) -> Decimal:
    return max(money(value), ZERO)


def _sum_decimal(values: object) -> Decimal:
    total = ZERO
    for value in values:
        total += to_decimal(value)
    return money(total)


def _first_non_null(*dataframes: pd.DataFrame, column: str) -> object:
    for dataframe in dataframes:
        if column in dataframe.columns:
            series = dataframe[column].dropna()
            if not series.empty:
                return series.iloc[0]
    return ""


def _describe_cut_invoice(faturas_baixadas: pd.DataFrame) -> str:
    parcial = faturas_baixadas[faturas_baixadas["SituacaoBaixa"] == "PARCIAL"]
    if parcial.empty:
        return ""

    row = parcial.iloc[0]
    vencimento = row["DataVencimento"]
    vencimento_text = ""
    if pd.notna(vencimento):
        vencimento_text = pd.Timestamp(vencimento).strftime("%d/%m/%Y")
    return (
        f"Ordem {row['OrdemBaixa']} - Mes {row['MesFaturamento']} - "
        f"Origem {row['OrigemLancto']} - Vencimento {vencimento_text}"
    )
