from __future__ import annotations

from decimal import Decimal

import pandas as pd

try:
    from tabulate import tabulate
except ImportError:  # pragma: no cover - fallback para ambiente sem dependencia
    tabulate = None

from src.amortizacao import to_decimal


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
    "Valor",
}


def format_currency(value: object) -> str:
    amount = to_decimal(value)
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    inteiro, centavos = f"{amount:.2f}".split(".")
    inteiro_formatado = f"{int(inteiro):,}".replace(",", ".")
    return f"{sign}R$ {inteiro_formatado},{centavos}"


def format_dataframe(df: pd.DataFrame, max_rows: int | None = None) -> str:
    if df.empty:
        return "(sem registros)"

    display = df.copy()
    if max_rows is not None and len(display) > max_rows:
        display = display.head(max_rows)

    for column in display.columns:
        if column in MONEY_COLUMNS and _looks_monetary(display[column]):
            display[column] = display[column].map(format_currency)
        elif pd.api.types.is_datetime64_any_dtype(display[column]):
            display[column] = display[column].dt.strftime("%d/%m/%Y").fillna("")

    if tabulate is not None:
        return tabulate(display, headers="keys", tablefmt="github", showindex=False)
    return display.to_string(index=False)


def resumo_to_dict(resumo: pd.DataFrame) -> dict[str, object]:
    return dict(zip(resumo["Indicador"], resumo["Valor"], strict=False))


def print_resumo(resumo: pd.DataFrame) -> None:
    values = resumo_to_dict(resumo)
    nr_lote_parc = values.get("NrLoteParcUtilizado", values.get("NrLoteParc", ""))
    print("\nRESUMO DA NEGOCIACAO")
    print(f"CodImovel: {values.get('CodImovel', '')}")
    print(f"NrLoteParc utilizado: {nr_lote_parc}")
    if values.get("SufixoCodImovel") or values.get("BancoSelecionado"):
        print("Cidade/banco identificado pelo CodImovel:")
        print(f"Sufixo do CodImovel: {values.get('SufixoCodImovel', '')}")
        print(f"Banco selecionado: {values.get('BancoSelecionado', '')}")
    if values.get("FormaSelecaoNrLoteParc"):
        print(f"Forma de selecao: {values.get('FormaSelecaoNrLoteParc', '')}")
    if values.get("QuantidadeParcelamentosAbertos"):
        print(f"Parcelamentos em aberto encontrados: {values.get('QuantidadeParcelamentosAbertos', '')}")
    if values.get("CriterioBaixaFaturas"):
        print(f"Criterio de baixa das faturas: {values.get('CriterioBaixaFaturas', '')}")
    if values.get("DebitosNegociados") is not None:
        print(f"Debitos negociados: {format_currency(values.get('DebitosNegociados', 0))}")
    if values.get("CreditosCliente") is not None:
        print(f"Creditos aplicados: {format_currency(values.get('CreditosCliente', 0))}")
    if values.get("PrincipalLiquidoNegociado") is not None:
        print(
            "Principal liquido negociado: "
            f"{format_currency(values.get('PrincipalLiquidoNegociado', 0))}"
        )
    if values.get("AmortizacaoPrincipalDasParcelasPagas") is not None:
        print(
            "Amortizacao das parcelas pagas: "
            f"{format_currency(values.get('AmortizacaoPrincipalDasParcelasPagas', 0))}"
        )
    if values.get("TotalDisponivelParaBaixa") is not None:
        print(
            "Total disponivel para baixa: "
            f"{format_currency(values.get('TotalDisponivelParaBaixa', 0))}"
        )
    if values.get("SaldoRemanescenteTotal") is not None:
        print(
            "Saldo remanescente: "
            f"{format_currency(values.get('SaldoRemanescenteTotal', 0))}"
        )
    print(f"Quantidade de faturas de debito: {values.get('QuantidadeFaturasDebito', values.get('QuantidadeFaturas', 0))}")
    if values.get("QuantidadeCreditosAplicados"):
        print(f"Quantidade de creditos aplicados: {values.get('QuantidadeCreditosAplicados', 0)}")
    print(f"Quantidade de parcelas: {values.get('QuantidadeParcelas', 0)}")
    print(f"Parcelas pagas: {values.get('ParcelasPagas', 0)}")
    print(f"Parcelas em aberto: {values.get('ParcelasEmAberto', 0)}")
    print(f"Principal negociado: {format_currency(values.get('PrincipalNegociado', 0))}")
    print(f"Principal amortizado por parcelas: {format_currency(values.get('PrincipalAmortizado', 0))}")
    print(f"Principal remanescente: {format_currency(values.get('PrincipalRemanescente', 0))}")
    print(
        "Acrescimos compensatorios totais: "
        f"{format_currency(values.get('SomaAcrescimosCompensatorios', 0))}"
    )
    print(
        "Acrescimos de atraso pagos: "
        f"{format_currency(values.get('SomaAcrescimosAtrasoPagos', 0))}"
    )
    print(f"Faturas liquidadas: {values.get('FaturasLiquidadas', 0)}")
    print(f"Faturas parciais: {values.get('FaturasParciais', 0)}")
    print(f"Faturas abertas: {values.get('FaturasAbertas', 0)}")
    print(f"Validacao principal: {values.get('StatusValidacaoPrincipal', '')}")
    if values.get("StatusValidacaoPrincipal") == "DIVERGENTE":
        print(
            "ALERTA: soma do principal das parcelas difere do principal negociado "
            f"em {format_currency(values.get('DivergenciaPrincipal', 0))}."
        )
    if values.get("AlertaExcedenteCreditoOuAmortizacao"):
        print(f"ALERTA: {values.get('AlertaExcedenteCreditoOuAmortizacao')}")


def print_section(title: str, df: pd.DataFrame) -> None:
    print(f"\n{title}")
    print(format_dataframe(df))


def _looks_monetary(series: pd.Series) -> bool:
    sample = series.dropna().head(5)
    if sample.empty:
        return True
    return all(isinstance(value, Decimal | int | float | str) for value in sample)
