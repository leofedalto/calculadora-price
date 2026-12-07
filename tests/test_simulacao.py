from __future__ import annotations

import unittest

import pandas as pd

from src.simulacao import (
    InvalidParcelamentoSelectionError,
    NoOpenParcelamentosError,
    SELECAO_AUTOMATICA,
    SELECAO_MANUAL,
    SelectionRequiredError,
    executar_simulacao_com_lote_resolvido,
    resolver_selecao_parcelamento,
    selecionar_parcelamento_por_indice,
    selecionar_parcelamento_por_lote,
)


class SimulacaoParcelamentoSelectionTest(unittest.TestCase):
    def test_resolver_selecao_rejeita_retorno_vazio(self) -> None:
        with self.assertRaisesRegex(NoOpenParcelamentosError, "Nao existem parcelamentos"):
            resolver_selecao_parcelamento(_parcelamentos([]))

    def test_resolver_selecao_automatica_quando_ha_uma_linha(self) -> None:
        selection = resolver_selecao_parcelamento(
            _parcelamentos([("762720", "PARC. UNICO", 1)])
        )

        self.assertEqual(selection.nr_lote_parc, "762720")
        self.assertEqual(selection.forma_selecao, SELECAO_AUTOMATICA)

    def test_resolver_selecao_exige_escolha_quando_ha_multiplas_linhas(self) -> None:
        with self.assertRaises(SelectionRequiredError):
            resolver_selecao_parcelamento(
                _parcelamentos(
                    [
                        ("762720", "PARC. ANTIGO", 1),
                        ("1017464", "PARC. NOVO", 19),
                    ]
                )
            )

    def test_selecionar_por_indice_rejeita_valor_invalido(self) -> None:
        with self.assertRaisesRegex(InvalidParcelamentoSelectionError, "entre 1 e 2"):
            selecionar_parcelamento_por_indice(
                _parcelamentos(
                    [
                        ("762720", "PARC. ANTIGO", 1),
                        ("1017464", "PARC. NOVO", 19),
                    ]
                ),
                "3",
            )

    def test_selecionar_por_lote_valida_que_lote_pertence_ao_resultado(self) -> None:
        with self.assertRaisesRegex(InvalidParcelamentoSelectionError, "nao foi encontrado"):
            selecionar_parcelamento_por_lote(
                _parcelamentos([("762720", "PARC. ANTIGO", 1)]),
                "999999",
            )

    def test_executar_simulacao_nao_consulta_faturas_quando_nao_ha_parcelamentos(self) -> None:
        repository = FakeRepository()

        with self.assertRaises(NoOpenParcelamentosError):
            executar_simulacao_com_lote_resolvido(repository, "9009403", _parcelamentos([]))

        self.assertEqual(repository.calls, [])

    def test_executar_simulacao_com_linha_unica(self) -> None:
        repository = FakeRepository()

        result, selection = executar_simulacao_com_lote_resolvido(
            repository,
            "9009403",
            _parcelamentos([("762720", "PARC. UNICO", 1)]),
        )

        self.assertEqual(selection.forma_selecao, SELECAO_AUTOMATICA)
        self.assertEqual(repository.calls, [("faturas", "762720"), ("parcelas", "762720")])
        self.assertFalse(result["resumo"].empty)

    def test_executar_simulacao_com_lote_escolhido_entre_multiplas_opcoes(self) -> None:
        repository = FakeRepository()

        result, selection = executar_simulacao_com_lote_resolvido(
            repository,
            "9009403",
            _parcelamentos(
                [
                    ("762720", "PARC. ANTIGO", 1),
                    ("1017464", "PARC. NOVO", 19),
                ]
            ),
            "1017464",
        )

        self.assertEqual(selection.nr_lote_parc, "1017464")
        self.assertEqual(selection.forma_selecao, SELECAO_MANUAL)
        self.assertEqual(repository.calls, [("faturas", "1017464"), ("parcelas", "1017464")])
        self.assertFalse(result["resumo"].empty)


class FakeRepository:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def buscar_faturas(self, params) -> pd.DataFrame:
        self.calls.append(("faturas", params.nr_lote_parc))
        return pd.DataFrame(
            [
                {
                    "CodImovel": params.cod_imovel,
                    "NrLoteParc": params.nr_lote_parc,
                    "OrigemLancto": "F",
                    "MesFaturamento": "202401",
                    "DataVencimento": "2024-01-10",
                    "VlrTarifa": 100,
                    "Acrescimos": 0,
                    "Honorarios": 0,
                }
            ]
        )

    def buscar_parcelas(self, params) -> pd.DataFrame:
        self.calls.append(("parcelas", params.nr_lote_parc))
        return pd.DataFrame(
            [
                {
                    "CodImovel": params.cod_imovel,
                    "NrLoteParc": params.nr_lote_parc,
                    "NrParcela": "1",
                    "DataVencimento": "2024-02-10",
                    "DataPagamento": "2024-02-10",
                    "VlrParcela": 100,
                    "VlrAcrescimoComp": 0,
                    "VlrAcrescimoAtraso": 0,
                    "VlrCobrado": 100,
                    "Situacao": "",
                }
            ]
        )


def _parcelamentos(items: list[tuple[str, str, int]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "CodImovel": "9009403",
                "NrLoteParc": nr_lote_parc,
                "ObservCob": observ_cob,
                "QtdParcelasAbertas": qtd_parcelas,
            }
            for nr_lote_parc, observ_cob, qtd_parcelas in items
        ],
        columns=["CodImovel", "NrLoteParc", "ObservCob", "QtdParcelasAbertas"],
    )


if __name__ == "__main__":
    unittest.main()
