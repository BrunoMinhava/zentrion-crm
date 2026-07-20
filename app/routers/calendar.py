"""
================================================================================
MODULE: Calendar Router
================================================================================
Responsibility:
    Calendar CRUD routes (prefix /api/calendar). Moved verbatim from
    app/main.py. We swapped the manual SessionLocal()/try/finally for
    Depends(get_db) per the decomposition plan - confirmed this is
    behavior-identical, since every route catches its own exceptions and
    returns a JSONResponse, so the dependency's teardown `db.close()` fires
    at the same point the original `finally: db.close()` did.

Data flow:
    Frontend (dashboard/app.js) -> FastAPI router -> app.services.calendar_service
    -> SQLAlchemy ORM -> SQLite

Depends on:
    - app.database (get_db)
    - app.models (CalendarEvent)
    - app.services.calendar_service (_cal_to_dict, _advance_next_due)

Exposes:
    GET /api/calendar/events, POST /api/calendar/events,
    PUT /api/calendar/events/{event_id}, DELETE /api/calendar/events/{event_id},
    GET /api/calendar/due, POST /api/calendar/events/{event_id}/dismiss

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from datetime import datetime
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CalendarEvent
from app.services.calendar_service import _cal_to_dict, _advance_next_due

router = APIRouter(prefix="/api/calendar")


@router.get("/events")
def api_calendar_list(owner: str = Query(default=""), db: Session = Depends(get_db)) -> List[dict]:
    """List active calendar events, optionally filtered by owner, soonest-due first.

    Called on dashboard load and calendar tab refresh to populate the
    calendar/reminders view.

    Args:
        owner: Optional owner key (e.g. "rui_almeida") to filter by. Empty
            string (the default) returns events for everyone.
        db: Injected DB session.

    Returns:
        Serialized `CalendarEvent` rows (see `_cal_to_dict`), ordered by
        `next_due` ascending.
    """
    q = db.query(CalendarEvent).filter(CalendarEvent.active == 1)
    if owner:
        q = q.filter(CalendarEvent.owner == owner)
    events = q.order_by(CalendarEvent.next_due.asc()).all()
    return [_cal_to_dict(e) for e in events]


@router.post("/events")
async def api_calendar_create(request: Request, db: Session = Depends(get_db)) -> Any:
    """Create a new calendar event/reminder.

    Called by the dashboard's "New event" form submit handler.

    Args:
        request: Raw JSON body with fields: title (required), owner,
            notes, event_date, event_time, recurrence, repeat_value,
            repeat_unit. `next_due` gets derived server-side from
            event_date/event_time, not passed in directly.
        db: Injected DB session.

    Returns:
        `{"ok": True, "event": <serialized CalendarEvent>}` on success.
        Otherwise `{"ok": False, "error": ...}` - 400 if title is missing,
        500 on a DB error.
    """
    payload = await request.json()
    try:
        title = (payload.get("title") or "").strip()
        if not title:
            return JSONResponse({"ok": False, "error": "Título obrigatório"}, status_code=400)
        event_date = (payload.get("event_date") or "").strip()
        event_time = (payload.get("event_time") or "").strip()
        next_due = f"{event_date}T{event_time or '08:00'}:00" if event_date else None
        ev = CalendarEvent(
            owner=payload.get("owner") or "geral",
            title=title,
            notes=(payload.get("notes") or "").strip() or None,
            event_date=event_date or None,
            event_time=event_time or None,
            recurrence=payload.get("recurrence") or "once",
            repeat_value=int(payload.get("repeat_value") or 1),
            repeat_unit=(payload.get("repeat_unit") or "days").strip(),
            next_due=next_due,
            active=1,
        )
        db.add(ev)
        db.commit()
        db.refresh(ev)
        return {"ok": True, "event": _cal_to_dict(ev)}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.put("/events/{event_id}")
async def api_calendar_update(event_id: int, request: Request, db: Session = Depends(get_db)) -> Any:
    """Partially update an existing calendar event (only fields present in the payload change).

    Called by the dashboard's "Edit event" form submit handler.

    Args:
        event_id: Primary key of the `CalendarEvent` to update.
        request: Raw JSON body - any subset of owner, title, notes,
            event_date, event_time, recurrence, repeat_value, repeat_unit.
            `next_due` always gets recomputed from the (possibly updated)
            event_date/event_time.
        db: Injected DB session.

    Returns:
        `{"ok": True, "event": <serialized CalendarEvent>}` on success.
        Otherwise `{"ok": False, "error": ...}` - 404 if not found, 400 if
        title ends up blank, 500 on a DB error.
    """
    payload = await request.json()
    try:
        ev = db.query(CalendarEvent).filter(CalendarEvent.id == event_id).first()
        if not ev:
            return JSONResponse({"ok": False, "error": "Não encontrado"}, status_code=404)
        if "owner" in payload:
            ev.owner = payload["owner"] or "geral"
        if "title" in payload:
            ev.title = (payload["title"] or "").strip()
        if "notes" in payload:
            ev.notes = (payload["notes"] or "").strip() or None
        if "event_date" in payload:
            ev.event_date = (payload["event_date"] or "").strip() or None
        if "event_time" in payload:
            ev.event_time = (payload["event_time"] or "").strip() or None
        if "recurrence" in payload:
            ev.recurrence = payload["recurrence"] or "once"
        if "repeat_value" in payload:
            ev.repeat_value = int(payload.get("repeat_value") or 1)
        if "repeat_unit" in payload:
            ev.repeat_unit = (payload.get("repeat_unit") or "days").strip()
        ev.next_due = f"{ev.event_date}T{ev.event_time or '08:00'}:00" if ev.event_date else None
        if not (ev.title or "").strip():
            return JSONResponse({"ok": False, "error": "Título obrigatório"}, status_code=400)
        db.commit()
        db.refresh(ev)
        return {"ok": True, "event": _cal_to_dict(ev)}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.delete("/events/{event_id}")
def api_calendar_delete(event_id: int, db: Session = Depends(get_db)) -> Any:
    """Permanently delete a calendar event.

    Called by the dashboard's "Delete event" action.

    Args:
        event_id: Primary key of the `CalendarEvent` to delete.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success, or `{"ok": False, "error": "Não
        encontrado"}` (404) if it wasn't found.
    """
    ev = db.query(CalendarEvent).filter(CalendarEvent.id == event_id).first()
    if not ev:
        return JSONResponse({"ok": False, "error": "Não encontrado"}, status_code=404)
    db.delete(ev)
    db.commit()
    return {"ok": True}


@router.get("/due")
def api_calendar_due(db: Session = Depends(get_db)) -> List[dict]:
    """List active calendar events whose next_due is at or before now.

    Polled periodically by the dashboard frontend to surface due reminders
    in the UI - separate from the server-side push background loop, which
    notifies via Web Push instead.

    Args:
        db: Injected DB session.

    Returns:
        Serialized `CalendarEvent` rows (see `_cal_to_dict`) that are due.
    """
    now = datetime.now().strftime("%Y-%m-%dT%H:%M")
    events = db.query(CalendarEvent).filter(
        CalendarEvent.active == 1,
        CalendarEvent.next_due != None,
        CalendarEvent.next_due <= now,
    ).all()
    return [_cal_to_dict(e) for e in events]


@router.post("/events/{event_id}/dismiss")
def api_calendar_dismiss(event_id: int, db: Session = Depends(get_db)) -> Any:
    """Dismiss a due calendar event: deactivate one-off events, advance recurring ones.

    Called by the dashboard's "Dismiss" button on a due-reminder
    notification. For a "once" recurrence, we just deactivate it (it won't
    show as due again). For recurring events, we advance `next_due` to the
    next occurrence based on the event's recurrence/repeat_value/repeat_unit.

    Args:
        event_id: Primary key of the `CalendarEvent` to dismiss.
        db: Injected DB session.

    Returns:
        `{"ok": True, "next_due": <str>}` on success - empty string if the
        event got deactivated or no valid next occurrence could be worked
        out. Otherwise `{"ok": False, "error": ...}` - 404 if not found,
        500 on a DB error.
    """
    try:
        ev = db.query(CalendarEvent).filter(CalendarEvent.id == event_id).first()
        if not ev:
            return JSONResponse({"ok": False, "error": "Não encontrado"}, status_code=404)
        if ev.recurrence == "once":
            ev.active = 0
        else:
            new_due = _advance_next_due(ev.recurrence, ev.next_due or "", ev.repeat_value or 1, ev.repeat_unit or "days")
            if new_due:
                ev.next_due = new_due
        db.commit()
        return {"ok": True, "next_due": ev.next_due or ""}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
