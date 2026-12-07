from __future__ import annotations

from decimal import Decimal
import unittest

import pandas as pd

from src.amortizacao import (
    calcular_prioridade_origem_lancto,
    is_credito_cliente,
    simular_amortizacao,
)
from src.models import MissingColumnError


def _resumo_value(result: dict[str, pd.DataFrame], indicador: str) -> object:
    resumo = result["resumo"]
    return resumo.loc[resumo["Indicador"] == indicador, "Valor"].iloc[0]


class SimularAmortizacaoTest(unittest.TestCase):
    def test_nenhuma_parcela_paga(self) -> None:
        result = simular_amortizacao(
            _faturas([("2024-01-10", 100), ("2024-02-10", 200)]),
            _parcelas([("1", "2024-03-10", None, 120, 20, 0)]),
        )

        self.assertEqual(_resumo_value(result, "PrincipalAmortizado"), Decimal("0.00"))
        self.assertEqual(set(result["faturas_baixadas"]["SituacaoBaixa"]), {"ABERTA"})

    def test_todas_as_parcelas_pagas_quitam_todas_as_faturas(self) -> None:
        result = simular_amortizacao(
            _faturas([("2024-01-10", 100), ("2024-02-10", 200)]),
            _parcelas(
                [
                    ("1", "2024-03-10", "2024-03-10", 120, 20, 0),
                    ("2", "2024-04-10", "2024-04-10", 230, 30, 0),
                ]
            ),
        )

        self.assertEqual(_resumo_value(result, "PrincipalRemanescente"), Decimal("0.00"))
        self.assertEqual(set(result["faturas_baixadas"]["SituacaoBaixa"]), {"LIQUIDADA"})

    def test_amortizacao_deixa_fatura_parcial_e_posterior_aberta(self) -> None:
        result = simular_amortizacao(
            _faturas([("2024-01-10", 100), ("2024-02-10", 200), ("2024-03-10", 150)]),
            _parcelas([("1", "2024-04-10", "2024-04-10", 300, 50, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(list(baixa["SituacaoBaixa"]), ["LIQUIDADA", "PARCIAL", "ABERTA"])
        self.assertEqual(baixa.loc[1, "ValorBaixado"], Decimal("150.00"))
        self.assertEqual(baixa.loc[1, "SaldoRemanescente"], Decimal("50.00"))

    def test_acrescimo_de_atraso_nao_amortiza_principal(self) -> None:
        result = simular_amortizacao(
            _faturas([("2024-01-10", 100)]),
            _parcelas([("1", "2024-03-10", "2024-03-20", 150, 50, 30)]),
        )

        memoria = result["memoria_amortizacao"]
        self.assertEqual(memoria.loc[0, "AmortizacaoPrincipal"], Decimal("100.00"))
        self.assertEqual(_resumo_value(result, "SomaAcrescimosAtrasoPagos"), Decimal("30.00"))

    def test_divergencia_entre_faturas_e_principal_das_parcelas(self) -> None:
        result = simular_amortizacao(
            _faturas([("2024-01-10", 100)]),
            _parcelas([("1", "2024-03-10", None, 110, 20, 0)]),
        )

        self.assertEqual(_resumo_value(result, "StatusValidacaoPrincipal"), "DIVERGENTE")
        self.assertEqual(_resumo_value(result, "DivergenciaPrincipal"), Decimal("-10.00"))

    def test_prioriza_j_antes_de_s_e_demais_origens(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("S", "2019-01-01", 100),
                    ("J", "2021-01-01", 100),
                ]
            ),
            _parcelas([("1", "2024-03-10", "2024-03-10", 100, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(list(baixa["OrigemLancto"]), ["J", "S", "F"])
        self.assertEqual(baixa.loc[0, "SituacaoBaixa"], "LIQUIDADA")
        self.assertEqual(list(baixa["PrioridadeOrigemLancto"]), [1, 2, 3])

    def test_ordena_por_data_dentro_da_mesma_origem(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("J", "2021-01-01", 100),
                    ("J", "2019-01-01", 100),
                    ("J", "2020-01-01", 100),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 100, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(
            [pd.Timestamp(value).strftime("%Y-%m-%d") for value in baixa["DataVencimento"]],
            ["2019-01-01", "2020-01-01", "2021-01-01"],
        )

    def test_origem_nula_ou_desconhecida_fica_apos_j_e_s(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("X", "2018-01-01", 100),
                    (None, "2017-01-01", 100),
                    ("F", "2016-01-01", 100),
                    ("S", "2020-01-01", 100),
                    ("J", "2021-01-01", 100),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 100, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(list(baixa["OrigemLancto"].iloc[:3]), ["J", "S", "F"])
        self.assertTrue(pd.isna(baixa["OrigemLancto"].iloc[3]))
        self.assertEqual(baixa["OrigemLancto"].iloc[4], "X")
        self.assertEqual(list(baixa["PrioridadeOrigemLancto"]), [1, 2, 3, 3, 3])

    def test_amortizacao_parcial_respeita_prioridade(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2018-01-01", 100),
                    ("S", "2020-01-01", 100),
                    ("J", "2021-01-01", 100),
                ]
            ),
            _parcelas([("1", "2024-03-10", "2024-03-10", 150, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(list(baixa["OrigemLancto"]), ["J", "S", "F"])
        self.assertEqual(list(baixa["SituacaoBaixa"]), ["LIQUIDADA", "PARCIAL", "ABERTA"])
        self.assertEqual(baixa.loc[1, "ValorBaixado"], Decimal("50.00"))

    def test_prioridade_nao_altera_total_financeiro_amortizado(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2018-01-01", 100),
                    ("S", "2020-01-01", 100),
                    ("J", "2021-01-01", 100),
                ]
            ),
            _parcelas([("1", "2024-03-10", "2024-03-10", 150, 0, 0)]),
        )

        self.assertEqual(_resumo_value(result, "PrincipalAmortizado"), Decimal("150.00"))
        self.assertEqual(result["faturas_baixadas"]["ValorBaixado"].sum(), Decimal("150.00"))
        self.assertTrue(_resumo_value(result, "CriterioBaixaFaturas"))

    def test_calcular_prioridade_origem_lancto_normaliza_caixa_e_nulos(self) -> None:
        self.assertEqual(calcular_prioridade_origem_lancto(" j "), 1)
        self.assertEqual(calcular_prioridade_origem_lancto("s"), 2)
        self.assertEqual(calcular_prioridade_origem_lancto("F"), 3)
        self.assertEqual(calcular_prioridade_origem_lancto(None), 3)

    def test_erro_amigavel_quando_origem_lancto_ausente(self) -> None:
        faturas = _faturas_com_origem([("F", "2020-01-01", 100)]).drop(columns=["OrigemLancto"])

        with self.assertRaisesRegex(
            MissingColumnError,
            "Coluna obrigatoria ausente nas faturas: OrigemLancto",
        ):
            simular_amortizacao(
                faturas,
                _parcelas([("1", "2024-03-10", "2024-03-10", 100, 0, 0)]),
            )

    def test_erro_amigavel_quando_data_vencimento_ausente(self) -> None:
        faturas = _faturas_com_origem([("F", "2020-01-01", 100)]).drop(
            columns=["DataVencimento"]
        )

        with self.assertRaisesRegex(
            MissingColumnError,
            "Coluna obrigatoria ausente nas faturas: DataVencimento",
        ):
            simular_amortizacao(
                faturas,
                _parcelas([("1", "2024-03-10", "2024-03-10", 100, 0, 0)]),
            )

    def test_credito_reduz_principal_negociado(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("F", "2020-02-01", 80),
                    ("I", "2020-03-01", 30),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 150, 0, 0)]),
        )

        self.assertEqual(_resumo_value(result, "DebitosNegociados"), Decimal("180.00"))
        self.assertEqual(_resumo_value(result, "CreditosCliente"), Decimal("30.00"))
        self.assertEqual(_resumo_value(result, "PrincipalLiquidoNegociado"), Decimal("150.00"))

    def test_credito_nao_aparece_como_fatura(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("I", "2020-03-01", 30),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 70, 0, 0)]),
        )

        self.assertEqual(list(result["creditos_aplicados"]["OrigemLancto"]), ["I"])
        for key in [
            "faturas_liquidadas",
            "faturas_parciais",
            "faturas_em_aberto",
            "faturas_com_saldo_remanescente",
        ]:
            self.assertNotIn("I", set(result[key]["OrigemLancto"]))

    def test_credito_e_aplicado_antes_das_parcelas_pagas(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("F", "2020-02-01", 80),
                    ("I", "2020-03-01", 30),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 150, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(list(baixa["ValorBaixado"]), [Decimal("30.00"), Decimal("0.00")])
        self.assertEqual(
            list(baixa["SaldoRemanescente"]),
            [Decimal("70.00"), Decimal("80.00")],
        )
        self.assertEqual(list(baixa["SituacaoBaixa"]), ["PARCIAL", "ABERTA"])

    def test_credito_mais_parcelas_pagas_formam_total_disponivel_para_baixa(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("F", "2020-02-01", 80),
                    ("I", "2020-03-01", 30),
                ]
            ),
            _parcelas([("1", "2024-03-10", "2024-03-10", 50, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(_resumo_value(result, "TotalDisponivelParaBaixa"), Decimal("80.00"))
        self.assertEqual(list(baixa["ValorBaixado"]), [Decimal("80.00"), Decimal("0.00")])
        self.assertEqual(
            list(baixa["SaldoRemanescente"]),
            [Decimal("20.00"), Decimal("80.00")],
        )
        self.assertEqual(list(baixa["SituacaoBaixa"]), ["PARCIAL", "ABERTA"])

    def test_credito_respeita_ordem_de_baixa_dos_debitos(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("J", "2021-01-01", 50),
                    ("S", "2019-01-01", 70),
                    ("I", "2022-01-01", 60),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 120, 0, 0)]),
        )

        baixa = result["faturas_baixadas"]
        self.assertEqual(list(baixa["OrigemLancto"]), ["J", "S", "F"])
        self.assertEqual(list(baixa["ValorBaixado"]), [Decimal("50.00"), Decimal("10.00"), Decimal("0.00")])

    def test_excesso_de_credito_ou_amortizacao_e_limitado_ao_total_de_debitos(self) -> None:
        result = simular_amortizacao(
            _faturas_com_origem(
                [
                    ("F", "2020-01-01", 100),
                    ("I", "2020-03-01", 150),
                ]
            ),
            _parcelas([("1", "2024-03-10", None, 0, 0, 0)]),
        )

        self.assertEqual(_resumo_value(result, "DebitosNegociados"), Decimal("100.00"))
        self.assertEqual(_resumo_value(result, "CreditosCliente"), Decimal("150.00"))
        self.assertEqual(_resumo_value(result, "TotalDisponivelParaBaixa"), Decimal("150.00"))
        self.assertEqual(_resumo_value(result, "TotalBaixadoNasFaturas"), Decimal("100.00"))
        self.assertEqual(_resumo_value(result, "SaldoRemanescenteTotal"), Decimal("0.00"))
        self.assertEqual(
            _resumo_value(result, "ExcedenteCreditoOuAmortizacao"),
            Decimal("50.00"),
        )
        self.assertTrue(_resumo_value(result, "AlertaExcedenteCreditoOuAmortizacao"))
        self.assertEqual(list(result["faturas_baixadas"]["SituacaoBaixa"]), ["LIQUIDADA"])

    def test_normalizacao_de_origem_lancto_i_como_credito(self) -> None:
        for origem in ["I", "i", " I ", " i "]:
            with self.subTest(origem=origem):
                self.assertTrue(is_credito_cliente(origem))


def _faturas(items: list[tuple[str, int]]) -> pd.DataFrame:
    rows = []
    for index, (vencimento, valor) in enumerate(items, start=1):
        rows.append(
            {
                "CodImovel": "1",
                "NrLoteParc": "10",
                "OrigemLancto": "F",
                "MesFaturamento": f"2024{index:02d}",
                "DataVencimento": vencimento,
                "VlrTarifa": valor,
                "Acrescimos": 0,
                "Honorarios": 0,
            }
        )
    return pd.DataFrame(rows)


def _faturas_com_origem(items: list[tuple[str | None, str, int]]) -> pd.DataFrame:
    rows = []
    for index, (origem, vencimento, valor) in enumerate(items, start=1):
        rows.append(
            {
                "CodImovel": "1",
                "NrLoteParc": "10",
                "OrigemLancto": origem,
                "MesFaturamento": f"2024{index:02d}",
                "DataVencimento": vencimento,
                "VlrTarifa": valor,
                "Acrescimos": 0,
                "Honorarios": 0,
            }
        )
    return pd.DataFrame(rows)


def _parcelas(items: list[tuple[str, str, str | None, int, int, int]]) -> pd.DataFrame:
    rows = []
    for numero, vencimento, pagamento, valor, comp, atraso in items:
        rows.append(
            {
                "CodImovel": "1",
                "NrLoteParc": "10",
                "NrParcela": numero,
                "DataVencimento": vencimento,
                "DataPagamento": pagamento,
                "VlrParcela": valor,
                "VlrAcrescimoComp": comp,
                "VlrAcrescimoAtraso": atraso,
                "VlrCobrado": valor + atraso,
                "Situacao": "",
            }
        )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    unittest.main()
