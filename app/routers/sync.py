"""
================================================================================
MODULE: Sync Router
================================================================================
Responsibility:
    Mailbox sync / bot-integration routes, moved verbatim from app/main.py.
    There's no single common prefix here (it mixes /api/import_excel,
    /api/sync, /api/reprocess_emails, /api/settings), so each route just
    spells out its full literal path.

Data flow:
    Frontend (dashboard/app.js) -> FastAPI router -> bot.worker /
    app.config -> SQLAlchemy ORM -> SQLite (+ dados/orcamentos.xlsx mirror)

Depends on:
    - app.database (get_db)
    - app.config (AUTO_SYNC_MINUTES)
    - bot.worker (import_excel_only, run_once, _backfill_email_or_refs)

Exposes:
    POST /api/import_excel, POST /api/sync, POST /api/reprocess_emails,
    GET /api/settings

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.config import AUTO_SYNC_MINUTES
from bot.worker import import_excel_only, run_once

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/api/import_excel")
def api_import_excel() -> JSONResponse:
    """Trigger a one-off import of dados/orcamentos.xlsx into the DB.

    Called by the frontend's manual "Import Excel" action in the dashboard
    settings/sync panel. Delegates to `bot.worker.import_excel_only()`,
    which reads the Excel mirror and upserts rows into the `Orcamento`
    table without touching the mailbox.

    Returns:
        The raw result dict from `import_excel_only()` on success, or
        `{"ok": False, "error": str(exc)}` with a 500 status if it blows
        up.
    """
    try:
        result = import_excel_only()
        return JSONResponse(result)
    except Exception as exc:
        logger.exception("Excel import failed")
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/sync")
def api_sync() -> JSONResponse:
    """Trigger a synchronous full mailbox sync (IMAP fetch + parse + upsert).

    Called by the frontend's manual "Sync now" action. Delegates to
    `bot.worker.run_once()` - the same routine the scheduled auto-sync
    (every `AUTO_SYNC_MINUTES`) calls, just run here on-demand and
    synchronously, so the HTTP request blocks until it's done.

    Returns:
        The raw result dict from `run_once()` on success, or
        `{"ok": False, "error": str(exc)}` with a 500 status on failure.
    """
    try:
        result = run_once()
        return JSONResponse(result)
    except Exception as exc:
        logger.exception("Mailbox sync failed")
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/reprocess_emails")
def api_reprocess_emails(db: Session = Depends(get_db)) -> JSONResponse:
    """Re-scan all email_logs rows with no or_ref using the current regex.

    Handy after fixing the regex - lets you backfill historical emails
    right away instead of waiting for the next scheduled sync.

    Returns:
        `{"ok": True, "updated": <count>}` on success, or
        `{"ok": False, "error": str(exc)}` with a 500 status on failure.
    """
    try:
        from bot.worker import _backfill_email_or_refs
        updated = _backfill_email_or_refs(db)
        return JSONResponse({"ok": True, "updated": updated})
    except Exception as exc:
        logger.exception("Email or_ref backfill failed")
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.get("/api/settings")
def api_settings() -> Dict[str, Any]:
    """Return frontend-facing runtime settings (currently just the auto-sync interval).

    Called on dashboard load so the frontend knows how often to expect
    background sync to run. Falls back to 30 minutes if the configured
    value is missing or invalid (< 1).

    Returns:
        `{"auto_sync_minutes": <int>}`.
    """
    minutes = int(AUTO_SYNC_MINUTES or 30)
    if minutes < 1:
        minutes = 30
    return {
        "auto_sync_minutes": minutes,
    }
