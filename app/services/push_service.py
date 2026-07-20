"""
================================================================================
MODULE: Push Service
================================================================================
Responsibility:
    VAPID / Web Push service - key setup, the push-to-all helper, and the
    background push-due-events loop thread target. Moved verbatim from
    app/main.py. VAPID key generation/loading is still a module-level side
    effect on import, same timing as the original import-time execution in
    main.py: this module gets imported when app.core.lifespan /
    app.routers.push load, which happens at app module load - before
    uvicorn starts serving, just like before.

    The background *thread* itself no longer starts here at import time -
    per the decomposition plan, starting it moved into
    app/core/lifespan.py's startup phase instead. Only the thread-target
    function (_push_background_loop) and its logic still live in this
    module, unchanged.

Data flow:
    app.core.lifespan (starts the daemon thread) -> this module's
    _push_background_loop -> app.database (SessionLocal) -> SQLAlchemy
    ORM -> SQLite (CalendarEvent, PushSubscription) -> pywebpush -> browser
    push service

Depends on:
    - app.core.paths (BASE_DIR)
    - app.database (SessionLocal)
    - app.models (CalendarEvent, PushSubscription)
    - pywebpush, py_vapid, cryptography (optional; guarded by _PUSH_OK)

Exposes:
    _VAPID_PUBLIC_KEY, _send_push_to_all, _push_background_loop

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import json
import logging
import time
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from pywebpush import webpush as _webpush, WebPushException
    from py_vapid import Vapid as _Vapid
    from cryptography.hazmat.primitives.serialization import Encoding as _Enc, PublicFormat as _PubFmt
    import base64 as _b64
    _PUSH_OK = True
except ImportError:
    _PUSH_OK = False

from app.core.paths import BASE_DIR
from app.database import SessionLocal
from app.models import CalendarEvent, PushSubscription

# ── VAPID / Web Push setup - generate or load the key pair ───────────────────
_VAPID_KEY_FILE = BASE_DIR / "dados" / "vapid_private.pem"
_VAPID_PUBLIC_KEY: Optional[str] = None

if _PUSH_OK:
    try:
        _vapid = _Vapid()
        if _VAPID_KEY_FILE.exists():
            _vapid = _Vapid.from_file(str(_VAPID_KEY_FILE))
        else:
            _vapid.generate_keys()
            _vapid.save_key(str(_VAPID_KEY_FILE))
        _raw_pub = _vapid.public_key.public_bytes(_Enc.X962, _PubFmt.UncompressedPoint)
        _VAPID_PUBLIC_KEY = _b64.urlsafe_b64encode(_raw_pub).rstrip(b"=").decode()
    except Exception as _ve:
        logger.error("[VAPID] Failed to generate/load keys: %s", _ve, exc_info=True)


def _send_push_to_all(payload: dict) -> None:
    """Send a push notification to every stored subscription, pruning dead ones.

    Called by `_push_background_loop` below for each due calendar event.
    Silently no-ops if push support isn't available (missing optional
    dependencies) or VAPID key setup failed at import time. If a
    subscription's push attempt fails with an error suggesting it's no
    longer valid (HTTP 410/404, "expired", "unsubscribed"), we delete it
    from the DB so we're not stuck retrying it forever. Other failures get
    left alone since they might just be transient.

    Args:
        payload: JSON-serializable dict sent as the push message body
            (e.g. `{"title": str, "body": str, "tag": str}`).

    Returns:
        None.
    """
    if not _PUSH_OK or not _VAPID_PUBLIC_KEY:
        return
    db = SessionLocal()
    try:
        subs = db.query(PushSubscription).all()
        dead = []
        for sub in subs:
            try:
                _webpush(
                    subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                    data=json.dumps(payload, ensure_ascii=False),
                    vapid_private_key=str(_VAPID_KEY_FILE),
                    vapid_claims={"sub": "mailto:admin@zentrion.local"},
                )
            except Exception as push_err:
                err_str = str(push_err)
                if any(c in err_str for c in ("410", "404", "expired", "unsubscribed")):
                    dead.append(sub.id)
                else:
                    logger.warning("Push delivery failed for subscription %s: %s", sub.id, push_err)
        for did in dead:
            db.query(PushSubscription).filter(PushSubscription.id == did).delete()
        if dead:
            db.commit()
    finally:
        db.close()


def _push_background_loop() -> None:
    """Background thread that checks due calendar events every 60s and sends push.

    Started as a daemon thread by `app.core.lifespan.lifespan` on app
    startup, and runs for as long as the process lives. Each iteration
    queries for active `CalendarEvent` rows whose `next_due` has passed and
    sends one push notification per due event to every stored subscription
    (via `_send_push_to_all`). Note that this loop does NOT
    advance/dismiss the events it notifies for - that only happens when
    the user explicitly dismisses via `POST
    /api/calendar/events/{id}/dismiss` - so a due event keeps triggering a
    fresh push every ~60s until someone dismisses it.

    Returns:
        None - it runs forever until the process exits. Any per-iteration
        error gets swallowed so one bad iteration doesn't take down the
        whole loop.
    """
    _CAL_OWNERS = {"rui_almeida": "Rui Almeida", "tiago_ramos": "Tiago Ramos",
                   "marta_ferreira": "Marta Ferreira", "geral": "Geral"}
    while True:
        time.sleep(60)
        if not _PUSH_OK or not _VAPID_PUBLIC_KEY:
            continue
        db = SessionLocal()
        try:
            now_str = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            events = db.query(CalendarEvent).filter(
                CalendarEvent.active == 1,
                CalendarEvent.next_due != None,
                CalendarEvent.next_due <= now_str,
            ).all()
            for ev in events:
                owner_label = _CAL_OWNERS.get(ev.owner or "geral", ev.owner or "Geral")
                _send_push_to_all({
                    "title": f"📅 {owner_label}: {ev.title}",
                    "body": (ev.notes or "").strip() or ev.next_due[:16].replace("T", " ") if ev.next_due else "",
                    "tag": f"cal-{ev.id}",
                })
        except Exception:
            logger.exception("Push background loop iteration failed")
        finally:
            db.close()
