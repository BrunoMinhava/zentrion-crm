"""
================================================================================
MODULE: Push Router
================================================================================
Responsibility:
    Web Push routes - VAPID public key plus subscribe/unsubscribe. Moved
    verbatim from app/main.py. These three routes don't share a prefix
    (/api/vapid-public-key vs /api/push/subscribe), so each one spells out
    its full literal path.

Data flow:
    Frontend (dashboard/app.js, dashboard/sw.js) -> FastAPI router ->
    app.services.push_service (VAPID key) / SQLAlchemy ORM -> SQLite

Depends on:
    - app.database (get_db)
    - app.models (PushSubscription)
    - app.services.push_service (_VAPID_PUBLIC_KEY)

Exposes:
    GET /api/vapid-public-key, POST /api/push/subscribe,
    DELETE /api/push/subscribe

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PushSubscription
from app.services.push_service import _VAPID_PUBLIC_KEY

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/vapid-public-key")
def api_vapid_public_key() -> Dict[str, Any]:
    """Return the server's VAPID public key for the browser to subscribe with.

    Called by the dashboard frontend before it registers a push
    subscription (`PushManager.subscribe`), which needs the
    `applicationServerKey`.

    Returns:
        `{"ok": True, "publicKey": <str>}` on success. If VAPID setup
        failed at import time (missing `pywebpush`/`py_vapid`, say), we
        return `{"ok": False, "error": "Push não disponível"}` with a 503
        instead.
    """
    if not _VAPID_PUBLIC_KEY:
        return JSONResponse({"ok": False, "error": "Push não disponível"}, status_code=503)
    return {"ok": True, "publicKey": _VAPID_PUBLIC_KEY}


@router.post("/api/push/subscribe")
async def api_push_subscribe(request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Register a new browser push subscription (idempotent by endpoint).

    Called by the dashboard frontend right after `PushManager.subscribe()`
    resolves, forwarding along the browser's subscription object.

    Args:
        request: Raw JSON body, shaped like
            `{"endpoint": str, "keys": {"p256dh": str, "auth": str}}`.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success - including when the endpoint was already
        subscribed, which is just a no-op. If a required field is missing
        we return `{"ok": False, "error": "Dados inválidos"}` (400); on a
        DB error it's `{"ok": False, "error": str(exc)}` (500).
    """
    data = await request.json()
    endpoint = (data.get("endpoint") or "").strip()
    p256dh = (data.get("keys") or {}).get("p256dh", "")
    auth   = (data.get("keys") or {}).get("auth", "")
    if not endpoint or not p256dh or not auth:
        return JSONResponse({"ok": False, "error": "Dados inválidos"}, status_code=400)
    try:
        existing = db.query(PushSubscription).filter(PushSubscription.endpoint == endpoint).first()
        if not existing:
            db.add(PushSubscription(endpoint=endpoint, p256dh=p256dh, auth=auth))
            db.commit()
        return {"ok": True}
    except Exception as exc:
        logger.exception("Failed to save push subscription")
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.delete("/api/push/subscribe")
async def api_push_unsubscribe(request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Remove a browser push subscription by endpoint.

    Called by the dashboard frontend when the browser reports its push
    subscription is no longer valid, or when the user turns off
    notifications.

    Args:
        request: Raw JSON body, shaped like `{"endpoint": str}`.
        db: Injected DB session.

    Returns:
        `{"ok": True}` no matter what - deleting an endpoint that doesn't
        exist is just a no-op, not an error.
    """
    data = await request.json()
    endpoint = (data.get("endpoint") or "").strip()
    db.query(PushSubscription).filter(PushSubscription.endpoint == endpoint).delete()
    db.commit()
    return {"ok": True}
