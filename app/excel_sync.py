"""
================================================================================
MODULE: excel_sync
================================================================================
Responsibility:
    Reads and writes the `orcamentos.xlsx` spreadsheet that mirrors the
    Orçamento (quote) table, for anyone who'd rather browse/edit their data
    in Excel. Handles column normalization, datetime formatting, and atomic
    file writes.

Data flow:
    dados/orcamentos.xlsx <-> app.excel_sync <-> app.services / app.routers
    (Excel is a secondary, human-friendly export/import surface — the
    SQLite DB via app.models.Orcamento is still the source of truth.)

Depends on:
    - app.config (EXCEL_PATH)
    - pandas (external) for spreadsheet I/O

Exposes:
    COLUMNS, read_excel_rows(), export_to_excel(), remove_orcamento_from_excel()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import datetime as dt
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from app.config import EXCEL_PATH

logger = logging.getLogger(__name__)

COLUMNS = [
    "Referência",
    "Cliente",
    "Email",
    "Data Envio",
    "Estado",
    "FT Associada",
    "Notas",
    "Prioridade",
    "Tags",
    "Lido",
    "Motivo Perdido",
    "Score",
    "Cliente Quente",
    "Última gravação manual",
]


def _ensure_parent() -> None:
    """Create the Excel file's parent directory if it doesn't exist yet."""
    parent = Path(EXCEL_PATH).parent
    parent.mkdir(parents=True, exist_ok=True)


def _normalize_dt(value: Any) -> str:
    """Turn a date-ish cell value into an ISO-8601 UTC string, for round-tripping through Excel.

    Excel/pandas hands back dates as `pd.Timestamp`, native `datetime`,
    plain strings, or empty/NaN depending on the day — this squashes all of
    those into one consistent ISO-8601 (UTC) string so `read_excel_rows` and
    `export_to_excel` are always dealing with the same shape.

    Args:
        value: raw cell value (pd.Timestamp, datetime, str, or empty/None).

    Returns:
        ISO-8601 string, or "" if the value was empty/None.
    """
    if value is None or value == "":
        return ""
    if isinstance(value, pd.Timestamp):
        value = value.to_pydatetime()
    if isinstance(value, dt.datetime):
        if value.tzinfo is not None:
            value = value.astimezone(dt.timezone.utc)
        else:
            value = value.replace(tzinfo=dt.timezone.utc)
        return value.isoformat()
    return str(value)


def read_excel_rows() -> List[Dict[str, str]]:
    """Read the orçamentos Excel file and return its rows as plain string dicts.

    Any `COLUMNS` entry missing from the file gets added back in as empty,
    so callers can always count on the full column set being there no
    matter how much the spreadsheet was hand-edited.

    Returns:
        List of dicts, one per spreadsheet row, keyed by `COLUMNS` names with
        string values (NaN cells become ""). Empty list if the file doesn't
        exist yet.
    """
    path = Path(EXCEL_PATH)
    if not path.exists():
        return []

    df = pd.read_excel(path, dtype=object)
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = ""

    rows = []
    for _, row in df.iterrows():
        item = {}
        for col in COLUMNS:
            val = row.get(col, "")
            if pd.isna(val):
                val = ""
            if col == "Data Envio":
                val = _normalize_dt(val)
            else:
                val = str(val).strip()
            item[col] = val
        rows.append(item)
    return rows


def export_to_excel(rows: Optional[List[Dict[str, Any]]]) -> None:
    """Write the given rows to the orçamentos Excel file, swapping it in atomically.

    Writes to a temporary `.tmp.xlsx` file first, then `os.replace()`s it
    over the real path — so a crash or a concurrent read mid-write can never
    catch a half-written, corrupt spreadsheet.

    Args:
        rows: list of row dicts (any subset of `COLUMNS` keys); missing
            columns get added as empty, extra ones get dropped. None or an
            empty list writes a header-only spreadsheet.
    """
    _ensure_parent()
    df = pd.DataFrame(rows or [])
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = ""
    df = df[COLUMNS].copy()

    if not df.empty:
        df["Data Envio"] = df["Data Envio"].apply(_normalize_dt)

    target = Path(EXCEL_PATH)
    tmp = target.with_suffix(target.suffix + ".tmp.xlsx")
    df.to_excel(tmp, index=False)
    os.replace(tmp, target)


def remove_orcamento_from_excel(referencia: str) -> Dict[str, Union[bool, int, str]]:
    """Delete the row(s) matching a given "Referência" from the Excel file.

    Args:
        referencia: the OR/FT reference to remove (matched by exact,
            whitespace-trimmed equality against the "Referência" column).

    Returns:
        A result dict:
        - {"ok": False, "error": ...} if the reference is blank or the
          "Referência" column is missing.
        - {"ok": True, "removed": 0, "warning": ...} if the Excel file
          doesn't exist yet — nothing to remove.
        - {"ok": True, "removed": <int>} with the count of rows deleted,
          on success.
    """
    ref = (referencia or "").strip()
    path = Path(EXCEL_PATH)

    if not ref:
        return {"ok": False, "error": "Referência vazia"}

    if not path.exists():
        return {"ok": True, "removed": 0, "warning": "Excel não encontrado"}

    df = pd.read_excel(path, dtype=object)

    if "Referência" not in df.columns:
        return {"ok": False, "error": 'Coluna "Referência" não encontrada no Excel'}

    original_len = len(df)

    serie_refs = df["Referência"].fillna("").astype(str).str.strip()
    df = df[serie_refs != ref].copy()

    removed = original_len - len(df)

    tmp = path.with_suffix(path.suffix + ".tmp.xlsx")
    df.to_excel(tmp, index=False)
    os.replace(tmp, path)

    return {"ok": True, "removed": int(removed)}
