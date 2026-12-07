from __future__ import annotations

from decimal import Decimal
import unittest

import pandas as pd

from src.streamlit_helpers import (
    build_metadata,
    faturas_com_saldo_remanescente,
    format_dataframe_for_display,
    validate_inputs,
)


class StreamlitHelpersTest(unittest.TestCase):
    def test_validate_inputs_remove_espacos(self) -> None:
        self.assertEqual(validate_inputs(" 9009403 "), "9009403")

    def test_validate_inputs_rejeita_cod_imovel_vazio(self) -> None:
        with self.assertRaisesRegex(ValueError, "Informe o CodImovel"):
            validate_inputs("")

    def test_validate_inputs_rejeita_cod_imovel_nao_numerico(self) -> None:
        with self.assertRaisesRegex(ValueError, "apenas numeros"):
            validate_inputs("90094A3")

    def test_validate_inputs_rejeita_sufixo_nao_mapeado(self) -> None:
        with self.assertRaisesRegex(ValueError, "Nao foi possivel identificar"):
            validate_inputs("9009408")

    def test_build_metadata(self) -> None:
        metadata = build_metadata(
            "9009403",
            "708546",
            quantidade_parcelamentos=2,
            forma_selecao="manual",
        )

        self.assertEqual(metadata["city_code"], "03")
        self.assertEqual(metadata["db_name"], "cclpjve")
        self.assertEqual(metadata["nr_lote_parc"], "708546")
        self.assertEqual(metadata["quantidade_parcelamentos"], "2")
        self.assertEqual(metadata["forma_selecao_descricao"], "selecionado pelo usuario")

    def test_faturas_com_saldo_remanescente_filtra_parcial_e_aberta(self) -> None:
        result = {
            "faturas_baixadas": pd.DataFrame(
                [
                    {"SaldoRemanescente": Decimal("0.00"), "SituacaoBaixa": "LIQUIDADA"},
                    {"SaldoRemanescente": Decimal("10.00"), "SituacaoBaixa": "PARCIAL"},
                    {"SaldoRemanescente": Decimal("50.00"), "SituacaoBaixa": "ABERTA"},
                ]
            )
        }

        saldo = faturas_com_saldo_remanescente(result)

        self.assertEqual(list(saldo["SituacaoBaixa"]), ["PARCIAL", "ABERTA"])

    def test_format_dataframe_for_display_preserva_colunas_de_data(self) -> None:
        df = pd.DataFrame(
            {
                "DataVencimento": pd.to_datetime(["2024-02-10", "2024-01-10"]),
                "SaldoFatura": [Decimal("10.00"), Decimal("20.00")],
            }
        )

        display = format_dataframe_for_display(df)

        self.assertTrue(pd.api.types.is_datetime64_any_dtype(display["DataVencimento"]))
        self.assertEqual(display.loc[0, "SaldoFatura"], "R$ 10,00")


if __name__ == "__main__":
    unittest.main()
