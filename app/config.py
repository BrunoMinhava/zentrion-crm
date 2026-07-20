"""
================================================================================
MODULE: config
================================================================================
Responsibility:
    App-wide configuration in one place. Loads a `.env` file from the
    project root and turns it into typed module-level constants everything
    else can just import (DB URL, IMAP credentials, sync intervals,
    reference-numbering year, etc).

Data flow:
    .env file -> app.config (module-level constants) -> imported by pretty
    much every other app.* module (database, imap_reader, nef_sync,
    ref_extractor, ...)

Depends on:
    - python-dotenv (external) to load `.env`
    - no internal app.* modules — this is a leaf/foundation module

Exposes:
    getenv(), DATABASE_URL, IMAP_HOST, IMAP_PORT, EMAIL_USER, EMAIL_PASS,
    OUR_EMAILS, START_DATE, EXTRA_IMAP_USERS, EXTRA_IMAP_PASSES, REF_YEAR,
    EXCEL_PATH, POLL_SECONDS, AUTO_SYNC_MINUTES

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import os
from dotenv import load_dotenv
from pathlib import Path
from typing import List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(ENV_PATH)

def getenv(name: str, default: Optional[str] = None) -> Optional[str]:
    """os.getenv, but an empty string counts as "not set" and falls back to default.

    Written to stay Python 3.9-compatible (no PEP604 `str | None`).
    """
    v = os.getenv(name)
    return v if v is not None and v != "" else default

DATABASE_URL = getenv("DATABASE_URL", "sqlite:///./dados/zentrion.db")

IMAP_HOST = getenv("IMAP_HOST")
IMAP_PORT = int(getenv("IMAP_PORT", "993"))
EMAIL_USER = getenv("EMAIL_USER")
EMAIL_PASS = getenv("EMAIL_PASS")

OUR_EMAILS = [e.strip().lower() for e in (getenv("OUR_EMAILS","") or "").split(",") if e.strip()]
START_DATE = getenv("START_DATE", "2026-01-01")

# Extra accounts whose sent folders also get synced for orçamento tracking.
# NEF_EMAIL_USERS / NEF_EMAIL_PASSES are parallel comma-separated lists (same
# index = same account). EMAIL_USER is skipped here on purpose — it's already
# covered by the primary IMAP sync above, this list is just for the *extra*
# mailboxes.
_nef_users_raw = [e.strip() for e in (getenv("NEF_EMAIL_USERS","") or "").split(",") if e.strip()]
_nef_passes_raw = [e.strip() for e in (getenv("NEF_EMAIL_PASSES","") or "").split(",") if e.strip()]
EXTRA_IMAP_USERS: List[str] = []
EXTRA_IMAP_PASSES: List[str] = []
for _i, _u in enumerate(_nef_users_raw):
    if _u != EMAIL_USER and _i < len(_nef_passes_raw):
        EXTRA_IMAP_USERS.append(_u)
        EXTRA_IMAP_PASSES.append(_nef_passes_raw[_i])
REF_YEAR = int(getenv("REF_YEAR", "2026"))
EXCEL_PATH = getenv("EXCEL_PATH", "dados/orcamentos.xlsx")
POLL_SECONDS = int(getenv("POLL_SECONDS", "180"))
AUTO_SYNC_MINUTES = int(getenv("AUTO_SYNC_MINUTES", "30"))
