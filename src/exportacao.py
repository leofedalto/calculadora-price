from __future__ import annotations

from io import BytesIO

import pandas as pd


def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serializa um DataFrame para CSV em memoria."""

    return df.to_csv(index=False, sep=';', encoding="utf-8-sig").encode("utf-8-sig")


def dataframe_to_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    """Gera um arquivo Excel com multiplas abas em memoria."""

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet_name, dataframe in sheets.items():
            safe_name = sheet_name[:31]
            dataframe.to_excel(writer, sheet_name=safe_name, index=False)
    return buffer.getvalue()
