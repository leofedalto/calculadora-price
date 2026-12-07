from __future__ import annotations

import os
import unittest
from contextlib import contextmanager
from collections.abc import Iterator
from unittest.mock import patch

from src.config import DATABASE_BY_CITY_CODE, get_database_name_from_cod_imovel
from src.database import create_engine_from_env


class DatabaseSelectionTest(unittest.TestCase):
    def test_mapeia_sufixos_validos(self) -> None:
        for suffix, db_name in DATABASE_BY_CITY_CODE.items():
            with self.subTest(suffix=suffix):
                self.assertEqual(get_database_name_from_cod_imovel(f"12345{suffix}"), db_name)

    def test_mapeia_exemplos_do_negocio(self) -> None:
        self.assertEqual(get_database_name_from_cod_imovel("9009403"), "cclpjve")
        self.assertEqual(get_database_name_from_cod_imovel("1234501"), "cclpbc")
        self.assertEqual(get_database_name_from_cod_imovel("1234507"), "cclprds")

    def test_erro_para_sufixo_inexistente(self) -> None:
        with self.assertRaisesRegex(ValueError, "nao mapeado"):
            get_database_name_from_cod_imovel("1234508")

    def test_erro_para_cod_imovel_vazio(self) -> None:
        with self.assertRaisesRegex(ValueError, "nao pode estar vazio"):
            get_database_name_from_cod_imovel(" ")

    def test_erro_para_cod_imovel_nao_numerico(self) -> None:
        with self.assertRaisesRegex(ValueError, "apenas digitos"):
            get_database_name_from_cod_imovel("ABC123")

    def test_erro_para_cod_imovel_com_menos_de_dois_digitos(self) -> None:
        with self.assertRaisesRegex(ValueError, "ao menos dois digitos"):
            get_database_name_from_cod_imovel("7")


class CreateEngineFromEnvTest(unittest.TestCase):
    def test_usa_db_name_informado_na_engine(self) -> None:
        with _clean_env(_base_env()), patch("src.database.create_engine") as mocked_create_engine:
            create_engine_from_env(db_name="cclpjve")

        url = mocked_create_engine.call_args.args[0]
        self.assertEqual(url.database, "cclpjve")

    def test_usa_db_name_do_env_como_fallback(self) -> None:
        env = _base_env({"DB_NAME": "cclp_dev"})
        with _clean_env(env), patch("src.database.create_engine") as mocked_create_engine:
            create_engine_from_env()

        url = mocked_create_engine.call_args.args[0]
        self.assertEqual(url.database, "cclp_dev")

    def test_erro_quando_banco_nao_pode_ser_determinado(self) -> None:
        with _clean_env(_base_env()), patch("src.database.create_engine"):
            with self.assertRaisesRegex(RuntimeError, "Nao foi possivel determinar"):
                create_engine_from_env()


def _base_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        "DB_DIALECT": "mysql+pymysql",
        "DB_HOST": "localhost",
        "DB_PORT": "3306",
        "DB_USER": "consultas",
        "DB_PASSWORD": "secret",
    }
    if extra:
        env.update(extra)
    return env


@contextmanager
def _clean_env(env: dict[str, str]) -> Iterator[None]:
    with patch.dict(os.environ, env, clear=True), patch(
        "src.config.load_dotenv",
        return_value=True,
    ):
        yield


if __name__ == "__main__":
    unittest.main()
