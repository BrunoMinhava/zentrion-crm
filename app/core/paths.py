"""
================================================================================
MODULE: Filesystem Paths
================================================================================
Responsibility:
    Just the shared filesystem path constants used across routers and
    services. Pulled verbatim out of the original app/main.py module-level
    setup so routers/services (nefs, orcamentos, etc.) can import them
    without reaching into app.main - that would've created a circular
    import once main.py became a thin app-factory that includes those
    routers.

Data flow:
    Gets imported by whatever routers/services need on-disk locations
    (dashboard static files, NEF PDF uploads, orçamento PDFs). Beyond
    defining and creating these directories at import time, it doesn't
    have any data flow of its own.

Depends on:
    (none — stdlib pathlib only)

Exposes:
    BASE_DIR, DASH_DIR, NEF_UPLOADS_DIR, NEF_TMP_DIR,
    NEF_CUSTOMER_NOTES_DIR, ORC_PDFS_DIR

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DASH_DIR = BASE_DIR / "dashboard"
NEF_UPLOADS_DIR = BASE_DIR / "dados" / "nef_uploads"
NEF_TMP_DIR = BASE_DIR / "dados" / "nef_tmp"
NEF_CUSTOMER_NOTES_DIR = BASE_DIR / "dados" / "nef_customer_notes"
ORC_PDFS_DIR = BASE_DIR / "dados" / "orc_pdfs"

NEF_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
NEF_TMP_DIR.mkdir(parents=True, exist_ok=True)
NEF_CUSTOMER_NOTES_DIR.mkdir(parents=True, exist_ok=True)
ORC_PDFS_DIR.mkdir(parents=True, exist_ok=True)
