from __future__ import annotations

import unittest

from sqlalchemy import create_engine, text

from src.repository import NegociacaoRepository


class RepositoryParcelamentosTest(unittest.TestCase):
    def test_buscar_parcelamentos_abertos_retorna_vazio(self) -> None:
        repository = _repository_with_rows([])

        result = repository.buscar_parcelamentos_abertos("9009403")

        self.assertTrue(result.empty)

    def test_buscar_parcelamentos_abertos_retorna_uma_linha(self) -> None:
        repository = _repository_with_rows(
            [
                ("9009403", "762720", "PARC. TESTE", "P", "1"),
                ("9009403", "762720", "PARC. TESTE", "P", "2"),
            ]
        )

        result = repository.buscar_parcelamentos_abertos("9009403")

        self.assertEqual(len(result), 1)
        self.assertEqual(str(result.loc[0, "NrLoteParc"]), "762720")
        self.assertEqual(result.loc[0, "QtdParcelasAbertas"], 2)

    def test_buscar_parcelamentos_abertos_retorna_multiplas_linhas(self) -> None:
        repository = _repository_with_rows(
            [
                ("9009403", "762720", "PARC. ANTIGO", "P", "1"),
                ("9009403", "1017464", "PARC. NOVO", "P", "2"),
                ("9009403", "1017464", "PARC. NOVO", "P", "3"),
                ("9009403", "999999", "IGNORADO", "F", "4"),
            ]
        )

        result = repository.buscar_parcelamentos_abertos("9009403")

        self.assertEqual(len(result), 2)
        self.assertEqual(set(result["NrLoteParc"].astype(str)), {"762720", "1017464"})


def _repository_with_rows(rows: list[tuple[str, str, str, str, str]]) -> NegociacaoRepository:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE Cobranca (
                    CodImovel TEXT,
                    NrLoteParc TEXT,
                    ObservCob TEXT,
                    OrigemLancto TEXT,
                    NrCobranca TEXT
                )
                """
            )
        )
        for row in rows:
            connection.execute(
                text(
                    """
                    INSERT INTO Cobranca
                        (CodImovel, NrLoteParc, ObservCob, OrigemLancto, NrCobranca)
                    VALUES
                        (:cod_imovel, :nr_lote_parc, :observ_cob, :origem, :nr_cobranca)
                    """
                ),
                {
                    "cod_imovel": row[0],
                    "nr_lote_parc": row[1],
                    "observ_cob": row[2],
                    "origem": row[3],
                    "nr_cobranca": row[4],
                },
            )

    return NegociacaoRepository(engine)


if __name__ == "__main__":
    unittest.main()
